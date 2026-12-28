import os
import json
from datetime import datetime, timedelta
from docxtpl import DocxTemplate

# Загружаем реквизиты компании
with open("company_info.json", "r", encoding="utf-8") as f:
    COMPANY = json.load(f)

def get_next_kp_number():
    """Возвращает последовательный номер КП (0001, 0002 и т.д.)"""
    counter_file = "kp_counter.txt"
    if not os.path.exists(counter_file):
        with open(counter_file, "w") as f:
            f.write("0")
    with open(counter_file, "r") as f:
        num = int(f.read())
    num += 1
    with open(counter_file, "w") as f:
        f.write(str(num))
    return f"{num:04d}"

def generate_kp(client_data: dict, calculation_data: dict) -> str:
    """
    client_data: {"name": "Иван", "phone": "+7999...", "company": "ООО Ромашка", "inn": "..."}
    calculation_data: {"membrane_name": "...", "rolls": 28, "price_per_roll": 57454, "total_price": 1608712}
    """
    doc = DocxTemplate("КП_шаблон.docx")

    # Формируем контекст для подстановки в шаблон
    context = {
        "kp_number": get_next_kp_number(),
        "kp_date": datetime.now().strftime("%d.%m.%Y"),
        "client_name": client_data.get("company", "Частное лицо"),
        "client_inn": client_data.get("inn", "-"),
        "client_address": client_data.get("address", "-"),
        "contact_person": client_data.get("name", "Клиент"),
        "subject": f"Поставка кровельных материалов ({calculation_data['membrane_name']})",

        # Данные для таблицы (цикл {%tr for item in items %})
        "items": [
            {
                "name": calculation_data["membrane_name"],
                "qty": calculation_data["rolls"],
                "unit": "шт.",
                "price": f"{calculation_data['price_per_roll']:,.2f}",
                "total": f"{calculation_data['total_price']:,.2f}"
            }
        ],
        "subtotal": f"{calculation_data['total_price']:,.2f}",
        "discount": "0.00",
        "total_price": f"{calculation_data['total_price']:,.2f}",
        "delivery_time": "3-5 рабочих дней",
        "payment_terms": "100% предоплата",
        "valid_until": (datetime.now() + timedelta(days=14)).strftime("%d.%m.%Y"),
    }

    # Рендерим документ (заполняем шаблон)
    doc.render(context)

    # Сохраняем как Word
    docx_path = f"КП_{context['kp_number']}.docx"
    pdf_path = f"КП_{context['kp_number']}.pdf"
    doc.save(docx_path)

    # --- КОНВЕРТАЦИЯ В PDF (Двойная защита) ---
    pdf_created = False
    
    # Способ 1: Пробуем docx2pdf (через установленный MS Word)
    try:
        from docx2pdf import convert
        convert(docx_path, pdf_path)
        if os.path.exists(pdf_path):
            pdf_created = True
            print(f"✅ PDF успешно создан (через docx2pdf): {pdf_path}")
    except Exception as e:
        print(f"⚠️ Способ 1 (docx2pdf) не сработал: {e}")

    # Способ 2: Если docx2pdf не сработал, пробуем напрямую через COM-объекты Windows
    if not pdf_created:
        try:
            import win32com.client
            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            doc_com = word.Documents.Open(os.path.abspath(docx_path))
            doc_com.SaveAs(os.path.abspath(pdf_path), FileFormat=17) # 17 = формат PDF
            doc_com.Close()
            word.Quit()
            
            if os.path.exists(pdf_path):
                pdf_created = True
                print(f"✅ PDF успешно создан (через win32com): {pdf_path}")
        except Exception as e:
            print(f"❌ Способ 2 (win32com) тоже не сработал: {e}")

    # Возвращаем путь к PDF, если он создан, иначе к DOCX
    if pdf_created:
        return pdf_path
    else:
        print("⚠️ PDF не создан. Возвращаю Word-файл.")
        return docx_path
