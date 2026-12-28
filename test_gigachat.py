import requests
import uuid
import json

ENV_PATH = r"C:/Users/Admin/Desktop/Документы/книги/Отдел продаж/.env"

# 1. Читаем ключи
creds = ""
scope = "GIGACHAT_API_PERS"
with open(ENV_PATH, "r", encoding="utf-8") as f:
    for line in f:
        if line.startswith("GIGACHAT_CREDENTIALS="):
            creds = line.split("=", 1)[1].strip().strip('"').strip("'")
        elif line.startswith("GIGACHAT_SCOPE="):
            scope = line.split("=", 1)[1].strip().strip('"').strip("'")

print("1. Получаю токен...")
headers_oauth = {
    "Authorization": f"Basic {creds}",
    "Content-Type": "application/x-www-form-urlencoded",
    "Accept": "application/json",
    "RqUID": str(uuid.uuid4())
}
r_oauth = requests.post("https://ngw.devices.sberbank.ru:9443/api/v2/oauth", headers=headers_oauth, data={"scope": scope}, verify=False, timeout=30)

if r_oauth.status_code != 200:
    print(f"❌ ОШИБКА OAUTH: {r_oauth.text}")
else:
    token = r_oauth.json()["access_token"].strip()
    print("✅ Токен получен успешно.")
    
    # Заголовки строго по документации Сбера
    headers_chat = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "RqUID": str(uuid.uuid4())
    }
    
    # ВАРИАНТ А: Абсолютный минимум по документации
    print("\n--- ВАРИАНТ А: Строгий минимум с model='GigaChat' ---")
    payload_a = {
        "model": "GigaChat",
        "messages": [{"role": "user", "content": "Привет"}]
    }
    print("Отправляем:", json.dumps(payload_a))
    
    r_a = requests.post("https://ngw.devices.sberbank.ru:9443/api/v2/chat/completions", headers=headers_chat, json=payload_a, verify=False, timeout=30)
    print(f"СТАТУС: {r_a.status_code}")
    if r_a.status_code == 200:
        print("🎉 УСПЕХ! Ответ:", r_a.json()["choices"][0]["message"]["content"])
    else:
        print("ОТВЕТ ШЛЮЗА:", r_a.text[:300])

    # ВАРИАНТ Б: Без указания модели (иногда шлюз сам подставляет модель по scope)
    print("\n--- ВАРИАНТ Б: Без параметра 'model' ---")
    payload_b = {
        "messages": [{"role": "user", "content": "Привет"}]
    }
    print("Отправляем:", json.dumps(payload_b))
    
    r_b = requests.post("https://ngw.devices.sberbank.ru:9443/api/v2/chat/completions", headers=headers_chat, json=payload_b, verify=False, timeout=30)
    print(f"СТАТУС: {r_b.status_code}")
    if r_b.status_code == 200:
        print("🎉 УСПЕХ! Ответ:", r_b.json()["choices"][0]["message"]["content"])
    else:
        print("ОТВЕТ ШЛЮЗА:", r_b.text[:300])