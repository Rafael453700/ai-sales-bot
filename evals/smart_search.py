import pdfplumber
import re

PDF_PATH = "../Инструкция по монтажу.pdf"

questions = {
    1: ["монтаж", "разрешен", "-20"],
    2: ["яруса", "хранени"],
    3: ["нахлест", "пароизоляц"],
    4: ["ширин", "шов"],
    5: ["температур", "фен"],
    6: ["разделительн", "слой"],
    7: ["вырез", "смену"],
    8: ["рассечк", "ширин"],
    9: ["выход", "кровлю", "запрещ"],
    10: ["острие", "саморез"]
}

print("Читаю PDF (164 страницы)... Пожалуйста, подожди 10-15 секунд.")

all_sentences = []
with pdfplumber.open(PDF_PATH) as pdf:
    for page_num, page in enumerate(pdf.pages, start=1):
        text = page.extract_text()
        if text:
            # Разбиваем текст на предложения
            sentences = re.split(r'(?<=[.!?])\s+', text)
            for sent in sentences:
                # Убираем лишние пробелы и переносы
                clean_sent = re.sub(r'\s+', ' ', sent).strip()
                if len(clean_sent) > 15: # Игнорируем обрывки
                    all_sentences.append({"text": clean_sent, "page": page_num})

print(f"Всего предложений: {len(all_sentences)}. Ищу ответы...\n")

with open("answers_raw.txt", "w", encoding="utf-8") as out:
    for q_id, keywords in questions.items():
        out.write(f"\n{'='*50}\nВОПРОС {q_id}\n{'='*50}\n")
        found = 0
        for sent in all_sentences:
            # Проверяем, что ВСЕ ключевые слова есть в предложении
            if all(kw.lower() in sent["text"].lower() for kw in keywords):
                out.write(f"[Стр. {sent['page']}] {sent['text']}\n\n")
                found += 1
                if found >= 3: # Выводим максимум 3 варианта, чтобы не заспамить
                    break
        if found == 0:
            out.write("❌ Не найдено. Попробуй изменить ключевые слова.\n")

print("✅ Готово! Все ответы сохранены в файл: answers_raw.txt")
print("Открой его в Блокноте и скопируй нужные фразы в dataset.csv")
