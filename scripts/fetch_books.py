"""Download the county budget documents into budget_books/ (skips ones present).

    .venv/bin/python scripts/fetch_books.py

Budget books (2021-2025), budget resolutions (years with no book yet) and
budget-hearing slides. When a new document is published, add its URL here
and to SOURCES in build_data.py. Links come from
https://www.kitsap.gov/das/Pages/bgt.aspx and, for resolutions not yet
posted there, the commissioners' agenda (https://agendasuite.org/iip/kitsap).
"""
import urllib.request

from booktext import ROOT

BOOKS = {
    2021: "https://www.kitsap.gov/das/Documents/Budget%20Book%202021.pdf",
    2022: "https://www.kitsap.gov/das/Documents/Budget%20Book%20Kitsap%20County%202022.pdf",
    2023: "https://www.kitsap.gov/das/Documents/Budget%20Book%20Kitsap%20County%202023.pdf",
    2024: "https://www.kitsap.gov/das/Documents/Budget%20Book%20Kitsap%20County%202024.pdf",
    2025: "https://www.kitsap.gov/das/Documents/Budget%20Book%202025.pdf",
}
RESOLUTIONS = {
    2026: "https://www.kitsap.gov/das/Documents/Resolution%20Adopting%20the%202026%20Budget.pdf",
    # Dec 7, 2026 agenda item "2027 Budget Adoption" (staff report + resolution)
    2027: "https://agendasuite.org/iip/kitsap/file/getfile/4401",
}
HEARINGS = {
    2027: "https://www.kitsap.gov/das/Documents/Intro%20Budget%20Hearings%202027.pdf",
}


def fetch(dest, url):
    if dest.exists():
        print(f"{dest.name}: have it")
        return
    print(f"{dest.name}: downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "openkitsap-budget-build"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        raise SystemExit(f"! {url} did not return a PDF")
    dest.write_bytes(data)


def main():
    out = ROOT / "budget_books"
    out.mkdir(exist_ok=True)
    for year, url in BOOKS.items():
        fetch(out / f"Budget Book {year}.pdf", url)
    for year, url in RESOLUTIONS.items():
        fetch(out / f"Budget Resolution {year}.pdf", url)
    for year, url in HEARINGS.items():
        fetch(out / f"Budget Hearing {year}.pdf", url)


if __name__ == "__main__":
    main()
