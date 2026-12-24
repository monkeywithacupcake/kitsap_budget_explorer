"""Extract the county-wide tables from each budget book.

Writes to build/:
  forecast_raw.csv      General Fund six-year forecast (each book's version)
  funds_raw.csv         adopted budget (expenses) for every fund
  gf_depts_raw.csv      General Fund revenue and expenses by department
  staffing_raw.csv      authorized FTEs: unit totals and county totals
"""
import csv
import re

from booktext import ROOT, _COL, book_years, load_pages, number_tokens, squash

OUT = ROOT / "build"


def write(name, rows):
    if not rows:
        print(f"  (no rows for {name})")
        return
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"  {name}: {len(rows)} rows")


def label_and_values(line):
    toks = number_tokens(line)
    if not toks:
        return squash(line), []
    return squash(line[: toks[0][0]]), [t[2] for t in toks]


# --------------------------------------------------------------- forecast
FORECAST_ROWS = {
    "estimated beginning fund balance": ("fund_balance", "Beginning fund balance"),
    "estimated ending fund balance:": ("fund_balance", "Ending fund balance"),
    "estimated ending fund balance": ("fund_balance", "Ending fund balance"),
    "total revenues": ("total", "Total revenues"),
    "total expenditures": ("total", "Total expenditures"),
    "revenues vs. expenditures": ("total", "Revenues minus expenditures"),
    "2 months of revenue": ("reference", "Two months of revenue"),
}
REVENUE = ["Property Tax", "Sales Tax", "Other Taxes", "Licenses & Permits",
           "Intergovernmental", "Charges for Service", "Fines & Forfeits",
           "Miscellaneous", "Other Sources"]
EXPENSE = ["Salaries", "Benefits", "Supplies", "Services", "Intergovernmental",
           "Interfund Payments", "Capital & Debt", "Other Uses"]


def _nospace(s):
    return re.sub(r"[\s:*]", "", s).lower()


_FC_ROWS = {_nospace(k): v for k, v in FORECAST_ROWS.items()}
_REV = {_nospace(k): k for k in REVENUE}
_EXP = {_nospace(k): k for k in EXPENSE}


def forecast_status(year, book):
    if year < book - 1:
        return "actual"
    if year == book - 1:
        return "estimate"
    if year == book:
        return "budget"
    return "forecast"


def extract_forecast(book, pages):
    rows = []
    for p in range(10, 16):
        text = pages.get(p, "")
        if not re.search(r"General\s+Fund\s+6\s+Year\s+Forecast", text):
            continue
        section = None
        years = None
        for line in text.splitlines():
            s = squash(line)
            if re.match(r"(Revenue ?Source|Expenditures)\s+20\d\d", s):
                section = "revenue" if s.startswith("Revenue") else "expense"
                years = [int(y) for y in re.findall(r"20\d\d", s)]
                continue
            if years is None:
                # beginning balance sits above the first header: use the
                # header that follows, so collect it after the loop
                pass
            m2 = re.search(r"2\s*Months\s*of\s*Revenue", line)
            if m2:  # label starts with a digit
                label = "2 Months of Revenue"
                vals = [t[2] for t in number_tokens(line[m2.end():])]
            else:
                label, vals = label_and_values(line)
            # some pages drop the spaces between words ("PropertyTax")
            low = _nospace(label)
            if low in _FC_ROWS:
                kind, name = _FC_ROWS[low]
            elif section == "revenue" and low in _REV:
                kind, name = "revenue", _REV[low]
            elif section == "expense" and low in _EXP:
                kind, name = "expense", _EXP[low]
            else:
                continue
            rows.append({"book": book, "page": p, "kind": kind, "line": name,
                         "_vals": vals, "_years": years})
        break
    # assign years: full rows map in order; fund balance rows start at the
    # first year column; the surplus/deficit row is right-aligned
    header = next((r["_years"] for r in rows if r["_years"]), None)
    out = []
    for r in rows:
        yrs = r["_years"] or header
        vals = r.pop("_vals")
        r.pop("_years")
        if not yrs:
            continue
        if len(vals) > len(yrs):
            vals = vals[-len(yrs):]
        if r["kind"] in ("fund_balance", "reference"):
            pairs = zip(yrs, vals)
        else:
            pairs = zip(yrs[len(yrs) - len(vals):], vals)
        for y, v in pairs:
            out.append({**r, "year": y, "status": forecast_status(y, book), "value": v})
    return out


# ------------------------------------------------------------------ funds
FUND_LINE = re.compile(r"^\s*(?:FD)?(\d{5})\s*-?\s+(.+?)\s{2,}(\$.*)$")
FUND_TOTAL = re.compile(r"^\s*Total (General Fund|Special Revenue Funds|Debt Service Funds|Capital Project Funds|Enterprise Funds|Internal Service Funds)\b")


def extract_funds(book, pages):
    rows, pending = [], []
    started = False
    for p in range(40, 80):
        text = pages.get(p, "")
        if "Kitsap County Budget - All Funds" in text:
            started = True
        if not started:
            continue
        for line in text.splitlines():
            m = FUND_LINE.match(line)
            if m:
                vals = [t[2] for t in number_tokens(m.group(3))]
                if vals:
                    pending.append((m.group(1), squash(m.group(2)), vals[-1]))
                continue
            t = FUND_TOTAL.match(line)
            if t:
                ftype = t.group(1)
                for code, name, v in pending:
                    rows.append({"book": book, "year": book, "status": "budget",
                                 "fund_type": ftype, "fund_code": code,
                                 "fund": name, "expense": v})
                pending = []
            if re.match(r"^\s*Total Expenses\b", line):
                return rows
    return rows


# ----------------------------------------------------- GF by department
def header_years(lines):
    cols = []
    for line in lines:
        for m in _COL.finditer(line):
            word = (m.group(2) or "").lower()
            if word.startswith("six") or "Six" in line[m.end(): m.end() + 5]:
                kind = "ytd"
            elif word in ("budget", "adopted"):
                kind = "budget"
            else:
                kind = "actual"
            cols.append((m.start(), int(m.group(1)), kind))
    cols.sort()
    return [(y, k) for _, y, k in cols]


def extract_gf_depts(book, pages):
    rows = []
    for p in range(40, 80):
        text = pages.get(p, "")
        m = re.search(r"(Revenue|Expenses) by Department/Office", text)
        if not m:
            continue
        measure = "revenue" if m.group(1) == "Revenue" else "expense"
        lines = text.splitlines()
        start = next(i for i, l in enumerate(lines) if "by Department/Office" in l)
        first_data = next(
            (i for i in range(start + 1, len(lines)) if "$" in lines[i]), None)
        if first_data is None:
            continue
        cols = header_years(lines[start + 1: first_data])
        for line in lines[first_data:]:
            line = re.sub(r"^(\s*)\d\d\s*-\s*", r"\1", line)
            label, vals = label_and_values(line)
            if not label or not vals:
                continue
            if len(vals) != len(cols):
                print(f"  ! {book} p{p} {label}: {len(vals)} values for {len(cols)} columns")
                continue
            for (y, k), v in zip(cols, vals):
                rows.append({"book": book, "page": p, "measure": measure,
                             "department": label, "year": y, "status": k, "value": v})
            if label == "General Fund":
                break
    return rows


# --------------------------------------------------------------- staffing
_SCRAMBLED_TOTALS = {  # 2021 appendix text comes out with letters shuffled
    "total-generalfund": "Total-General Fund",
}


def extract_staffing(book, pages):
    rows = []
    for p in sorted(pages):
        text = pages[p]
        if "STAFF" not in text.upper().replace(" ", "") or "Full Time Equivalents" not in text.replace("FuTlmli eEquvaielnst", "Full Time Equivalents"):
            continue
        lines = text.splitlines()
        hdr = next((l for l in lines if re.search(r"2\s?0\s?\d\s?\d\s+2\s?0\s?\d\s?\d\s+2\s?0", l)), None)
        if not hdr:
            continue
        years = [int(y.replace(" ", "")) for y in re.findall(r"2\s?0\s?\d\s?\d", hdr)][:4]
        group = None
        for line in lines:
            s = squash(line)
            g = re.match(r"(General Fund|Special Revenue Funds?|Enterprise Funds?|Internal Service Funds?)$", s)
            if g:
                group = g.group(1)
            if not re.match(r"(Total|Grand Total)", s.replace(" ", "")[:5].replace("Total", "Total")) and not s.startswith(("Total", "Grand Total")):
                continue
            label, vals = label_and_values(line)
            if len(vals) < 4:
                continue
            for y, v in zip(years, vals[:4]):
                rows.append({"book": book, "page": p, "group": group,
                             "unit": label, "year": y, "fte": v})
    return rows


def main():
    OUT.mkdir(exist_ok=True)
    fc, funds, depts, staff = [], [], [], []
    for book in book_years():
        print(book)
        pages = load_pages(book)
        fc += extract_forecast(book, pages)
        funds += extract_funds(book, pages)
        depts += extract_gf_depts(book, pages)
        staff += extract_staffing(book, pages)
    write("forecast_raw.csv", fc)
    write("funds_raw.csv", funds)
    write("gf_depts_raw.csv", depts)
    write("staffing_raw.csv", staff)


if __name__ == "__main__":
    main()
