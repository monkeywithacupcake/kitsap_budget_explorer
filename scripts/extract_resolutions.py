"""Extract the years after the last budget book from the budget resolutions
and the budget-hearing slides.

The county stopped publishing full budget books after 2025, but each
December the commissioners adopt a resolution with the same county-wide
schedules: every fund's adopted budget, and General Fund revenue and
expenses by department (with the actual results from two years earlier).
The September budget-hearing slides carry a short General Fund forecast.

Reads build/text/resolution_<year>.txt and build/text/hearing_<year>.txt.
Writes to build/ (same columns as extract_tables.py, so build_data.py can
combine them):
  res_funds_raw.csv          adopted budget (expenses) for every fund
  res_gf_depts_raw.csv       General Fund revenue and expenses by department
  res_gf_revenue_raw.csv     General Fund revenue by source
  hearing_forecast_raw.csv   General Fund revenue, expense and reserves

Each table is checked against its own printed totals; a mismatch stops the
build, because the 2027 resolution's text comes out of the PDF with stray
spaces inside numbers ("1 40,804,593") that have to be rejoined.
"""
import re
import sys

from booktext import TEXT, number_tokens, squash, to_number
from extract_tables import write

_NUM = re.compile(r"\(?(?:0|[1-9]\d{0,2}(?:,\d{3})*)\)?")


def _pages(path):
    raw = path.read_text()
    out = {}
    for chunk in re.split(r"^=== p(?=\d+$)", raw, flags=re.M)[1:]:
        num, _, body = chunk.partition("\n")
        out[int(num)] = body
    return out


def split_values(line, n=None):
    """Split a table row into (label, [values]).

    The values are the run of number-like tokens at the end of the line
    ("-" means zero); the label is everything before them, so names with
    digits ("Enhanced 911 Excise Tax Fund") stay whole. A lone digit or "(" followed by more digits
    is a number the PDF broke apart, and is joined to what follows when the
    result is a properly comma-grouped number.
    """
    toks = line.split()
    i = len(toks)
    while i and re.fullmatch(r"[\d(),.\-]+", toks[i - 1]):
        i -= 1
    if n is not None:  # a label ending in a number ("Bond, 2021")
        while i < len(toks) and len(_join(toks[i:])) > n:
            i += 1
    return " ".join(toks[:i]), _join(toks[i:])


def _join(toks):
    vals = []
    k = 0
    while k < len(toks):
        t = toks[k]
        while (k + 1 < len(toks) and re.fullmatch(r"\(|\(?\d", t)
               and re.match(r"[\d,]", toks[k + 1])
               and _NUM.fullmatch(t + toks[k + 1])):
            t += toks[k + 1]
            k += 1
        vals.append(0.0 if t == "-" else to_number(t))
        k += 1
    return vals


def _check(what, parts, total):
    s = sum(parts)
    if abs(s - total) > 2:
        sys.exit(f"! {what}: rows sum to {s:,.0f} but the total line says {total:,.0f}")


# ------------------------------------------------------------------ funds
FUND_ROW = re.compile(r"^\s*(\d{5}) - (.+)$")
FUND_TOTAL = re.compile(r"^\s*Total (General Fund|Special Revenue Funds|Debt Service Funds|Capital Project Funds|Enterprise Funds|Internal Service Funds)\b")


def extract_funds(year, pages):
    """The "Fund / Budget <year-1> / Budget <year> / Variance" table."""
    rows, pending = [], []
    started = False
    for p in sorted(pages):
        for line in pages[p].splitlines():
            if re.search(rf"Fund\s+Budget {year - 1}\s+Budget {year}\s+Variance", line):
                started = True
                continue
            if not started or "$" in line:
                continue
            m = FUND_ROW.match(line)
            if m:
                name, vals = split_values(m.group(2), 3)
                if len(vals) != 3:
                    sys.exit(f"! resolution {year} p{p}: {len(vals)} values in fund row: {squash(line)}")
                pending.append((m.group(1), name, vals[1]))
                continue
            t = FUND_TOTAL.match(line)
            if t:
                _, vals = split_values(line[t.end():])
                _check(f"resolution {year} {t.group(1)}", [v for *_, v in pending], vals[1])
                rows += [{"book": year, "year": year, "status": "budget",
                          "fund_type": t.group(1), "fund_code": code,
                          "fund": name, "expense": v} for code, name, v in pending]
                pending = []
            elif re.match(r"^\s*Total Expenses\b", line):
                _, vals = split_values(line.replace("Total Expenses", ""))
                _check(f"resolution {year} all funds", [r["expense"] for r in rows], vals[1])
                return rows
    sys.exit(f"! resolution {year}: fund table not found or has no Total Expenses line")


# ----------------------------------------------------- GF by department
def extract_gf_depts(year, pages):
    """Revenue and Expenses by Department/Office.

    Columns: Actual <year-2>, Adopted Budget <year-1>, 6-Month Actual
    <year-1>, Budget <year>, and (2027 on) a Variance column.
    """
    cols = [(year - 2, "actual"), (year - 1, "budget"), (year - 1, "ytd"), (year, "budget")]
    rows = []
    for p in sorted(pages):
        lines = pages[p].splitlines()
        for i, line in enumerate(lines):
            m = re.search(r"^\s*(Revenue|Expenses)\s+by\s+Department/Office\s*$", line)
            if not m:
                continue
            measure = "revenue" if m.group(1) == "Revenue" else "expense"
            header = " ".join(lines[i + 1: i + 4])
            if f"Actual {year - 2}" not in header or f"Budget {year}" not in header:
                sys.exit(f"! resolution {year} p{p}: unexpected department table header")
            found = []
            for row in lines[i + 4:]:
                label, vals = split_values(row)
                if not label or not vals:
                    continue
                if len(vals) not in (4, 5):
                    sys.exit(f"! resolution {year} p{p}: {len(vals)} values for {label}")
                if label.startswith("Total General Fund"):
                    for k in (0, 1, 3):
                        _check(f"resolution {year} {measure} column {k + 1}",
                               [v[k] for _, v in found], vals[k])
                    found.append(("General Fund", vals))
                    break
                found.append((label, vals))
            for label, vals in found:
                for (y, kind), v in zip(cols, vals):
                    rows.append({"book": year, "page": p, "measure": measure,
                                 "department": label, "year": y, "status": kind, "value": v})
    if not rows:
        sys.exit(f"! resolution {year}: no department tables found")
    return rows


# ----------------------------------------------------- GF revenue sources
# The resolutions list General Fund revenue account by account, with a total
# per category. Grouped here to match the budget books' forecast lines:
# property tax is the 3110 accounts plus timber excise tax (paid in lieu of
# property tax), sales tax is the 3130 accounts, and "Misc/Other" is the
# books' Miscellaneous plus Other Sources.
REV_TOTALS = {
    "Total Taxes": "taxes",
    "Total Licenses and Permits": "Licenses & Permits",
    "Total Intergovernmental": "Intergovernmental",
    "Total Charges for Services": "Charges for Service",
    "Total Fines and Forfeits": "Fines & Forfeits",
    "Total Misc/Other": "Miscellaneous & Other Sources",
    "Total Revenues": "total",
}


def extract_gf_revenue(year, pages):
    cols = [(year - 2, "actual"), (year - 1, "budget"), (year - 1, "ytd"), (year, "budget")]
    found = {}
    prop = [0.0] * 4
    sales = [0.0] * 4
    on = False
    for p in sorted(pages):
        for line in pages[p].splitlines():
            if re.search(r"General Fund Revenues\s+by\s+Account", line):
                on = True
                continue
            if not on:
                continue
            label, vals = split_values(line)
            if label in REV_TOTALS and len(vals) == 4:
                found[REV_TOTALS[label]] = vals
                if label == "Total Revenues":
                    on = False
                continue
            m = re.match(r"(3110|3130|3170 Timber Excise Tax)\b", label)
            if m and len(vals) == 4:
                acc = prop if not label.startswith("3130") else sales
                for k in range(4):
                    acc[k] += vals[k]
        if found.get("total"):
            break
    if set(found) != set(REV_TOTALS.values()):
        sys.exit(f"! resolution {year}: revenue categories missing: {set(REV_TOTALS.values()) - set(found)}")
    sources = {
        "Property Tax": prop,
        "Sales Tax": sales,
        "Other Taxes": [t - a - b for t, a, b in zip(found["taxes"], prop, sales)],
        **{k: v for k, v in found.items() if k not in ("taxes", "total")},
    }
    for k in (0, 1, 3):
        _check(f"resolution {year} revenue sources column {k + 1}",
               [v[k] for v in sources.values()], found["total"][k])
    return [{"book": year, "year": y, "status": kind, "source": src, "value": v[i]}
            for src, v in sources.items() for i, (y, kind) in enumerate(cols)]


# ------------------------------------------------------------- hearing
HEARING_ROWS = {
    "Revenue": ("total", "Total revenues"),
    "Expense": ("total", "Total expenditures"),
    "Reserves": ("fund_balance", "Ending fund balance"),
}


def extract_hearing(year, pages):
    """The "General Fund - Status Quo Services" table in the hearing slides."""
    for p in sorted(pages):
        text = pages[p]
        if not re.search(r"Status\s*Quo\s*Services", text):
            continue
        lines = text.splitlines()
        h = next(i for i, l in enumerate(lines) if re.search(r"Status\s*Quo\s*Services", l))
        years = [int(y) for y in re.findall(r"20\d\d", lines[h + 1])]
        rows, seen = [], set()
        for line in lines[h + 2:]:
            label = squash(line).split(" ")[0]
            vals = [t[2] for t in number_tokens(line)]
            if label not in HEARING_ROWS or label in seen or not vals:
                continue
            seen.add(label)
            kind, name = HEARING_ROWS[label]
            if len(vals) != len(years):
                sys.exit(f"! hearing {year} p{p}: {len(vals)} values for {len(years)} years in {label}")
            for y, v in zip(years, vals):
                rows.append({"book": year, "page": p, "kind": kind, "line": name, "year": y, "value": v})
        if len(seen) != len(HEARING_ROWS):
            sys.exit(f"! hearing {year} p{p}: found only {sorted(seen)}")
        return rows
    sys.exit(f"! hearing {year}: forecast table not found")


def main():
    funds, depts, revenue, hearing = [], [], [], []
    for path in sorted(TEXT.glob("resolution_*.txt")):
        year = int(path.stem.split("_")[1])
        print(f"resolution {year}")
        pages = _pages(path)
        funds += extract_funds(year, pages)
        depts += extract_gf_depts(year, pages)
        revenue += extract_gf_revenue(year, pages)
    for path in sorted(TEXT.glob("hearing_*.txt")):
        year = int(path.stem.split("_")[1])
        print(f"hearing {year}")
        hearing += extract_hearing(year, _pages(path))
    write("res_funds_raw.csv", funds)
    write("res_gf_depts_raw.csv", depts)
    write("res_gf_revenue_raw.csv", revenue)
    write("hearing_forecast_raw.csv", hearing)


if __name__ == "__main__":
    main()
