#!/bin/zsh
# Restores normal sleep when the lid is closed. Asks for the administrator password.
osascript -e 'do shell script "/bin/zsh \"'"$HOME"'/Local AI/app/lid/uninstall.sh\"" with prompt "Local AI: restore normal sleep with the lid closed" with administrator privileges' \
  && echo "✅ Done: the Mac sleeps again when the lid is closed." || echo "Cancelled."
