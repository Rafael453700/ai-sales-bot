import operator
import os
import re
import math
import pdfplumber
import pandas as pd
from typing import Annotated, TypedDict, Literal, Optional
from dotenv import load_dotenv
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
# 1. НАСТРОЙКА И ИНИЦИАЛИЗАЦИЯ
# ==========================================
load_dotenv()

GIGACHAT_CREDENTIALS = os.getenv("GIGACHAT_CREDENTIALS", "")
GIGACHAT_SCOPE = os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")

llm = GigaChat(
    credentials=GIGACHAT_CREDENTIALS, 
    scope=GIGACHAT_SCOPE, 
    model="GigaChat-2", 
    temperature=0.1, 
    verify_ssl_certs=False, 
    timeout=60, 
    max_retries=1
)

print("Загрузка баз знаний (PDF и Прайс)...")

# ==========================================
# 2. ЗАГРУЗКА PDF С ОГЛАВЛЕНИЕМ И СТРАНИЦАМИ
# ==========================================
pdf_file = "Инструкция по монтажу.pdf"
chunks = []
metadatas = []
table_of_contents = ""

# Читаем первые 3 страницы для оглавления
with pdfplumber.open(pdf_file) as pdf:
    for page_num in range(min(3, len(pdf.pages))):
        text = pdf.pages[page_num].extract_text()
        if text:
            table_of_contents += text + "\n"

    # Нарезаем весь документ для RAG
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=350, chunk_overlap=50)
    for page_num, page in enumerate(pdf.pages, start=1):
        text = page.extract_text()
        if text:
            for chunk in text_splitter.split_text(text):
                chunks.append(chunk)
                metadatas.append({"page": page_num})

embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
vectorstore = Chroma.from_texts(texts=chunks, embedding=embeddings, metadatas=metadatas)

# ==========================================
# 3. РАБОТА С EXCEL
# ==========================================
ROLL_AREAS = {"12": 52.5, "15": 42.0, "18": 31.5, "20": 31.5}

def get_membrane_price(thickness, area=None):
    try:
        df = pd.read_excel("Прайс.xlsx", header=None)
        match = re.search(r'(\d+[.,]?\d*)', str(thickness))
        if not match:
            return "Не удалось распознать толщину."
        requested = float(match.group(1).replace(',', '.'))
        
        for index, row in df.iterrows():
            match_row = re.search(r'v-rp\s+(\d+[.,]?\d*)\s*мм', str(row[1]).lower())
            if match_row:
                excel_t = float(match_row.group(1).replace(',', '.'))
                if abs(requested - excel_t) < 0.01:
                    price_str = str(row[4]).replace('₽', '').replace('\xa0', '').replace(' ', '').strip()
                    price = float(price_str)
                    
                    if area is None:
                        return "Мембрана: " + str(row[1]) + "\nАртикул: " + str(row[2]) + "\nЦена за рулон: " + f"{price:,.2f} руб."
                    
                    aw = area * 1.15
                    key = str(int(excel_t * 10))
                    if key == "2": key = "20"
                    ra = ROLL_AREAS.get(key, 42.0)
                    rolls = math.ceil(aw / ra)
                    total = rolls * price
                    bought = rolls * ra
                    left = bought - aw
                    warn = "\n\n⚠️ Запас " + str(round(left, 1)) + " м²." if left > (aw * 0.2) else ""
                    
                    return "Площадь: " + str(int(area)) + " м2.\nС нахлестами: " + str(round(aw, 1)) + " м2.\nМембрана: " + str(row[1]) + "\nРулонов: " + str(rolls) + " шт.\nИТОГО: " + f"{total:,.2f} руб." + warn
    except Exception as e:
        return "Ошибка чтения прайса: " + str(e)
    return "Мембрана толщиной " + str(thickness) + " не найдена."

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
    retrieved_context: Optional[str]

# ==========================================
# 5. УЗЛЫ ГРАФА
# ==========================================
def router_node(state):
    messages = state["messages"]
    cur = messages[-1].lower().strip()
    
    # Жесткие правила (мгновенный ответ без GigaChat)
    if any(w in cur for w in ["привет", "здравствуй", "добрый день"]):
        return {"query_type": "greeting"}
    if any(w in cur for w in ["что умеешь", "чем помочь", "твои функции"]):
        return {"query_type": "help"}

    if len(messages) >= 2:
        last_bot = messages[-2].lower()
        if ("основание" in last_bot or "площадь" in last_bot or "эксплуатируемой" in last_bot) and len(cur) < 20:
            return {"query_type": "survey"}
            
    hist = "\n".join(messages[-4:])
    sysp = "Ты классификатор. 1 GREETING здоровается. 2 HELP что умеешь. 3 EXPERT технический вопрос. 4 SALES рассчитать купить. Ответь одним словом."
    prompt = ChatPromptTemplate.from_messages([("system", sysp), ("user", "История:\n{history}")])
    
    result = (prompt | llm | StrOutputParser()).invoke({"history": hist}).strip().upper()
    
    if "GREETING" in result: return {"query_type": "greeting"}
    elif "HELP" in result: return {"query_type": "help"}
    elif "SALES" in result: return {"query_type": "survey"}
    else: return {"query_type": "complex"}

def greeting_node(state):
    return {"messages": ["Здравствуйте! Я AI-консультант ТехноНИКОЛЬ по кровлям. Чем помочь?"]}

def help_node(state):
    return {"messages": ["Я умею: 1 Считать сметы. 2 Готовить КП. 3 Отвечать на технические вопросы по монтажу."]}

def survey_node(state):
    hist = "\n".join(state["messages"])
    sysp = "Извлеки из диалога: area (число), base_type (бетон/профлист/дерево), is_exploited (true/false), what_to_calc (мембрана/крепеж). Верни ТОЛЬКО JSON. Если чего-то нет — null."
    prompt = ChatPromptTemplate.from_messages([("system", sysp), ("user", "История:\n{history}")])
    
    try:
        ex = (prompt | llm | JsonOutputParser()).invoke({"history": hist})
        area = ex.get("area")
        base = ex.get("base_type")
        expl = ex.get("is_exploited")
        calc = ex.get("what_to_calc") or "мембрана"
        
        if area is None: return {"messages": ["Какая площадь кровли (кв.м)?"], "missing_field": "area"}
        if base is None: return {"messages": ["Какое основание? (Бетон, профлист, дерево)"], "missing_field": "base_type"}
        if expl is None: return {"messages": ["Кровля эксплуатируемая?"], "missing_field": "is_exploited"}
        
        th = "2,0" if expl else ("1,5" if "профлист" in str(base).lower() or "дерево" in str(base).lower() else "1,2")
        
        return {"area": float(area), "base_type": base, "is_exploited": expl, "thickness": th, "what_to_calc": calc, "missing_field": None}
    except Exception as e:
        return {"messages": ["Уточните площадь и тип основания."], "missing_field": "unknown"}

def sales_node(state):
    area = state.get("area")
    th = state.get("thickness")
    base = state.get("base_type")
    calc = state.get("what_to_calc", "мембрана")
    
    if calc == "крепеж": 
        return {"messages": ["Для расчета крепежа нужна проектная документация."]}
    
    kp_text = get_membrane_price(th, area)
    
    # Извлекаем данные для PDF
    rolls = 0
    total_price = 0
    match_rolls = re.search(r'Рулонов:\s*(\d+)', kp_text, re.IGNORECASE)
    if match_rolls: rolls = int(match_rolls.group(1))
    
    match_total = re.search(r'ИТОГО:\s*([\d\s,\.]+)', kp_text)
    if match_total: total_price = float(match_total.group(1).replace(' ', '').replace(',', ''))
    
    expl = "эксплуатируемой" if state.get("is_exploited") else "технической"
    msg = "Для " + expl + " кровли по основанию '" + str(base) + "' выбрана мембрана " + str(th) + " мм.\n\n" + kp_text
    
    return {
        "messages": [msg], 
        "thickness": th,
        "rolls": rolls,
        "total_price": total_price
    }

def expert_node(state):
    print("--- ЭКСПЕРТ ---")
    query = state["messages"][-1]
    q = query.lower()
    sq = query
    
    # 1. Проверка по КАРТЕ ФАКТОВ
    if any(w in q for w in ["пожар", "горюч", "воспламен"]):
        return {"messages": [FACT_CARD["пожаробезопасность"]["answer"]]}
    if any(w in q for w in ["срок службы", "сколько служит", "долговечн"]):
        return {"messages": [FACT_CARD["срок службы"]["answer"]]}
    if "рубероид" in q:
        fact = FACT_CARD["сравнение с рубероидом"]
        return {"messages": [f"⚠️ {fact['answer']}\n\n(Источник: общие отраслевые данные)."]}
    
    # 2. Улучшенные алиасы (из нового графа)
    if "фен" in q and "температур" in q: sq = "рабочая температура ручного фена 450 550"
    if "саморез" in q or "острие" in q: sq = "острие самореза должно выходить из металла не менее чем на 15 мм"
    if "выход" in q and "кровл" in q: sq = "запрещается выход и передвижение по незащищенным участкам кровли при температуре окружающей среды ниже отметки -15"
    if "ярус" in q or "поддон" in q: sq = "хранение рулонов на поддонах в горизонтальном положении не более чем в два яруса"
    if "пароизоля" in q and "нахлест" in q: sq = "продольные и торцевые нахлесты пароизоляции должны составлять величину не менее 100 мм"
    if "рассеч" in q or "противопожар" in q: sq = "противопожарные рассечки из негорючих материалов шириной не менее 2 м"
    if "разделительн" in q or "стеклохолст" in q: sq = "разделительный слой из стеклохолста развесом не менее 100 г/м2 в случае применения горючих видов теплоизоляции"
    if "сварн" in q and "шов" in q and "ширин" in q: sq = "ширина качественно выполненного сварного шва не менее 30 мм"
    if "вырез" in q or "смен" in q: sq = "проверка сварных швов контрольными вырезами в течение рабочей смены не менее 3-х раз"
    if "v-rp" in q or "монтаж разрешен" in q: sq = "LOGICROOF V-RP монтаж разрешен до -20"

    # 3. Поиск в PDF
    results = vectorstore.similarity_search_with_relevance_scores(sq, k=4, score_threshold=0.0)
    if results:
        parts = []
        for doc, score in results:
            pg = doc.metadata.get("page", "?")
            parts.append("--- Страница " + str(pg) + " ---\n" + doc.page_content)
        ctx = "\n\n".join(parts)
        
        sysp = f"""Ты технический эксперт ТехноНИКОЛЬ. Отвечай ТОЛЬКО по контексту. 
        ПРАВИЛА: 
        1) Дай короткий прямой ответ с числом и единицей измерения. 
        2) Если в контексте несколько чисел, выбери то, которое относится именно к объекту вопроса. 
        3) Если ответа нет, напиши: В инструкции нет точного ответа. 
        4) В конце обязательно добавь: Стр. X.
        
        ОГЛАВЛЕНИЕ (для ориентира): {table_of_contents[:1000]}"""
        
        prompt = ChatPromptTemplate.from_messages([("system", sysp), ("user", "Контекст:\n{context}\n\nВопрос: {query}")])
        chain = prompt | llm | StrOutputParser()
        ans = chain.invoke({"context": ctx, "query": query})
        return {"messages": [ans], "retrieved_context": ctx}
        
    return {"messages": ["В инструкции нет точного ответа. Уточните у менеджера."], "retrieved_context": "Не найдено"}

def route_decision(state):
    qt = state["query_type"]
    if qt == "greeting": return "greeting"
    elif qt == "help": return "help"
    elif qt == "survey": return "survey"
    else: return "expert"

def check_survey_status(state):
    return "wait_for_user" if state.get("missing_field") else "sales"

# ==========================================
# 6. СБОРКА
# ==========================================
workflow = StateGraph(RoofBotState)
workflow.add_node("router", router_node)
workflow.add_node("greeting", greeting_node)
workflow.add_node("help", help_node)
workflow.add_node("survey", survey_node)
workflow.add_node("sales", sales_node)
workflow.add_node("expert", expert_node)

workflow.set_entry_point("router")
workflow.add_conditional_edges("router", route_decision)
workflow.add_conditional_edges("survey", check_survey_status, {"sales": "sales", "wait_for_user": END})

workflow.add_edge("greeting", END)
workflow.add_edge("help", END)
workflow.add_edge("expert", END)
workflow.add_edge("sales", END)

app = workflow.compile(checkpointer=MemorySaver())
