#!/bin/zsh
# Запускає всі сервіси Local AI у фоні (викликається з програми Local AI.app)
source "$HOME/Local AI/env.sh"
cd "$LAI"
webui/venv/bin/python app/patch_webui.py >/dev/null 2>&1 || true
# якщо папку перенесли на інший Mac — переписати шляхи
bin/python/cpython-3.11-macos-aarch64-none/bin/python3.11 -I app/relocate.py >> data/relocate.log 2>&1
# щоденна резервна копія чатів і пам'яті (останні 7)
mkdir -p data/backups
if [ -f data/webui/webui.db ] && [ -z "$(find data/backups -name 'webui-*.db' -mtime -1 2>/dev/null)" ]; then
  sqlite3 data/webui/webui.db ".backup 'data/backups/webui-$(date +%Y-%m-%d).db'" 2>/dev/null
  ls -1t data/backups/webui-*.db 2>/dev/null | tail -n +8 | while read f; do rm -f "$f"; done
fi
if ! curl -s -m 2 localhost:11434/api/version >/dev/null; then
  # «замок»: Ollama не може вийти в інтернет (локальні запити працюють) — нічого не відправляє на ollama.com
  HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 NO_PROXY=127.0.0.1,localhost \
    nohup bin/ollama/ollama serve >> data/ollama.log 2>&1 &!
fi
if ! curl -s -m 2 localhost:8188/system_stats >/dev/null; then
  nohup comfyui/venv/bin/python comfyui/main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --fp16-text-enc --disable-smart-memory --reserve-vram 5 \
    --output-directory "$LAI/cache/comfy_output" > data/comfyui.log 2>&1 &!
fi
if ! curl -s -m 2 localhost:8080/health >/dev/null; then
  nohup webui/venv/bin/open-webui serve --host 127.0.0.1 --port 8080 > data/webui.log 2>&1 &!
fi
# Попередньо завантажити основну модель, щоб перша відповідь була швидкою
( until curl -s -m 2 localhost:11434/api/version >/dev/null; do sleep 1; done
  curl -s localhost:11434/api/generate -d '{"model":"gemma4:12b-mlx","keep_alive":"10m"}' >/dev/null ) &!
mkdir -p data/telegram
# Вікно «Моделі» (127.0.0.1:8098): що в пам'яті, пошук і завантаження моделей, сервер для інших програм
if ! pgrep -f "app/control_server.py" >/dev/null; then
  nohup webui/venv/bin/python -I app/control_server.py >> data/control.log 2>&1 &!
fi
# Панель Telegram (127.0.0.1:8099): працює завжди — показує розмови й дає підключити бота прямо в програмі
if ! pgrep -f "app/telegram_panel.py" >/dev/null; then
  nohup webui/venv/bin/python -I app/telegram_panel.py >> data/telegram/panel.log 2>&1 &!
fi
# Telegram-бот (якщо є токен): друзі з ваших груп пишуть боту, відповідає Gemma. caffeinate — Mac не засинає, поки бот працює
if [ -f data/telegram/token ] && ! ps -axo command= | grep -q 'app/telegram_bot[.]py$'; then
  nohup caffeinate -i webui/venv/bin/python -I app/telegram_bot.py >> data/telegram/bot.log 2>&1 &!
fi
# Додаткові боти (added in the app: Telegram → Bots): кожен — окремий процес зі своєю папкою
for d in data/telegram/bots/*(N/); do
  if [ -f "$d/token" ] && ! pgrep -f "TG_BOT=${d:t} " >/dev/null; then
    TG_DIR="$PWD/$d" nohup caffeinate -i webui/venv/bin/python -I app/telegram_bot.py "TG_BOT=${d:t} " >> "$d/bot.log" 2>&1 &!
  fi
done
