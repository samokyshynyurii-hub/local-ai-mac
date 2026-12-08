#!/bin/zsh
# Вимкнути роботу із закритою кришкою й повернути звичайний сон.
launchctl bootout system/com.localai.lidpower 2>/dev/null
rm -f /Library/LaunchDaemons/com.localai.lidpower.plist
rm -rf "/Library/Application Support/LocalAI"
pmset -a disablesleep 0
