#!/bin/sh
# Mac and Linux: double-click, or run ./start.command
cd "$(dirname "$0")" || exit 1
PY=$(command -v python3) || { echo "ثبّت Python من https://www.python.org/downloads/ وافتح الملف تاني"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv || exit 1
.venv/bin/python -m pip install -q -r requirements.txt && .venv/bin/python -m playwright install chromium || exit 1
exec .venv/bin/python -m adintel serve --open
