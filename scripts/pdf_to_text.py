"""Convert each budget book PDF into page-by-page layout text.

Output: build/text/<year>.txt for budget books, resolution_<year>.txt and
hearing_<year>.txt for the other documents, with "=== p<N>" before each page.
Layout mode keeps table columns lined up, which the parsers rely on.

    .venv/bin/python scripts/pdf_to_text.py          # only books not yet converted
    .venv/bin/python scripts/pdf_to_text.py --force  # redo all
"""
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
BOOKS = ROOT / "budget_books"
OUT = ROOT / "build" / "text"


def out_name(pdf_path: Path):
    m = re.search(r"(20\d\d)", pdf_path.name)
    if not m:
        return None
    for word, prefix in (("Resolution", "resolution_"), ("Hearing", "hearing_")):
        if word in pdf_path.name:
            return f"{prefix}{m.group(1)}.txt"
    return f"{m.group(1)}.txt"


def convert(pdf_path: Path) -> str:
    name = out_name(pdf_path)
    year = int(re.search(r"(20\d\d)", name).group(1))
    dest = OUT / name
    # The 2021-2023 books set text tightly: the default tolerance drops the
    # spaces between words. The 2024+ books are the opposite: a tight
    # tolerance splits numbers ("$ 9 ,677"). Resolutions sit in between.
    if name[0].isdigit():
        x_tol = 1.5 if year <= 2023 else 3
    else:
        x_tol = 2
    parts = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            try:
                text = page.extract_text(layout=True, x_tolerance=x_tol) or ""
                text = text.replace("\x00", "")
            except Exception as e:  # keep going; note the failure in the text
                text = f"[extract error: {e}]"
            parts.append(f"=== p{i}\n{text}\n")
    dest.write_text("".join(parts))
    return f"{pdf_path.name}: {len(parts)} pages -> {dest.relative_to(ROOT)}"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    force = "--force" in sys.argv
    todo = []
    for pdf in sorted(BOOKS.glob("*.pdf")):
        name = out_name(pdf)
        if not name:
            continue
        if force or not (OUT / name).exists():
            todo.append(pdf)
    with ProcessPoolExecutor() as ex:
        for msg in ex.map(convert, todo):
            print(msg)


if __name__ == "__main__":
    main()
