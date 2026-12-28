from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
import uuid
import asyncio
import os
import shutil
import threading
import re

from graph import app
from pdf_generator import generate_kp

api = FastAPI()

api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Создаем папку для файлов, если ее нет
if not os.path.exists("pdf_files"):
    os.makedirs("pdf_files")

# Раздаем папку с файлами как статические
api.mount("/pdf", StaticFiles(directory="pdf_files"), name="pdf")

# ==========================================
# ЗАЩИТА ОТ ПЕРЕГРУЗОК
# ==========================================
# 1. Семафор для GigaChat (физлицам доступен 1 поток)
gigachat_semaphore = asyncio.Semaphore(1)

# 2. Блокировка для генерации PDF (Word COM не любит параллельность)
pdf_lock = threading.Lock()

class ChatRequest(BaseModel):
    text: str
    session_id: Optional[str] = None
    client_name: Optional[str] = None
    client_phone: Optional[str] = None
    client_company: Optional[str] = None
    client_inn: Optional[str] = None

class ChatResponse(BaseModel):
    reply: str
    session_id: str
    pdf_url: Optional[str] = None

@api.post("/chat", response_model=ChatResponse)
async def chat_endpoint(req: ChatRequest):
    session_id = req.session_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": session_id}}
    
    try:
        # Берем "билет" в очередь на GigaChat
        async with gigachat_semaphore:
            print(f"⏳ [GigaChat] Начало обработки запроса (сессия {session_id[:8]}...)")
            # Таймаут 90 секунд
            final_state = await asyncio.wait_for(
                asyncio.to_thread(app.invoke, {"messages": [req.text]}, config),
                timeout=90
            )
            print(f"✅ [GigaChat] Запрос обработан")
            
    except asyncio.TimeoutError:
        print(f"❌ Таймаут: GigaChat не ответил за 90 секунд")
        return ChatResponse(reply="⚠️ Нейросеть не отвечает. Попробуйте позже.", session_id=session_id)
    except Exception as e:
        print(f"❌ Ошибка в чате: {e}")
        return ChatResponse(reply="Произошла ошибка при обработке запроса.", session_id=session_id)
        
    try:
        reply = final_state["messages"][-1]
        pdf_url = None
        
        # --- ЛОГИКА ДЛЯ ИНСТРУКЦИИ ---
        if "инструкции по монтажу" in reply:
            if os.path.exists(os.path.join("pdf_files", "Инструкция по монтажу.pdf")):
                instruction_url = "http://127.0.0.1:8000/pdf/Инструкция по монтажу.pdf"
                reply += f"\n\n📥 [Скачать полную инструкцию]({instruction_url})"

        # --- ЛОГИКА ДЛЯ КП ---
        if "ИТОГО:" in reply:
            # Если пользователь просит КП, но не заполнил данные
            if not req.client_name or not req.client_company:
                # Добавляем предупреждение к ответу бота
                reply += "\n\n⚠️ Для выставления КП заполните реквизиты."
            else:
                # Данные заполнены, генерируем PDF
                rolls = 0
                total = 0
                
                # Ищем "рулонов" без учета регистра (и "Рулонов", и "рулонов")
                match_rolls = re.search(r'рулонов:\s*(\d+)', reply, re.IGNORECASE)
                if match_rolls: 
                    rolls = int(match_rolls.group(1))
                
                match_total = re.search(r'ИТОГО:\s*([\d\s,\.]+)', reply)
                if match_total: 
                    total = float(match_total.group(1).replace(' ', '').replace(',', ''))
                
                thickness = final_state.get("thickness", "1,5")
                
                calc_data = {
                    "membrane_name": f"Мембрана LOGICROOF V-RP {thickness} мм",
                    "rolls": rolls,
                    "price_per_roll": total / rolls if rolls > 0 else 0,
                    "total_price": total
                }
                client_data = {
                    "name": req.client_name,
                    "phone": req.client_phone or "-",
                    "company": req.client_company,
                    "inn": req.client_inn or "-"
                }
                
                try:
                    with pdf_lock:
                        print(f"📄 [PDF] Начало генерации (сессия {session_id[:8]}...)")
                        pdf_path = generate_kp(client_data, calc_data)
                        filename = os.path.basename(pdf_path)
                        
                        dest_path = os.path.join("pdf_files", filename)
                        if not os.path.exists(dest_path):
                            shutil.copy(pdf_path, dest_path)
                        
                        pdf_url = f"http://127.0.0.1:8000/pdf/{filename}"
                        print(f"✅ [PDF] Готово: {pdf_url}")
                        
                except Exception as e:
                    print(f"❌ Ошибка генерации PDF: {e}")
                    pdf_url = None
            
        return ChatResponse(reply=reply, session_id=session_id, pdf_url=pdf_url)
    except Exception as e:
         print(f"❌ Ошибка при формировании ответа: {e}")
         return ChatResponse(reply="Произошла ошибка при формировании ответа.", session_id=session_id)

@api.get("/health")
def health():
    return {"status": "ok"}
