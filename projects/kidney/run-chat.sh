#!/bin/sh
set -eu
APP_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$APP_DIR/../.." && pwd)
PYTHON="$ROOT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  python3 -m venv "$ROOT_DIR/.venv"
fi
"$PYTHON" -m pip install -e "$ROOT_DIR" -e "$APP_DIR[ui]"
exec "$PYTHON" -m kidney_app.chat_ui "$@"
