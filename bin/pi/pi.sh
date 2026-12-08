#!/bin/zsh
# Pi (pi.dev) — агент-програміст на локальній моделі, у пісочниці macOS.
# Записувати файли може лише в «Local AI/File». Використання: pi.sh [аргументи pi]
LAI="${0:A:h:h:h}"
PI_DIR="$LAI/bin/pi"
export PATH="$PI_DIR/tools:$LAI/bin/node/bin:$PATH"
export PI_CODING_AGENT_DIR="$PI_DIR/agent"
export PI_OFFLINE=1 PI_SKIP_VERSION_CHECK=1
export NO_PROXY=localhost,127.0.0.1
export PYTHONPYCACHEPREFIX="$PI_DIR/cache/pycache"  # кеш Python теж усередині Local AI
cd "${PI_WORKDIR:-$LAI/File/Projects}" || exit 1
exec /usr/bin/sandbox-exec -f "$PI_DIR/sandbox.sb" -D WRITE_DIR="$LAI/File" -D PI_DIR="$PI_DIR" -D STATS_DB="$LAI/data/stats.db" \
  "$PI_DIR/node_modules/.bin/pi" "$@"
