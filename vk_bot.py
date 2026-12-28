import asyncio
import os
import requests
import threading
import re
from vkbottle.bot import Bot, Message
from vkbottle import DocMessagesUploader
from graph import app 
from pdf_generator import generate_kp

TOKEN = os.getenv("VK_TOKEN", "")
bot = Bot(token=TOKEN)

user_sessions = {}
active_users = set() 

gigachat_semaphore = asyncio.Semaphore(1)
pdf_lock = threading.Lock()

async def send_file_to_vk(user_id: int, file_path: str, caption: str) -> bool:
    try:
        uploader = DocMessagesUploader(bot.api)
        attachment = await uploader.upload(
            file_source=file_path,
            peer_id=user_id,
            title=os.path.basename(file_path)
        )
        await bot.api.messages.send(
            peer_id=user_id,
            message=caption,
            attachment=attachment,
            random_id=0
        )
        print(f"✅ Файл {file_path} отправлен.")
        return True
    except Exception as e:
        print(f"❌ Ошибка отправки файла: {e}")
        return False

@bot.on.message()
async def handle_message(message: Message):
    # Игнорируем исходящие сообщения (чтобы бот не читал сам себя)
    if getattr(message, "out", False):
        return

    user_id = message.from_id
    
    # Защита от дублей ВК
    if user_id in active_users:
        print(f"⚠️ Пользователь {user_id} уже в обработке. Игнорируем дубль.")
        return
        
    active_users.add(user_id)
    
    try:
        await process_message(message)
    finally:
        active_users.discard(user_id)

async def process_message(message: Message):
    user_text = message.text
    user_id = message.from_id
    if not user_text: return

    print(f"\n📥 ПРИШЛО: '{user_text}'")

    if user_id not in user_sessions:
        user_sessions[user_id] = {"stage": "chat", "data": {}, "calc": None}
    
    session = user_sessions[user_id]

    # Сбор данных для КП
    if session["stage"] == "wait_for_name":
        session["data"]["name"] = user_text
        session["stage"] = "wait_for_phone"
        await message.answer(f"Приятно познакомиться, {user_text}! Укажите ваш номер телефона.")
        return

    if session["stage"] == "wait_for_phone":
        session["data"]["phone"] = user_text
        session["stage"] = "wait_for_company"
        await message.answer("Укажите название вашей компании (или «нет»).")
        return

    if session["stage"] == "wait_for_company":
        session["data"]["company"] = user_text
        session["stage"] = "wait_for_inn"
        await message.answer("Укажите ИНН компании (или «-»).")
        return

    if session["stage"] == "wait_for_inn":
        session["data"]["inn"] = user_text
        session["stage"] = "generate_pdf"
        await message.answer("⏳ Формирую официальное КП в PDF...")
        
        try:
            with pdf_lock:
                pdf_path = generate_kp(client_data=session["data"], calculation_data=session["calc"])
            
            if pdf_path.endswith('.pdf') or pdf_path.endswith('.docx'):
                await send_file_to_vk(user_id, pdf_path, f"✅ {session['data']['name']}, ваше КП готово!")
            else:
                await message.answer("❌ Не удалось сгенерировать PDF.")
        except Exception as e:
            print(f"Ошибка генерации: {e}")
            await message.answer("❌ Ошибка при создании PDF.")
        
        user_sessions[user_id] = {"stage": "chat", "data": {}, "calc": None}
        return

    # Перехват "Да"
    if session.get("calc") and session.get("stage") == "chat" and user_text.lower() in ["да", "сделай кп", "подготовь кп"]:
        session["stage"] = "wait_for_name"
        await message.answer("📝 Отлично! Как Вас зовут?")
        return

    # Обычный диалог с графом
    await message.answer("⏳ Анализирую запрос...")
    config = {"configurable": {"thread_id": f"vk_user_{user_id}"}}

    try:
        async with gigachat_semaphore:
            # Добавляем таймаут 90 секунд
            final_state = await asyncio.wait_for(
                asyncio.to_thread(app.invoke, {"messages": [user_text]}, config),
                timeout=90
            )
            
    except asyncio.TimeoutError:
        print("❌ Таймаут: GigaChat не ответил за 90 секунд")
        await message.answer("⚠️ Нейросеть не отвечает. Попробуйте позже.")
        return
    except Exception as e:
        print(f"❌ Критическая ошибка графа: {e}")
        await message.answer("❌ Произошла ошибка при обработке.")
        return
        
    try:
        bot_reply = final_state["messages"][-1]
        
        if "инструкции по монтажу" in bot_reply:
            instruction_path = "Инструкция по монтажу.pdf"
            if os.path.exists(instruction_path):
                success = await send_file_to_vk(user_id, instruction_path, "📖 Инструкция во вложении.")
                if not success:
                    await message.answer(f"{bot_reply}\n\n(⚠️ ВК не дал прикрепить файл, но вот ваш ответ).")
                return
            else:
                await message.answer(bot_reply)
                return

        if "ИТОГО:" in bot_reply:
            rolls = 0
            total = 0
            
            match_rolls = re.search(r'рулонов:\s*(\d+)', bot_reply)
            if match_rolls: 
                rolls = int(match_rolls.group(1))
            
            match_total = re.search(r'ИТОГО:\s*([\d\s,\.]+)', bot_reply)
            if match_total: 
                total = float(match_total.group(1).replace(' ', '').replace(',', ''))
            
            thickness = final_state.get("thickness", "1,5")
                
            session["calc"] = {
                "membrane_name": f"Мембрана LOGICROOF V-RP {thickness} мм",
                "rolls": rolls,
                "price_per_roll": total / rolls if rolls > 0 else 0,
                "total_price": total
            }
            await message.answer(f"🤖 {bot_reply}\n\n📄 **Подготовить КП в PDF?** Напишите «Да».")
        else:
            await message.answer(f"🤖 {bot_reply}")
            
    except Exception as e:
        print(f"❌ Ошибка при формировании ответа ВК: {e}")
        await message.answer("❌ Произошла ошибка при формировании ответа.")

if __name__ == "__main__":
    print("🚀 Бот ВКонтакте запущен!")
    bot.run_forever()
