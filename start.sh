#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/pip ]; then
    if ! python3 -m venv .venv; then
        echo "couldn't set up python, try: sudo apt install python3-venv"
        exit 1
    fi
fi
.venv/bin/pip install -q -r requirements.txt
exec .venv/bin/python start.py
