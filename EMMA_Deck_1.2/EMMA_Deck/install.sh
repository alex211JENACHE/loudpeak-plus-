#!/bin/sh
cd "$(dirname "$0")"
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "Gata. Urmatorul pas: ./invata.sh"
