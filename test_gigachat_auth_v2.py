import requests
import uuid
import os
from dotenv import load_dotenv

# Загружаем переменные из вашего .env файла
load_dotenv()

# Получаем ключ из переменной окружения и убираем возможные пробелы по краям
AUTH_KEY = os.getenv("GIGACHAT_CREDENTIALS", "").strip()

if not AUTH_KEY:
    print("❌ Ключ GIGACHAT_CREDENTIALS не найден в файле .env")
    exit()

print(f"ℹ️  Используется ключ (первые 10 символов): {AUTH_KEY[:10]}...")

url = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
payload = "scope=GIGACHAT_API_PERS"
headers = {
    "Content-Type": "application/x-www-form-urlencoded",
    "RqUID": str(uuid.uuid4()),
    # ВАЖНО: Используем Basic, а не Bearer
    "Authorization": f"Basic {AUTH_KEY}"
}

try:
    response = requests.post(url, data=payload, headers=headers, verify=False, timeout=10)
    if response.status_code == 200:
        print("✅ Ключ действителен! Сервер вернул токен.")
        # print(response.json()) # Можно раскомментировать, чтобы увидеть ответ
    else:
        print(f"❌ Ошибка {response.status_code}:")
        print(response.text)
except Exception as e:
    print(f"❌ Ошибка соединения: {e}")