#!/bin/zsh
# Keeps Local AI running with the lid closed while the Mac is on the charger. Asks for the administrator password.
osascript -e 'do shell script "/bin/zsh \"'"$HOME"'/Local AI/app/lid/install.sh\"" with prompt "Local AI: keep working with the lid closed on the charger" with administrator privileges' \
  && echo "✅ Done: on the charger you can close the lid — Local AI keeps running." || echo "Cancelled."
