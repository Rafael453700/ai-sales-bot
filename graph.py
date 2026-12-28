import os

def _load_env():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())

_load_env()

# ==========================================
# НАСТРОЙКА LANGSMITH
# ==========================================
os.environ["LANGCHAIN_TRACING_V2"] = "true"
os.environ["LANGCHAIN_ENDPOINT"] = "https://api.smith.langchain.com"
os.environ["LANGCHAIN_API_KEY"] = os.getenv("LANGCHAIN_API_KEY", "")
os.environ["LANGCHAIN_PROJECT"] = "roof-bot-evals"

import operator
import os
import re
import math
import pdfplumber
import pandas as pd
from typing import Annotated, TypedDict, Literal, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

from langchain_gigachat.chat_models import GigaChat
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser, JsonOutputParser

from fact_card import FACT_CARD

# ==========================================
# 1. НАСТРОЙКА GIGACHAT
# ==========================================
GIGACHAT_CREDENTIALS = os.getenv("GIGACHAT_CREDENTIALS", "") 
GIGACHAT_SCOPE = "GIGACHAT_API_PERS" 

llm = GigaChat(
    credentials=GIGACHAT_CREDENTIALS,
    scope=GIGACHAT_SCOPE,
    model="GigaChat-2", 
    temperature=0.1,
    verify_ssl_certs=False,
    timeout=60,
    max_retries=1
)

# ==========================================
# 2. ЗАГРУЗКА PDF С МЕТАДАННЫМИ (СТРАНИЦАМИ)
# ==========================================
print("Загрузка баз знаний (PDF и Прайс)...")

# Определяем базовую директорию (где лежит graph.py), чтобы пути не ломались
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
pdf_file = os.path.join(BASE_DIR, "Инструкция по монтажу.pdf")

chunks = []
metadatas = []
table_of_contents = ""

# Уменьшили чанк до 400, чтобы цифры и таблицы лучше попадали в поиск
text_splitter = RecursiveCharacterTextSplitter(chunk_size=400, chunk_overlap=100)

with pdfplumber.open(pdf_file) as pdf:
    for page_num in range(min(3, len(pdf.pages))):
        text = pdf.pages[page_num].extract_text()
        if text:
            table_of_contents += text + "\n"

    for page_num, page in enumerate(pdf.pages, start=1):
        text = page.extract_text()
        if text:
            page_chunks = text_splitter.split_text(text)
            for chunk in page_chunks:
                chunks.append(chunk)
                metadatas.append({"page": page_num})

embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
vectorstore = Chroma.from_texts(
    texts=chunks, 
    embedding=embeddings,
    metadatas=metadatas
)

# ==========================================
# 3. РАБОТА С EXCEL (ПРАЙС)
# ==========================================
ROLL_AREAS = {"12": 52.5, "15": 42.0, "18": 31.5, "20": 31.5}

def get_membrane_price(thickness: str, area: float = None):
    try:
        df = pd.read_excel(os.path.join(BASE_DIR, "Прайс.xlsx"), header=None)
        match = re.search(r'(\d+[.,]?\d*)', str(thickness))
        if not match:
            return "Не удалось распознать толщину."
        requested_thickness = float(match.group(1).replace(',', '.'))

        for index, row in df.iterrows():
            row_name = str(row[1]).lower()
            match_row = re.search(r'v-rp\s+(\d+[.,]?\d*)\s*мм', row_name)
            
            if match_row:
                excel_thickness = float(match_row.group(1).replace(',', '.'))
                
                if abs(requested_thickness - excel_thickness) < 0.01:
                    price_str = str(row[4]).replace('₽', '').replace('\xa0', '').replace(' ', '').strip()
                    price_per_roll = float(price_str)
                    
                    if area is None:
                        return f"Мембрана: {row[1]}\nАртикул: {row[2]}\nЦена за рулон: {price_per_roll:,.2f} руб."
                    
                    area_with_waste = area * 1.15
                    
                    thickness_key = str(int(excel_thickness * 10))
                    if thickness_key == "2": thickness_key = "20"
                    
                    roll_area = ROLL_AREAS.get(thickness_key, 42.0)
                    rolls_needed = math.ceil(area_with_waste / roll_area)
                    total_price = rolls_needed * price_per_roll
                    
                    total_bought_area = rolls_needed * roll_area
                    leftover = total_bought_area - area_with_waste
                    
                    warning = ""
                    if leftover > (area_with_waste * 0.2):
                        warning = (
                            f"\n\n⚠️ ВНИМАНИЕ: При покупке {rolls_needed} рулонов у вас образуется запас "
                            f"{leftover:.1f} м². Возможно, стоит рассмотреть другую толщину мембраны или рулон меньшего метража."
                        )
                    
                    return (
                        f"Площадь кровли: {area:,.0f} м2.\n"
                        f"С учетом нахлестов: {area_with_waste:,.1f} м2.\n"
                        f"Выбрана мембрана: {row[1]}\n"
                        f"Артикул: {row[2]}\n"
                        f"Необходимо рулонов: {rolls_needed} шт. (общая площадь {total_bought_area} м2)\n"
                        f"ИТОГО: {total_price:,.2f} руб."
                        f"{warning}"
                    )
    except Exception as e:
        return f"Ошибка чтения прайса: {e}"
    return f"Мембрана толщиной {thickness} не найдена."

# ==========================================
# 4. СОСТОЯНИЕ ГРАФА
# ==========================================
class RoofBotState(TypedDict):
    messages: Annotated[list, operator.add]
    query_type: str
    area: Optional[float]
    base_type: Optional[str]
    is_exploited: Optional[bool]
    thickness: Optional[str]
    what_to_calc: Optional[str]
    missing_field: Optional[str]
    rolls: Optional[int]
    total_price: Optional[float]
    retrieved_context: Optional[str] # <--- ДОБАВЛЕНО ДЛЯ EVALS

# ==========================================
# 5. УЗЛЫ ГРАФА
# ==========================================
def router_node(state):
    print("--- РОУТЕР ---")
    messages = state["messages"]
    cur = messages[-1].lower().strip()
    
    # 1. Жесткие правила
    if any(w in cur for w in ["привет", "здравствуй", "добрый день", "добрый вечер"]):
        return {"query_type": "greeting"}
    if any(w in cur for w in ["что умеешь", "чем помочь", "твои функции"]):
        return {"query_type": "help"}
    
    # 2. Покупка/расчет
    if any(w in cur for w in ["купить", "заказать", "приобрести", "рассчитать", "цена", "стоимость", "сколько стоит"]):
        return {"query_type": "survey"}
        
    # 3. Технические вопросы (включая "что такое")
    tech_words = ["шов", "сварк", "сварн", "фен", "креп", "укладк", "монтаж", "ендов", "воронк", "рассеч", "температур", "саморез", "пароизоля", "поддон"]
    if any(w in cur for w in tech_words) or cur.startswith("что такое") or cur.startswith("что это"):
        return {"query_type": "complex"}
        
    # ... остальной код (проверка на короткий ответ и вызов GigaChat) ...

def greeting_node(state: RoofBotState):
    print("--- ПРИВЕТСТВИЕ ---")
    return {"messages": ["Здравствуйте! Я AI-консультант по кровельным материалам ТехноНИКОЛЬ. Могу рассчитать мембрану или ответить на технические вопросы. Чем помочь?"]}

def help_node(state: RoofBotState):
    print("--- ПОМОЩЬ ---")
    text = (
        "Я — AI-консультант по кровельным материалам ТехноНИКОЛЬ. Вот что я умею:\n\n"
        "1. 🧮 **Считать сметы:** Подберу мембрану под ваше основание (бетон, профлист, дерево), учту нахлесты (15%) и рассчитаю точную стоимость по актуальному прайсу.\n"
        "2. 📄 **Готовить КП:** Сформирую официальное коммерческое предложение в PDF с реквизитами вашей компании (ИНН, название) и номером документа.\n"
        "3. 🛠 **Консультировать:** Отвечу на технические вопросы по монтажу (как сваривать швы, какой крепеж использовать, какой уклон нужен, срок службы и пожаробезопасность).\n\n"
        "Просто напишите, что вам нужно. Например: «Хочу купить мембрану на 1000 м2» или «Как проверить качество шва?»"
    )
    return {"messages": [text]}

def survey_node(state: RoofBotState):
    print("--- ОПРОСНИК ---")
    history_text = "\n".join(state["messages"])
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", '''Ты — инженер-консультант. Извлеки из диалога:
        1. "area": Площадь кровли (только число).
        2. "base_type": Тип основания (бетон, профлист, дерево).
        3. "is_exploited": Эксплуатируемая ли кровля (true/false).
        4. "what_to_calc": Что просят посчитать? ("мембрана" или "крепеж").
        Верни ТОЛЬКО JSON. Если чего-то нет — ставь null.'''),
        ("user", "История диалога:\n{history}")
    ])
    
    try:
        extracted = (prompt | llm | JsonOutputParser()).invoke({"history": history_text})
        area = extracted.get("area")
        base_type = extracted.get("base_type")
        is_exploited = extracted.get("is_exploited")
        what_to_calc = extracted.get("what_to_calc") or "мембрана"

        if area is None:
            return {"messages": ["Какая площадь вашей кровли (в кв.м)?"], "missing_field": "area"}
        if base_type is None:
            return {"messages": ["Какое основание под кровлю? (Бетон, профлист, дерево)"], "missing_field": "base_type"}
        
        if is_exploited is None:
            return {"messages": ["Будет ли кровля эксплуатируемой (планируется ли хождение людей, терраса или парковка)?"], "missing_field": "is_exploited"}
        
        thickness = None
        if what_to_calc == "мембрана":
            if is_exploited: thickness = "2,0"
            elif "профлист" in str(base_type).lower() or "металл" in str(base_type).lower() or "дерево" in str(base_type).lower(): thickness = "1,5"
            else: thickness = "1,2"

        return {
            "area": float(area), "base_type": base_type, "is_exploited": is_exploited, 
            "thickness": thickness, "what_to_calc": what_to_calc, "missing_field": None
        }
    except Exception as e:
        print(f"Ошибка извлечения: {e}")
        return {"messages": ["Уточните площадь и тип основания."], "missing_field": "unknown"}

def sales_node(state: RoofBotState):
    print("--- ГЕНЕРАЦИЯ КП ---")
    area = state.get("area")
    thickness = state.get("thickness")
    base_type = state.get("base_type")
    what_to_calc = state.get("what_to_calc", "мембрана")
    
    if what_to_calc == "крепеж":
        return {"messages": [f"Для расчета точного количества крепежа под основание '{base_type}' необходима проектная документация. В прайсе нормативы не указаны."]}
    
    kp_text = get_membrane_price(thickness, area)
    
    rolls = 0
    total = 0
    for line in kp_text.split('\n'):
        if "рулонов:" in line: 
            try: rolls = int(re.search(r'рулонов:\s*(\d+)', line).group(1))
            except: pass
        if "ИТОГО:" in line: 
            try: total = float(re.search(r'ИТОГО:\s*([\d\s,\.]+)', line).group(1).replace(' ', '').replace(',', ''))
            except: pass

    if state.get("is_exploited"):
        explanation = f"Для эксплуатируемой кровли по основанию '{base_type}' выбрана усиленная мембрана {thickness} мм."
    elif "профлист" in str(base_type).lower() or "металл" in str(base_type).lower():
        explanation = f"Для кровли по профлисту выбрана мембрана {thickness} мм."
    else:
        explanation = f"Для технической кровли по основанию '{base_type}' выбрана мембрана {thickness} мм."
        
    return {
        "messages": [f"{explanation}\n\n{kp_text}"],
        "thickness": thickness,
        "rolls": rolls,
        "total_price": total
    }

def expert_node(state: RoofBotState):
    print("--- ЭКСПЕРТ (RAG) ---")
    query = state["messages"][-1]
    
    # ЖЕСТКИЕ ПРАВИЛА УДАЛЕНЫ. ТЕПЕРЬ ВСЕГДА ИДЕМ В RAG.
    
    search_query = query

    # Ищем 10 чанков
    results = vectorstore.similarity_search(search_query, k=10)
    
    if results:
        context_parts = []
        for r in results:
            page = r.metadata.get("page", "?")
            context_parts.append(f"--- Страница {page} ---\n{r.page_content}")
        
        context = "\n\n".join(context_parts)
        
        prompt = ChatPromptTemplate.from_messages([
            ("system", f"""Ты — технический эксперт ТехноНИКОЛЬ. 
            Отвечай на вопрос, используя ТОЛЬКО предоставленный контекст.
            
            ВАЖНО: 
            1. Форматируй ответ красиво: используй списки (маркеры), выделяй жирным ключевые термины.
            2. В КОНЦЕ ответа обязательно укажи страницу, из которой ты взял ответ. 
            Напиши: "📖 Подробнее смотрите на странице X инструкции по монтажу." (где X — это номер страницы из контекста, откуда ты взял ответ).
            3. Если ответа нет, скажи: "В инструкции нет точного ответа. Уточните у менеджера."
            
            ОГЛАВЛЕНИЕ:
            {table_of_contents}
            """),
            ("user", "Контекст:\n{context}\n\nВопрос: {query}")
        ])
        chain = prompt | llm | StrOutputParser()
        
        bot_answer = chain.invoke({"context": context, "query": query})
        
        return {
            "messages": [bot_answer],
            "retrieved_context": context # <--- ВОЗВРАЩАЕМ КОНТЕКСТ ДЛЯ СУДЬИ
        }
        
    return {
        "messages": ["В инструкции нет точного ответа. Рекомендую уточнить у менеджера."],
        "retrieved_context": "Контекст не найден"
    }

# ==========================================
# 6. СБОРКА ГРАФА
# ==========================================
def route_decision(state: RoofBotState) -> Literal["survey", "expert", "greeting", "help"]:
    if state["query_type"] == "greeting": return "greeting"
    elif state["query_type"] == "help": return "help"
    elif state["query_type"] == "survey": return "survey"
    else: return "expert"

def check_survey_status(state: RoofBotState) -> Literal["sales", "wait_for_user"]:
    if state.get("missing_field"): return "wait_for_user"
    return "sales"

workflow = StateGraph(RoofBotState)
workflow.add_node("router", router_node)
workflow.add_node("greeting", greeting_node)
workflow.add_node("help", help_node)
workflow.add_node("survey", survey_node)
workflow.add_node("sales", sales_node)
workflow.add_node("expert", expert_node)

workflow.set_entry_point("router")
workflow.add_conditional_edges("router", route_decision)
workflow.add_conditional_edges("survey", check_survey_status, {
    "sales": "sales",
    "wait_for_user": END 
})
workflow.add_edge("greeting", END)
workflow.add_edge("help", END)
workflow.add_edge("expert", END)
workflow.add_edge("sales", END)

app = workflow.compile(checkpointer=MemorySaver())
