@echo off
cd /d "%~dp0"
start "API" cmd /k "python -m uvicorn api:api --limit-concurrency 10"
start "Bot" cmd /k "python vk_bot.py"
start "Site" cmd /k "python -m http.server 8081"