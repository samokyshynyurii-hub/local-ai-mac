#!/bin/zsh
# Вивантажує моделі та зупиняє всі сервіси Local AI
for m in $(curl -s -m 2 localhost:11434/api/ps | /usr/bin/python3 -c 'import sys,json;[print(m["name"]) for m in json.load(sys.stdin).get("models",[])]' 2>/dev/null); do
  curl -s -m 5 localhost:11434/api/generate -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null
done
curl -s -m 3 -X POST localhost:8188/free -H 'Content-Type: application/json' -d '{"unload_models":true,"free_memory":true}' >/dev/null
pkill -f "app/telegram_bot.py"
pkill -f "app/telegram_panel.py"
pkill -f "app/control_server.py"
pkill -f "app/link_gateway.py"
[ -n "$(lsof -ti tcp:11437 -sTCP:LISTEN)" ] && kill $(lsof -ti tcp:11437 -sTCP:LISTEN)
pkill -f "open-webui serve"
pkill -f "comfyui/main.py"
pkill -f "main.py --listen 127.0.0.1 --port 8188"
pkill -f "bin/ollama/llama-server"
pkill -f "bin/ollama/ollama serve"
sleep 1
pkill -9 -f "bin/ollama/llama-server" 2>/dev/null
exit 0
