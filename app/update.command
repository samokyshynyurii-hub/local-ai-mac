#!/bin/zsh
# Оновлення Local AI (відкривається з меню програми). Показує, що можна оновити, і питає дозволу.
LAI="$HOME/Local AI"; cd "$LAI"
PY="$LAI/bin/python/cpython-3.11-macos-aarch64-none/bin/python3.11"
EN=0; [ "$(cat app/lang.txt 2>/dev/null)" = "en" ] && EN=1
clear
"$PY" -I app/update.py --check
echo
if [ $EN = 1 ]; then Q="Update now? Local AI will close; before updating a backup is made and everything is rolled back automatically if something breaks. (yes/no): "
else Q="Оновити зараз? Local AI закриється; перед оновленням буде резервна копія, а якщо щось зламається — усе автоматично повернеться як було. (так/ні): "; fi
read "ans?$Q"
[[ "$ans" == "так" || "$ans" == "yes" || "$ans" == "y" || "$ans" == "т" ]] || { echo "OK"; exit 0; }
if curl -s -m 2 localhost:8080/health >/dev/null; then
  osascript -e 'tell application "Local AI" to quit' >/dev/null 2>&1
  for i in {1..30}; do curl -s -m 1 localhost:8080/health >/dev/null || break; sleep 1; done
fi
"$PY" -I app/update.py
