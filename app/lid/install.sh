#!/bin/zsh
# Встановлення (потрібен пароль адміністратора). Копії — у системні теки, власник root: звичайні програми їх не змінять.
set -e
HERE="${0:A:h}"
D="/Library/Application Support/LocalAI"
mkdir -p "$D"
install -o root -g wheel -m 755 "$HERE/lid_power.sh" "$D/lid_power.sh"
install -o root -g wheel -m 644 "$HERE/com.localai.lidpower.plist" /Library/LaunchDaemons/com.localai.lidpower.plist
launchctl bootout system/com.localai.lidpower 2>/dev/null || true
launchctl bootstrap system /Library/LaunchDaemons/com.localai.lidpower.plist
