# run_evals.py — Исправленная версия с обязательным заголовком RqUID
import base64
import csv
import sys
import time
import uuid
import requests

# === АБСОЛЮТНЫЕ ПУТИ ===
ENV_PATH = r"C:/Users/Admin/Desktop/Документы/книги/Отдел продаж/.env"
DATASET_PATH = r"C:/Users/Admin/Desktop/Документы/книги/Отдел продаж/eval_dataset.csv"
OUTPUT_PATH = r"C:/Users/Admin/Desktop/Документы/книги/Отдел продаж/eval_results_gigachat.csv"

API_OAUTH = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
API_CHAT = "https://ngw.devices.sberbank.ru:9443/api/v2/chat/completions"

def load_env(path):
    env = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                # Убираем возможные кавычки и пробелы
                env[key.strip()] = value.strip().strip('"').strip("'")
    except FileNotFoundError:
        print(f"❌ ОШИБКА: Файл .env не найден по пути: {path}")
        sys.exit(1)
    return env

def get_token(credentials, scope):
    # credentials уже в base64, используем напрямую
    headers = {
        "Authorization": f"Basic {credentials}",  # Убрали двойное кодирование!
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "RqUID": str(uuid.uuid4())
    }
    
    for verify in (True, False):
        try:
            r = requests.post(API_OAUTH, headers=headers, data={"scope": scope}, verify=verify, timeout=30)
            
            if r.status_code == 400:
                print(f"❌ Ошибка 400 от Сбербанка. Детали: {r.text}")
            
            r.raise_for_status()
            return r.json()["access_token"], verify
        except requests.exceptions.SSLError:
            continue
        except Exception as e:
            print(f"⚠️ Ошибка получения токена (verify={verify}): {e}")
            
    print("❌ Не удалось получить токен GigaChat.")
    sys.exit(1)

def ask_model(token, model, question, verify):
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Ты эксперт по кровельным материалам ТЕХНОНИКОЛЬ. Отвечай кратко, одним-двумя предложениями, строго по факту."},
            {"role": "user", "content": question},
        ],
        "temperature": 0.1,
    }
    try:
        r = requests.post(API_CHAT, headers=headers, json=payload, verify=verify, timeout=120)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"ОШИБКА API: {e}"

def main():
    print("🚀 Запуск оценки (evals) для отдела продаж...\n")
    
    env = load_env(ENV_PATH)
    credentials = env.get("GIGACHAT_CREDENTIALS", "")
    scope = env.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
    model = env.get("GIGACHAT_MODEL", "GigaChat")

    try:
        with open(DATASET_PATH, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        print(f"❌ ОШИБКА: Файл eval_dataset.csv не найден по пути: {DATASET_PATH}")
        sys.exit(1)

    print(f"✅ Загружено вопросов: {len(rows)}")
    print("⏳ Получаю токен GigaChat...")
    token, verify = get_token(credentials, scope)
    print("✅ Токен получен. Запускаю оценку...\n")

    results = []
    for i, row in enumerate(rows, 1):
        q = row.get("question", "").strip()
        truth = row.get("ground_truth", "").strip()
        print(f"[{i}/{len(rows)}] {q[:60]}...")
        
        answer = ask_model(token, model, q, verify)
        results.append({
            "id": row.get("id", i),
            "question": q,
            "ground_truth": truth,
            "model_response": answer
        })
        time.sleep(1) # Пауза, чтобы не перегрузить API

    try:
        with open(OUTPUT_PATH, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["id", "question", "ground_truth", "model_response"])
            writer.writeheader()
            writer.writerows(results)
        
        ok_count = sum(1 for r in results if not r["model_response"].startswith("ОШИБКА"))
        print("\n" + "="*50)
        print(f"🎉 ГОТОВО! Успешных ответов: {ok_count} из {len(results)}")
        print(f"📁 Результаты сохранены в: {OUTPUT_PATH}")
        print("="*50)
    except Exception as e:
        print(f"❌ Ошибка при сохранении файла: {e}")

if __name__ == "__main__":
    main()