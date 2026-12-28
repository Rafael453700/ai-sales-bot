import re
import csv

# --- 1. Читаем извлеченный текст ---
with open("ground_truth_raw.txt", "r", encoding="utf-8") as f:
    raw_text = f.read()

# Разбиваем текст по страницам
pages = {}
current_page = None
for line in raw_text.split("\n"):
    if line.startswith("СТРАНИЦА"):
        current_page = int(re.search(r"СТРАНИЦА (\d+)", line).group(1))
        pages[current_page] = ""
    elif current_page:
        pages[current_page] += line + "\n"

# --- 2. Формируем датасет ---
questions = [
    (1, "При какой минимальной температуре разрешен монтаж LOGICROOF V-RP?", 8, "temperature"),
    (2, "Сколько ярусов максимум хранить рулоны на поддонах?", 10, "storage"),
    (3, "Какой минимальный нахлест пароизоляции?", 31, "overlap"),
    (4, "Какой минимальной ширины сварной шов?", 45, "weld"),
    (5, "В каком диапазоне температур ставить ручной фен?", 41, "temperature"),
    (6, "Какой разделительный слой на горючих утеплителях?", 31, "separator"),
    (7, "Как часто проверять швы вырезами за смену?", 47, "weld"),
    (8, "Какой ширины противопожарные рассечки?", 135, "fire"),
    (9, "При какой температуре запрещен выход на кровлю?", 19, "safety"),
    (10, "На сколько мм острие самореза выходит из металла?", 33, "fastener")
]

# --- 3. Пишем CSV ---
with open("dataset_auto.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "question", "ground_truth_answer", "source_page", "category"])
    for q_id, q_text, page, cat in questions:
        if page in pages:
            # Берем весь текст страницы, убираем лишние пробелы и переносы
            page_text = re.sub(r'\s+', ' ', pages[page]).strip()
            # Обрезаем до 500 символов, чтобы CSV не раздулся
            answer = page_text[:500] + ("..." if len(page_text) > 500 else "")
        else:
            answer = "СТРАНИЦА НЕ НАЙДЕНА В PDF"
            
        writer.writerow([q_id, q_text, answer, page, cat])

print("✅ Готово! Создан файл dataset_auto.csv")
print("Открой его в Блокноте. Там будет полный текст страниц.")
