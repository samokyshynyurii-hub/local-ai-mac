#!/bin/zsh
# Deletes personal data from THIS copy of Local AI: chats, memories, files, knowledge bases, statistics,
# Telegram history and connection keys. Models, settings and features stay. Use it before giving a copy to someone.
LAI="$HOME/Local AI"
clear
echo "⚠️  This will PERMANENTLY delete: all chats, memories, uploaded/created files (Local AI/File), knowledge bases,"
echo "    statistics, Telegram bot history and tokens, connection keys."
echo
if curl -s -m 2 localhost:8080/health >/dev/null; then
  echo "Quit Local AI first."; exit 1
fi
read "ans?Type YES to continue: "
[[ "$ans" == "YES" ]] || { echo "Cancelled"; exit 0; }
DB="$LAI/data/webui/webui.db"
for t in chat_message chat chatidtag memory file knowledge_file knowledge feedback tag message message_reaction note shared_chat folder chat_file; do
  sqlite3 "$DB" "DELETE FROM $t;" 2>/dev/null
done
sqlite3 "$DB" "VACUUM;"
rm -rf "$LAI/data/webui/uploads/"* "$LAI/data/webui/vector_db/"* "$LAI/File/"* "$LAI/data/stats.db" "$LAI/cache/comfy_output/"* \
       "$LAI/comfyui/input/"* "$LAI/data/telegram" "$LAI/data/link.json" "$LAI/data/backups" "$LAI/bin/pi/agent/sessions/"*
rm -f "$LAI/data/"*.log "$LAI/app/stats.html"
echo; echo "✅ Done. Personal data removed."
