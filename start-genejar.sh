#!/bin/bash
# GeneJar launcher for macOS and Linux: double-click (macOS) or run ./start-genejar.sh (Linux).
# First run sets everything up (a few minutes); after that it starts in seconds and opens your browser.
cd "$(dirname "$0")" || exit 1
VENV="$HOME/.genejar/venv"
PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "GeneJar needs Python 3.11 or newer. Install it from https://www.python.org/downloads/ and double-click this file again."
  open "https://www.python.org/downloads/" 2>/dev/null || xdg-open "https://www.python.org/downloads/" 2>/dev/null
  read -r -p "Press Enter to close." _; exit 1
fi
STAMP="$(cat backend/pyproject.toml | shasum 2>/dev/null || cat backend/pyproject.toml | sha1sum)"
if [ ! -x "$VENV/bin/python" ] || [ "$(cat "$VENV/.genejar-stamp" 2>/dev/null)" != "$STAMP" ] || [ "$(cat "$VENV/.genejar-src" 2>/dev/null)" != "$PWD" ]; then
  echo "Setting up GeneJar (first time only, takes a few minutes)..."
  "$PY" -m venv "$VENV" && "$VENV/bin/python" -m pip install --upgrade pip -q && \
  "$VENV/bin/python" -m pip install -q -e ./backend || { echo "Setup failed. See the messages above."; read -r -p "Press Enter to close." _; exit 1; }
  echo "$STAMP" > "$VENV/.genejar-stamp"; echo "$PWD" > "$VENV/.genejar-src"
fi
exec "$VENV/bin/python" -m genejar.launcher "$@"
