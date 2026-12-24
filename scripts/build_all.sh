#!/bin/sh
# Rebuild everything in data/ from the budget book PDFs.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
$PY scripts/fetch_books.py
$PY scripts/pdf_to_text.py        # cached; add --force to redo
$PY scripts/extract_programs.py
$PY scripts/extract_tables.py
$PY scripts/extract_resolutions.py
$PY scripts/build_data.py
