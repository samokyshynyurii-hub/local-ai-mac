#!/bin/zsh
# Local AI: робота із закритою кришкою ЛИШЕ на зарядці.
# Запускається системою (launchd) кожні 15 с від root із /Library/Application Support/LocalAI.
#  • живлення від мережі → сон вимкнено (pmset disablesleep 1): кришку можна закрити, Mac працює
#  • від батареї → сон як звичайно; якщо кришка вже закрита — присипляємо (не грітися в рюкзаку)
ac=$(pmset -g ps | head -1 | grep -c "AC Power")
cur=$(pmset -g | awk '/SleepDisabled/{print $2}'); cur=${cur:-0}
if [ "$ac" = 1 ]; then
  if [ "$cur" != 1 ]; then pmset -a disablesleep 1; logger "LocalAI lid: on AC -> sleep disabled"; fi
else
  if [ "$cur" != 0 ]; then pmset -a disablesleep 0; logger "LocalAI lid: on battery -> sleep enabled"; fi
  if ioreg -r -k AppleClamshellState -d 4 | grep -q '"AppleClamshellState" = Yes'; then
    logger "LocalAI lid: on battery with lid closed -> sleep now"; pmset sleepnow
  fi
fi
