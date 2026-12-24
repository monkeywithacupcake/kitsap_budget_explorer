"""Shared helpers for reading the page text made by pdf_to_text.py."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = ROOT / "build" / "text"

SECTIONS = [
    "General Fund",
    "Special Revenue Funds",
    "Enterprise Funds",
    "Internal Service Funds",
    "Capital Project Funds",
    "Debt Service Funds",
]


def book_years():
    return sorted(int(p.stem) for p in TEXT.glob("20*.txt"))


def load_pages(year):
    """Return {page_number: text} for one book."""
    raw = (TEXT / f"{year}.txt").read_text()
    pages = {}
    for chunk in re.split(r"^=== p(?=\d+$)", raw, flags=re.M)[1:]:
        num, _, body = chunk.partition("\n")
        pages[int(num)] = body
    return pages


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- numbers
_FRAG = re.compile(r"\$\s*-(?![\d])|\(?-?(?:\$\s*)?\(?-?\d[\d,]*(?:\.\d+)?\)?%?|,\d[\d,]*(?:\.\d+)?\)?|N/A")
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?")


def _digits(tok):
    return re.sub(r"[^\d.,]", "", tok)


def number_tokens(s):
    """Find numbers in a table row. Returns [(start, end, value)].

    Handles "$1,234", "($1,234)", "-$5,668", "$ -" (zero), "8.00", "12%", and
    numbers the PDF split apart with stray spaces ("$ 9 ,677", "$ 3 88,391,353"):
    fragments inside one $ cell are joined when the result is a properly
    comma-grouped number.
    """
    frags = [[m.start(), m.end(), m.group()] for m in _FRAG.finditer(s)]
    merged = []
    for f in frags:
        if merged:
            prev = merged[-1]
            gap = s[prev[1]:f[0]]
            joined = _digits(prev[2]) + _digits(f[2])
            if (
                gap.strip() == ""
                and len(gap) <= 2
                and "$" not in f[2]
                and not f[2].startswith("(")
                and not prev[2].rstrip().endswith((")", "%"))
                and "." not in _digits(prev[2])
                and _GROUPED.fullmatch(joined)
                and "," in joined
            ):
                prev[1] = f[1]
                prev[2] = prev[2] + f[2]
                continue
        merged.append(f)
    out = []
    for start, end, tok in merged:
        out.append((start, end, to_number(tok)))
    return out


def to_number(tok):
    t = tok.strip()
    if t == "N/A":
        return None
    if re.fullmatch(r"\$\s*-", t):
        return 0.0
    neg = "(" in t or t.lstrip("$ ").startswith("-") or t.startswith("-")
    d = re.sub(r"[^\d.]", "", t)
    if not d or d == ".":
        return None
    v = float(d)
    return -v if neg else v


# ---------------------------------------------------------- table of contents
_TOC_PAGE = re.compile(r"(\d{1,3})\s*$")


def parse_toc(pages):
    """Return a list of (start_page, section, department) for program pages.

    The contents (pages 4-7) list each fund-type section followed by the
    departments in it, with the page each starts on. Book page numbers match
    PDF page numbers in every book so far; check_page_numbers() verifies it.
    """
    entries = []
    for p in range(3, 9):
        for line in pages.get(p, "").splitlines():
            m = _TOC_PAGE.search(line)
            if not m:
                continue
            # Strip dot leaders without a regex (they backtrack badly).
            name = line[: m.start()].replace("…", " ").replace(".", " ")
            name = squash(name)
            if not name or not name[0].isalpha():
                continue
            entries.append((name, int(m.group(1))))
    # Keep the run of entries from the first "General Fund" section to the
    # first appendix ("Budget", "Investment" policies).
    out = []
    section = None
    started = False
    for name, page in entries:
        if name in SECTIONS:
            section = name
            started = True
            out.append((page, section, None))
            continue
        if not started:
            continue
        if name == "Budget" or re.match(r"[A-G] [A-Z]", name):
            out.append((page, None, None))
            break
        out.append((page, section, name))
    out.sort(key=lambda t: t[0])
    return out


def page_context(toc, page):
    """(section, department) for a page, from the table of contents."""
    ctx = (None, None)
    for start, section, dept in toc:
        if start <= page:
            ctx = (section, dept)
        else:
            break
    return ctx


def check_page_numbers(pages, sample=range(20, 300, 7)):
    """Count pages whose printed footer number differs from the PDF page."""
    bad = 0
    for p in sample:
        body = pages.get(p, "")
        nums = re.findall(r"^\s+(\d{1,3})\s*$", body, flags=re.M)
        if nums and int(nums[-1]) != p:
            bad += 1
    return bad


# ------------------------------------------------------------ column headers
_COL = re.compile(
    r"(20\d\d)(?:\s(Budget|Actual|Adopted|YTD June|Six[- ]Month|Forecast))?"
)


def header_columns(line):
    """Columns of a year-header row: [(center_x, year, kind)].

    kind is 'actual', 'budget' or 'ytd'. A bare year (2024+ books) is an
    actual.
    """
    cols = []
    for m in _COL.finditer(line):
        word = (m.group(2) or "").lower()
        if word in ("budget", "adopted", "forecast"):
            kind = "budget"
        elif word.startswith(("ytd", "six")):
            kind = "ytd"
        else:
            kind = "actual"
        cols.append(((m.start() + m.end()) / 2, int(m.group(1)), kind))
    return cols


def align(cols, tokens):
    """Assign numbers in a row to header columns: {col_index: value}.

    One number per column: in order. Fewer (blank cells): the order-keeping
    assignment with the smallest total distance between each number's center
    and its column's center. Rows are often spaced a bit tighter than their
    headers, so plain nearest-column matching drifts.
    """
    n, m = len(tokens), len(cols)
    if n == 0 or m == 0:
        return {}
    if n == m:
        return {i: t[2] for i, t in enumerate(tokens)}
    if n > m:
        tokens = tokens[-m:]
        return {i: t[2] for i, t in enumerate(tokens)}
    centers = [(a + b) / 2 for a, b, _ in tokens]
    INF = float("inf")
    # best[i][j]: cost of placing first i tokens within first j columns
    best = [[INF] * (m + 1) for _ in range(n + 1)]
    take = [[False] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        best[0][j] = 0.0
    for i in range(1, n + 1):
        for j in range(i, m + 1):
            skip = best[i][j - 1]
            use = best[i - 1][j - 1] + abs(centers[i - 1] - cols[j - 1][0])
            if use <= skip:
                best[i][j], take[i][j] = use, True
            else:
                best[i][j] = skip
    out, i, j = {}, n, m
    while i > 0:
        if take[i][j]:
            out[j - 1] = tokens[i - 1][2]
            i -= 1
        j -= 1
    return out
