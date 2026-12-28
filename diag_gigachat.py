import urllib3, uuid, requests
from pathlib import Path
urllib3.disable_warnings()

ENV = Path(r"C:/Users/Admin/Desktop/Документы/книги/Отдел продаж/.env")
env = {}
for line in ENV.read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, _, v = line.partition("="); env[k.strip()] = v.strip().strip('"').strip("'")

cred = env["GIGACHAT_CREDENTIALS"]; scope = env.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
h = {"Authorization": f"Basic {cred}", "Content-Type": "application/x-www-form-urlencoded",
     "Accept": "application/json", "RqUID": str(uuid.uuid4())}
r = requests.post("https://ngw.devices.sberbank.ru:9443/api/v2/oauth", headers=h, data={"scope": scope}, verify=False, timeout=30)
print("OAUTH status:", r.status_code)
if r.status_code != 200:
    print("OAUTH body:", r.text[:500]); raise SystemExit
token = r.json()["access_token"]; print("token ok")

for model in ["GigaChat", "GigaChat-Pro", "GigaChat-2-Max", "GigaChat-3-Pro"]:
    hh = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
          "Accept": "application/json", "X-Request-ID": str(uuid.uuid4())}
    body = {"model": model, "messages": [{"role": "user", "content": "Привет"}], "stream": False}
    rr = requests.post("https://ngw.devices.sberbank.ru:9443/api/v2/chat/completions", headers=hh, json=body, verify=False, timeout=60)
    print(f"MODEL={model} status={rr.status_code} body={rr.text[:300]}")
    if rr.status_code == 200:
        print(">>> РАБОЧАЯ МОДЕЛЬ:", model); break