#!/bin/sh
set -eu
APP_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$APP_DIR/../.." && pwd)
if [ "${1:-}" != "--legacy" ]; then
  exec sh "$APP_DIR/run-chat.sh" --port 8765 "$@"
fi
shift
PYTHON="$ROOT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  python3 -m venv "$ROOT_DIR/.venv"
fi
"$PYTHON" -m pip install -e "$ROOT_DIR" -e "$APP_DIR"
cd "$APP_DIR"
if [ ! -f models/demo/model.json ]; then
  echo 'Обучение демонстрационной модели на синтетике, не на пациентах.'
  "$PYTHON" -m kidney_app generate --output data/synthetic.csv
  "$PYTHON" -m kidney_app train --data data/synthetic.csv --output models/demo
fi
if ! curl --silent --fail --max-time 3 http://127.0.0.1:11434/api/tags >/dev/null; then
  echo 'Сначала запустите Ollama: ollama serve'
  echo 'Модель для оркестратора: ollama pull qwen3.5:4b'
  exit 1
fi
exec "$PYTHON" -m kidney_app serve --model models/demo --output runs --port 8765 "$@"
