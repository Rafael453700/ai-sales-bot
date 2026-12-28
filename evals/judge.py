import json
import re
from langchain_gigachat.chat_models import GigaChat
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

# Настройки GigaChat (вставь свои credentials, если они отличаются от тех, что в graph.py)
GIGACHAT_CREDENTIALS = os.getenv("GIGACHAT_CREDENTIALS", "") 
GIGACHAT_SCOPE = "GIGACHAT_API_PERS"

# Создаем отдельную модель для судьи с temperature=0 (чтобы он был максимально объективным)
judge_llm = GigaChat(
    credentials=GIGACHAT_CREDENTIALS,
    scope=GIGACHAT_SCOPE,
    model="GigaChat-2",
    temperature=0.0,
    verify_ssl_certs=False,
    timeout=60,
    max_retries=2
)

# ==========================================
# 1. СУДЬЯ: FAITHFULNESS
# ==========================================
faithfulness_prompt = ChatPromptTemplate.from_messages([
    ("system", """Ты — строгий эксперт по оценке ИИ. Твоя задача — проверить, не выдумал ли бот информацию.
    Тебе дан КОНТЕКСТ (то, что бот нашел в инструкции) и ОТВЕТ (то, что бот написал клиенту).
    
    Правила:
    1. Если все утверждения в ОТВЕТЕ подтверждаются КОНТЕКСТОМ — ставь score: 1.0.
    2. Если бот добавил информацию, которой НЕТ в контексте (даже если она верна в реальности) — ставь score: 0.0.
    3. Если ответ частично подтверждается — ставь 0.5.
    
    Верни ТОЛЬКО JSON: {{"score": float, "reason": "краткое объяснение на русском"}}"""),
    ("user", "КОНТЕКСТ:\n{context}\n\nОТВЕТ:\n{answer}")
])

def judge_faithfulness(context: str, answer: str) -> dict:
    chain = faithfulness_prompt | judge_llm | JsonOutputParser()
    try:
        return chain.invoke({"context": context, "answer": answer})
    except Exception as e:
        return {"score": 0.0, "reason": f"Ошибка судьи: {e}"}

# ==========================================
# 2. СУДЬЯ: RELEVANCY
# ==========================================
relevancy_prompt = ChatPromptTemplate.from_messages([
    ("system", """Ты — строгий эксперт по оценке ИИ. Твоя задача — проверить, отвечает ли бот на вопрос клиента.
    Тебе дан ВОПРОС и ОТВЕТ бота.
    
    Правила:
    1. Если ОТВЕТ полностью раскрывает суть вопроса — ставь score: 1.0.
    2. Если ОТВЕТ уходит от темы или дает общие фразы — ставь 0.0.
    3. Если ОТВЕТ частично отвечает (не хватает цифры) — ставь 0.5.
    
    ВАЖНО: Если бот пишет «не менее X» или «до X» — это считается ПОЛНЫМ ответом, ставь 1.0.
    
    Верни ТОЛЬКО JSON: {{"score": float, "reason": "краткое объяснение на русском"}}"""),
    ("user", "ВОПРОС:\n{question}\n\nОТВЕТ:\n{answer}")
])

def judge_relevancy(question: str, answer: str) -> dict:
    chain = relevancy_prompt | judge_llm | JsonOutputParser()
    try:
        return chain.invoke({"question": question, "answer": answer})
    except Exception as e:
        return {"score": 0.0, "reason": f"Ошибка судьи: {e}"}

# ==========================================
# 3. МАТЕМАТИЧЕСКАЯ ПРОВЕРКА: NUMERIC MATCH
# ==========================================
def judge_numeric_match(ground_truth: str, answer: str) -> dict:
    """
    Ищет все числа в эталоне и ответе. Понимает цифры и слова.
    """
    words_to_numbers = {
        "ноль": 0, "один": 1, "два": 2, "три": 3, "четыре": 4, "пять": 5,
        "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
        "пятнадцать": 15, "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50
    }
    
    def extract_numbers(text):
        # Ищем цифры
        nums = set(re.findall(r'\b\d+(?:[.,]\d+)?\b', text))
        # Ищем числительные прописью
        for word, num in words_to_numbers.items():
            if word in text.lower():
                nums.add(str(num))
        return nums

    gt_numbers = extract_numbers(ground_truth)
    ans_numbers = extract_numbers(answer)
    
    if not gt_numbers:
        return {"score": 1.0, "reason": "В эталоне нет цифр, проверка не требуется"}
        
    missing = gt_numbers - ans_numbers
    
    if not missing:
        return {"score": 1.0, "reason": "Все ключевые цифры совпадают"}
    else:
        return {"score": 0.0, "reason": f"В ответе не хватает цифр из эталона: {missing}"}

# ==========================================
# ТЕСТОВЫЙ БЛОК (в самом низу файла, без отступов!)
# ==========================================
if __name__ == "__main__":
    print("Тестируем судей...")
    
    try:
        # Тест 1: Faithfulness
        print("Отправляю запрос 1 (Faithfulness)...")
        res1 = judge_faithfulness("Монтаж разрешен до -20°С", "Монтаж можно делать при -20°С.")
        print(f"Faithfulness: {res1}\n")
        
        # Тест 2: Relevancy
        print("Отправляю запрос 2 (Relevancy)...")
        res2 = judge_relevancy("Какая температура фена?", "Монтаж разрешен до -20°С.")
        print(f"Relevancy: {res2}\n")
        
        # Тест 3: Numeric
        print("Проверяю цифры (Numeric)...")
        res3 = judge_numeric_match("не менее 3-х раз", "не менее трех раз")
        print(f"Numeric: {res3}\n")
        
    except Exception as e:
        print("\n❌ ПРОИЗОШЛА ОШИБКА:")
        import traceback
        traceback.print_exc()

    print("\n--- ТЕСТ ЗАВЕРШЕН ---")
    input("Нажми Enter, чтобы закрыть окно...")
    
       
