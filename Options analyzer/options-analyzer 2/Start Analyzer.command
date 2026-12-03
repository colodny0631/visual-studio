#!/bin/bash
# Mac (and Linux): double-click in Finder, or run ./"Start Analyzer.command" in a terminal.
# First time on a Mac you may need: right-click > Open, or run  chmod +x "Start Analyzer.command"
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "First-time setup: creating .venv and installing packages..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
.venv/bin/python run.py "$@"
