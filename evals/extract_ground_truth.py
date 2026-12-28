import pdfplumber
import os

# Путь к полному PDF (он лежит на уровень выше, в папке "Отдел продаж")
PDF_PATH = "../Инструкция по монтажу.pdf"
OUTPUT_PATH = "ground_truth_raw.txt"

# Страницы, на которых мы ожидаем найти ответы (по нашим вопросам)
TARGET_PAGES = {
    19: "Вопрос 9: При какой температуре запрещен выход на кровлю?",
    31: "Вопрос 3: Какой минимальный нахлест пароизоляции? / Вопрос 6: Разделительный слой",
    33: "Вопрос 10: На сколько мм острие самореза выходит из металла?",
    41: "Вопрос 5: В каком диапазоне температур ставить ручной фен? (часть 1)",
    42: "Вопрос 5: В каком диапазоне температур ставить ручной фен? (часть 2)",
    43: "Вопрос 5: В каком диапазоне температур ставить ручной фен? (часть 3)",
    45: "Вопрос 4: Какой минимальной ширины сварной шов?",
    47: "Вопрос 7: Как часто проверять швы вырезами за смену?",
    135: "Вопрос 8: Какой ширины противопожарные рассечки?"
}

print(f"Открываю файл: {PDF_PATH}")

if not os.path.exists(PDF_PATH):
    print(f"❌ ОШИБКА: Файл не найден по пути {PDF_PATH}")
    print("Проверь, что скрипт лежит в папке 'evals', а PDF — в папке 'Отдел продаж'.")
else:
    with pdfplumber.open(PDF_PATH) as pdf:
        print(f"✅ PDF открыт. Всего страниц: {len(pdf.pages)}\n")
        
        with open(OUTPUT_PATH, "w", encoding="utf-8") as out_file:
            for page_num, description in TARGET_PAGES.items():
                if page_num > len(pdf.pages):
                    print(f"⚠️ Страница {page_num} не существует в этом PDF!")
                    continue
                
                # В pdfplumber страницы нумеруются с 0, поэтому page_num - 1
                page = pdf.pages[page_num - 1]
                text = page.extract_text()
                
                out_file.write("=" * 60 + "\n")
                out_file.write(f"СТРАНИЦА {page_num} | {description}\n")
                out_file.write("=" * 60 + "\n")
                
                if text:
                    out_file.write(text + "\n")
                    print(f"✅ Страница {page_num} обработана.")
                else:
                    out_file.write("[Текст не распознан. Возможно, это картинка]\n")
                    print(f"⚠️ Страница {page_num} пустая (картинка).")
                
                out_file.write("\n\n")
                
    print(f"\n🎉 ГОТОВО! Результат сохранен в файл: {OUTPUT_PATH}")
    print("Открой его в Блокноте и скопируй нужные цифры в dataset.csv")
