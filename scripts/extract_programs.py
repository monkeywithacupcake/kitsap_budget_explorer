"""Extract every program's budget table (and performance indicators) from the
budget books.

Each program page reports revenue, expense and staffing (FTEs) for several
years:
  2021-2023 books: "Budget Totals" table, 2 budget years + 4 years of actuals,
                   plus "Quality Indicators" and "Workload Indicators".
  2024+ books:     table with 3 years of actuals, a year-to-date column, and
                   2 budget years.

Writes:
  build/programs_raw.csv    one row per book x program x year x measure
  build/indicators_raw.csv  one row per book x program x indicator x year
"""
import csv
import re

from booktext import (
    ROOT, align, book_years, header_columns, load_pages, number_tokens,
    page_context, parse_toc, squash,
)

OUT = ROOT / "build"

YEAR_HEADER = re.compile(r"^\s*(?:[A-Za-z ]+:)?\s*(20\d\d)(?:\s+\S+)*?\s+(20\d\d)")
ROW_LABELS = {
    "revenues": "revenue", "revenue": "revenue",
    "expenditures": "expense", "expense": "expense",
    "# of ftes": "fte", "total fte": "fte",
}


def left_edge(cols):
    """x position where the first number column begins."""
    if len(cols) > 1:
        return cols[0][0] - (cols[1][0] - cols[0][0]) / 2
    return cols[0][0] - 6


def split_row(line, cols):
    """(label, {col_index: value}) for one table row."""
    edge = left_edge(cols)
    toks = [t for t in number_tokens(line) if (t[0] + t[1]) / 2 >= edge]
    cut = min([t[0] for t in toks] + [len(line)])
    label = squash(line[:cut])
    return label, align(cols, toks)


def parse_table(lines, i, cols):
    """Read Revenue/Expense/FTE rows that follow a header at index i."""
    rows = {}
    for line in [l for l in lines[i + 1 : i + 16] if l.strip()][:6]:
        lab, vals = split_row(line, cols)
        key = ROW_LABELS.get(lab.lower())
        if key and key not in rows:
            rows[key] = vals
    return rows


def parse_indicators(lines, start, cols, kind):
    """Indicator rows after a 'Quality/Workload Indicators:' header.

    A row starts with "1.", "2." etc. Its numbers are on the same line or the
    next one, and long labels wrap onto a following text-only line.
    """
    items = []
    cur = None
    for line in lines[start + 1 :]:
        s = line.strip()
        if not s:
            continue
        if re.match(r"(Quality|Workload) Indicators:|Budget Totals", s):
            break
        lab, vals = split_row(line, cols)
        m = re.match(r"(\d+)\.\s*(.*)", lab)
        if m:
            cur = {"kind": kind, "label": m.group(2), "values": {}}
            items.append(cur)
        elif cur is None:
            continue
        elif lab:
            cur["label"] = squash(cur["label"] + " " + lab)
        if vals and not cur["values"]:
            cur["values"] = vals
    return [it for it in items if it["label"]]


def program_name_old(text):
    m = re.search(r"Program Title:\s*(.+)", text)
    return squash(m.group(1)) if m else None


def program_name_new(lines):
    for i, line in enumerate(lines):
        if "Fund Type:" in line:
            fund_type = squash(line.split("Fund Type:")[1])
            fund_type = re.sub(r"\s*-?\$[\d.,]+\s*[MK]?$", "", fund_type)
            for nxt in lines[i + 1 : i + 4]:
                name = nxt.split("Budget Change:")[0]
                name = squash(name)
                if name:
                    return name, fund_type
    return None, None


def extract_book(year):
    pages = load_pages(year)
    toc = parse_toc(pages)
    first, last = toc[0][0], toc[-1][0]
    programs, indicators = [], []
    for p in range(first, last):
        text = pages.get(p, "")
        section, dept = page_context(toc, p)
        if not dept:
            continue
        lines = text.splitlines()
        if year <= 2023:
            name = program_name_old(text)
            fund_type = section
            if not name:
                continue
            for i, line in enumerate(lines):
                if "Budget Totals" in line:
                    hdr = next((j for j in range(i + 1, i + 4) if YEAR_HEADER.match(lines[j])), None)
                    if hdr is None:
                        continue
                    cols = header_columns(lines[hdr])
                    rows = parse_table(lines, hdr, cols)
                    emit(programs, year, p, section, dept, name, fund_type, cols, rows)
                m = re.match(r"\s*(Quality|Workload) Indicators:", line)
                if m:
                    cols = header_columns(line)
                    for it in parse_indicators(lines, i, cols, m.group(1).lower()):
                        for k, v in it["values"].items():
                            indicators.append({
                                "book": year, "page": p, "section": section,
                                "department": dept, "program": name,
                                "kind": it["kind"], "indicator": it["label"],
                                "year": cols[k][1], "status": cols[k][2], "value": v,
                            })
        else:
            if "Fund Type:" not in text:
                continue
            name, fund_type = program_name_new(lines)
            for i, line in enumerate(lines):
                if re.search(r"20\d\d\s+YTD", line) and YEAR_HEADER.match(line):
                    cols = header_columns(line)
                    rows = parse_table(lines, i, cols)
                    if rows:
                        emit(programs, year, p, section, dept, name, fund_type, cols, rows)
                        break
    return programs, indicators


def emit(out, book, page, section, dept, name, fund_type, cols, rows):
    for measure, vals in rows.items():
        for k, v in vals.items():
            year, status = cols[k][1], cols[k][2]
            out.append({
                "book": book, "page": page, "section": section,
                "department": dept, "program": name, "fund_type": fund_type,
                "year": year, "status": status, "measure": measure, "value": v,
            })


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    OUT.mkdir(exist_ok=True)
    all_p, all_i = [], []
    for year in book_years():
        progs, inds = extract_book(year)
        n = len({(r["page"], r["program"]) for r in progs})
        print(f"{year}: {n} program tables, {len(progs)} values, {len(inds)} indicator values")
        all_p += progs
        all_i += inds
    write(OUT / "programs_raw.csv", all_p)
    write(OUT / "indicators_raw.csv", all_i)


if __name__ == "__main__":
    main()
