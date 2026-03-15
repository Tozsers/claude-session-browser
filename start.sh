#!/bin/bash
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

if [ ! -d venv ]; then
    echo "Telepítés..."
    python3 -m venv venv
    venv/bin/pip install textual --quiet
fi

exec venv/bin/python browser.py
