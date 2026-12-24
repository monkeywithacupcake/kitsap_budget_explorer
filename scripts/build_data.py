"""Combine the raw extracts in build/ into the data files the site loads.

Sources: the 2021-2025 budget books, the budget resolutions for the years
after them (2026, 2027), and the 2027 budget-hearing slides (forecast).
A resolution counts as that year's "book" in the rules below.

Rules for choosing a number when books disagree or overlap:
  * Actuals come from the most recent book that reports them (counties
    sometimes restate past years; the newest statement wins).
  * A year's budget is the adopted budget printed in that year's own book.
    If that book doesn't have it, the next book's "prior year budget" is used.
  * Year-to-date columns are ignored.
Every disagreement between books is listed in data/revisions.csv.

Writes:
  data/budget.json      everything the main views need
  data/indicators.json  performance measures (2021-2023 books)
  data/revisions.csv    actuals that differ between books
"""
import csv
import json
import re
from collections import defaultdict
from datetime import date

from booktext import ROOT

BUILD = ROOT / "build"
DATA = ROOT / "data"

DAS = "https://www.kitsap.gov/das/Documents/"
SOURCES = [
    {"year": 2021, "kind": "book", "label": "2021 budget book", "url": DAS + "Budget%20Book%202021.pdf"},
    {"year": 2022, "kind": "book", "label": "2022 budget book", "url": DAS + "Budget%20Book%20Kitsap%20County%202022.pdf"},
    {"year": 2023, "kind": "book", "label": "2023 budget book", "url": DAS + "Budget%20Book%20Kitsap%20County%202023.pdf"},
    {"year": 2024, "kind": "book", "label": "2024 budget book", "url": DAS + "Budget%20Book%20Kitsap%20County%202024.pdf"},
    {"year": 2025, "kind": "book", "label": "2025 budget book", "url": DAS + "Budget%20Book%202025.pdf"},
    {"year": 2026, "kind": "resolution", "label": "2026 budget resolution", "url": DAS + "Resolution%20Adopting%20the%202026%20Budget.pdf"},
    {"year": 2027, "kind": "resolution", "label": "2027 budget resolution", "url": "https://agendasuite.org/iip/kitsap/file/getfile/4401"},
    {"year": 2027, "kind": "hearing", "label": "2027 budget hearing slides (Sept 2026)", "url": DAS + "Intro%20Budget%20Hearings%202027.pdf"},
]

# Each department's presentation at the September 2026 budget hearings.
_PW = DAS + "Hearing%20Presentation%20Public%20Works%202027.pdf"
HEARING_DECKS = {
    "Assessor": "Assessor%202027%20Hearing%20Presentation.pdf",
    "Auditor": "Auditor%202027%20Hearing%20Presentation.pdf",
    "County Commissioners": "BOCC%202027%20Hearing%20Presentation.pdf",
    "Clerk": "Clerk%202027%20Hearing%20Presentation.pdf",
    "Administrative Services": "DAS%202027%20Hearing%20Presentation.pdf",
    "Community Development": "DCD%202027%20Hearing%20Presentation.pdf",
    "District Court": "District%20Court%202027%20Hearing%20Presentation.pdf",
    "Emergency Management": "Hearing%20Presentation%20Emergency%20Management%202027.pdf",
    "Prosecutor": "Hearing%20Presentation%20Prosecutor%202027.pdf",
    "Treasurer": "Hearing%20Presentation%20Treasurer%202027.pdf",
    "Human Resources": "Human%20Resources%202027%20Hearing%20Presentation.pdf",
    "Human Services": "Human%20Services%202027%20Hearing%20Presentation.pdf",
    "Information Services": "Information%20Services%202027%20Hearing%20Presentation.pdf",
    "Juvenile": "Juvenile%202027%20Hearing%20Presentation.pdf",
    "Medical Examiner": "Medical%20Examiner%202027%20Hearing%20Presentation.pdf",
    "Parks": "Parks%202027%20Hearing%20Presentation.pdf",
    "Sheriff": "Sheriff%202027%20Hearing%20Presentation.pdf",
    "Superior Court": "Superior%20Court%202027%20Hearing%20Presentation.pdf",
}
HEARING_DECKS = {d: DAS + f for d, f in HEARING_DECKS.items()}
for _d in ("Roads", "Sewer", "Solid Waste", "Stormwater", "Fleet"):
    HEARING_DECKS[f"Public Works: {_d}"] = _PW

# One name per department across books and tables.
DEPT_ALIASES = {
    "Board of County Commissioners": "County Commissioners",
    "County Clerk": "Clerk",
    "County Coroner": "Medical Examiner",
    "Coroner": "Medical Examiner",
    "Department of Administrative Services": "Administrative Services",
    "Dept of Emergency Management": "Emergency Management",
    "District Courts": "District Court",
    "Superior Courts": "Superior Court",
    "Facilities Maintenance": "Facilities",
    "Capital Facilities": "Facilities",
    "Capital Facilities Division": "Facilities",
    "Building Repair and Replacement": "Facilities",
    "GA&O": "General Administration & Operations",
    "General Admin. & Operations": "General Administration & Operations",
    "Auditor Elections": "Auditor",
    "Human Resources Employer Benefits": "Human Resources",
    "Public Works – Roads Division": "Public Works: Roads",
    "Public Works Sewer Utility": "Public Works: Sewer",
    "Public Works Solid Waste": "Public Works: Solid Waste",
    "Public Works Stormwater": "Public Works: Stormwater",
    "Public Works Equipment Rental and Revolving": "Public Works: Fleet",
}

# Service areas follow the county's "core services" (Budget Overview), with
# Emergency Management placed alongside law and justice.
AREAS = {
    "Law, Justice & Safety": [
        "Sheriff", "Prosecutor", "Clerk", "Public Defense", "District Court",
        "Superior Court", "Juvenile", "Medical Examiner", "Emergency Management"],
    "General Government": [
        "County Commissioners", "Assessor", "Auditor", "Treasurer",
        "Administrative Services", "Human Resources",
        "General Administration & Operations", "Information Services",
        "Risk Management"],
    "Community Services": ["Community Development", "Parks"],
    "Health & Human Services": ["Human Services"],
    "Public Works": [
        "Public Works: Roads", "Public Works: Sewer", "Public Works: Solid Waste",
        "Public Works: Stormwater", "Public Works: Fleet", "Facilities"],
}
AREA_OF = {d: a for a, ds in AREAS.items() for d in ds}

# Programs the county renamed. Old name -> current name, per department.
# Only clear one-to-one renames; reorganizations (e.g. the Prosecutor's
# units becoming divisions in 2024) stay as separate programs.
PROGRAM_ALIASES = {
    ("Auditor", "Financial"): "Financial Services",
    ("Clerk", "LFO Collections Services"): "LFO Collection Services",
    ("Facilities", "Administration"): "Administration & Operations",
    ("Facilities", "Building Repair & Replacement Fund"): "Building Repair & Replacement",
    ("Human Resources", "Human Resources"): "Human Resources Management",
    ("Parks", "Park Administration"): "Administration Program",
    ("Parks", "Park Maintenance & Resources"): "Maintenance & Operations Program",
    ("Parks", "Park Planning"): "Planning Program",
    ("Parks", "Fairgrounds & Event Center"): "Events Program",
    ("Parks", "Captial Projects Program"): "Capital Projects Program",
    ("Sheriff", "Civil Records"): "Civil & Records",
    ("Sheriff", "Corrections Division - Regional Incarceration Services"): "Corrections",
    ("Information Services", "Lean/PEAK & Project Management Office"): "PEAK & Project Management Office",
    ("Information Services", "P.E.A.K. & Project Management Office"): "PEAK & Project Management Office",
    ("Public Works: Fleet", "Equipment Rental & Revolving"): "Equipment Rental & Revolving Fund",
    ("Human Services", "1/10 of 1% Sales Tax"): "1/10 of 1% Sales Tax for MH/CD/TC",
    ("Public Works: Stormwater", "Kitsap Public Health District"): "Public Health District",
}

FUND_TYPE_SHORT = {
    "General Fund": "General Fund",
    "Special Revenue Funds": "Special Revenue",
    "Enterprise Funds": "Enterprise",
    "Internal Service Funds": "Internal Service",
    "Capital Project Funds": "Capital Projects",
    "Debt Service Funds": "Debt Service",
}


def dept(name):
    return DEPT_ALIASES.get(name, name)


def read(name):
    with open(BUILD / name, newline="") as f:
        return list(csv.DictReader(f))


def key(name):
    """Match key for program names that differ only in punctuation/case."""
    k = name.lower().replace("captial", "capital").replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "", k)


def choose(values):
    """values: list of (book, year, status, value). Returns {year: (value, status, book)}."""
    by_year = defaultdict(list)
    for book, year, status, v in values:
        by_year[year].append((book, status, v))
    out = {}
    for year, vs in by_year.items():
        actual = [x for x in vs if x[1] == "actual"]
        if actual:
            book, _, v = max(actual)
            out[year] = (v, "actual", book)
            continue
        budget = [x for x in vs if x[1] == "budget"]
        if budget:
            own = [x for x in budget if x[0] == year]
            book, _, v = own[0] if own else min(budget)
            out[year] = (v, "budget", book)
    return out


def num(v):
    v = float(v)
    return int(v) if v.is_integer() else round(v, 2)


def build_programs(revisions):
    rows = read("programs_raw.csv")
    groups = defaultdict(list)
    names = {}
    formerly = defaultdict(set)
    for r in rows:
        d = dept(r["department"])
        fund = FUND_TYPE_SHORT.get(r["section"], r["section"])
        name = PROGRAM_ALIASES.get((d, r["program"]), r["program"])
        if name != r["program"]:
            formerly[(fund, d, key(name))].add(r["program"])
            r["program"] = name
        k = (fund, d, key(r["program"]))
        groups[(k, r["measure"])].append(
            (int(r["book"]), int(r["year"]), r["status"], float(r["value"])))
        # keep the newest spelling of the program's name
        if int(r["book"]) >= names.get(k, (0, ""))[0]:
            names[k] = (int(r["book"]), r["program"])
        # record restatements
    for (k, measure), vals in groups.items():
        acts = defaultdict(dict)
        for book, year, status, v in vals:
            if status == "actual":
                acts[year][book] = v
        for year, bybook in acts.items():
            if len(bybook) > 1 and max(bybook.values()) - min(bybook.values()) > max(1, 0.001 * abs(max(bybook.values()))):
                revisions.append({
                    "table": "program", "fund": k[0], "department": k[1],
                    "item": names[k][1], "measure": measure, "year": year,
                    **{f"book_{b}": num(v) for b, v in sorted(bybook.items())},
                })
    programs = {}
    for (k, measure), vals in groups.items():
        p = programs.setdefault(k, {
            "fund": k[0], "department": k[1], "name": names[k][1], "years": {}})
        for year, (v, status, book) in choose(vals).items():
            y = p["years"].setdefault(str(year), {"status": status})
            y[measure] = num(v)
            if status == "actual":
                y["status"] = "actual"
    for k, olds in formerly.items():
        programs[k]["formerly"] = sorted(olds)
    return sorted(programs.values(), key=lambda p: (p["fund"], p["department"], p["name"]))


def build_departments():
    """Department totals by fund type and year.

    Summed within each book first (a book's programs never overlap), then
    the usual rules pick one book per year. Summing the merged program
    series instead would count renamed programs twice.
    """
    rows = read("programs_raw.csv")
    sums = defaultdict(float)
    for r in rows:
        fund = FUND_TYPE_SHORT.get(r["section"], r["section"])
        k = (fund, dept(r["department"]), r["measure"],
             int(r["book"]), int(r["year"]), r["status"])
        sums[k] += float(r["value"])
    groups = defaultdict(list)
    for (fund, d, measure, book, year, status), v in sums.items():
        groups[(fund, d, measure)].append((book, year, status, v))
    out = {}
    for (fund, d, measure), vals in groups.items():
        rec = out.setdefault((fund, d), {"fund": fund, "department": d,
                                         "area": AREA_OF.get(d), "years": {}})
        for year, (v, status, book) in choose(vals).items():
            y = rec["years"].setdefault(str(year), {"status": status})
            y[measure] = num(v)
            if status == "actual":
                y["status"] = "actual"
    return sorted(out.values(), key=lambda x: (x["fund"], x["department"]))


def build_gf_depts():
    rows = read("gf_depts_raw.csv") + read("res_gf_depts_raw.csv")
    groups = defaultdict(list)
    for r in rows:
        if r["status"] == "ytd":
            continue
        if r["book"] == "2021" and r["measure"] == "revenue":
            continue  # the 2021 book repeats its expense table under "Revenue"
        d = "General Fund total" if r["department"] == "General Fund" else dept(r["department"])
        groups[(d, r["measure"])].append(
            (int(r["book"]), int(r["year"]), r["status"], float(r["value"])))
    out = defaultdict(lambda: {"years": {}})
    for (d, measure), vals in groups.items():
        out[d]["department"] = d
        for year, (v, status, book) in choose(vals).items():
            y = out[d]["years"].setdefault(str(year), {})
            y[measure] = num(v)
            y[f"{measure}_status"] = status
        # the adopted budget, as printed in that year's own book
        for book, year, status, v in vals:
            if status == "budget" and book == year:
                out[d]["years"].setdefault(str(year), {})[f"{measure}_adopted"] = num(v)
    return sorted(out.values(), key=lambda x: x["department"])


def build_forecasts():
    """Each book's six-year General Fund forecast, line by line.

    Lines are keyed by (kind, name): "Intergovernmental" is both a revenue
    and an expense line.
    """
    rows = read("forecast_raw.csv")
    books = defaultdict(dict)
    statuses = defaultdict(dict)
    for r in rows:
        line = books[r["book"]].setdefault((r["kind"], r["line"]), {
            "kind": r["kind"], "line": r["line"], "values": {}})
        line["values"][r["year"]] = num(r["value"])
        statuses[r["book"]][r["year"]] = r["status"]
    out = [
        {"book": int(b), "label": f"{b} book", "status": dict(sorted(statuses[b].items())),
         "lines": list(lines.values())}
        for b, lines in sorted(books.items())
    ]
    # the newest forecast, from the September budget-hearing slides
    hearing = defaultdict(dict)
    for r in read("hearing_forecast_raw.csv"):
        hearing[r["book"]].setdefault((r["kind"], r["line"]), {})[r["year"]] = num(r["value"])
    for b, lines in sorted(hearing.items()):
        rev, exp = lines[("total", "Total revenues")], lines[("total", "Total expenditures")]
        lines[("total", "Revenues minus expenditures")] = {y: num(rev[y] - exp[y]) for y in rev}
        years = sorted({y for v in lines.values() for y in v})
        out.append({
            "book": int(b), "label": f"Sept {int(b) - 1} hearing", "source": "hearing",
            "status": {y: forecast_status(int(y), int(b)) for y in years},
            "lines": [{"kind": k, "line": n, "values": v} for (k, n), v in lines.items()],
        })
    return out


def forecast_status(year, book):
    if year < book - 1:
        return "actual"
    if year == book - 1:
        return "estimate"
    return "budget" if year == book else "forecast"


REVENUE_SOURCES = [  # display order: largest and most discussed first
    "Property Tax", "Sales Tax", "Other Taxes", "Intergovernmental",
    "Charges for Service", "Fines & Forfeits", "Licenses & Permits",
    "Miscellaneous & Other Sources",
]


def build_gf_revenue():
    """General Fund revenue by source, by year.

    Books: the revenue lines of each book's forecast (actual years and the
    book's own budget year; estimates and forecasts are left out).
    Resolutions: the revenue-by-account totals, grouped the same way.
    The books split Miscellaneous from Other Sources (transfers in); the
    resolutions don't, so they're combined.
    """
    vals = defaultdict(list)
    for r in read("forecast_raw.csv"):
        if r["kind"] != "revenue" or r["status"] not in ("actual", "budget"):
            continue
        src = "Miscellaneous & Other Sources" if r["line"] in ("Miscellaneous", "Other Sources") else r["line"]
        vals[(src, int(r["book"]), int(r["year"]), r["status"])].append(float(r["value"]))
    for r in read("res_gf_revenue_raw.csv"):
        if r["status"] == "ytd":
            continue
        vals[(r["source"], int(r["book"]), int(r["year"]), r["status"])].append(float(r["value"]))
    groups = defaultdict(list)
    for (src, book, year, status), vs in vals.items():
        groups[src].append((book, year, status, sum(vs)))
    out = []
    for src in REVENUE_SOURCES:
        ch = choose(groups[src])
        years = {str(y): {"value": num(v), "status": st} for y, (v, st, b) in sorted(ch.items())}
        for book, year, status, v in groups[src]:  # adopted budget, from that year's own book
            if status == "budget" and book == year:
                years.setdefault(str(year), {})["adopted"] = num(v)
        out.append({"source": src, "years": dict(sorted(years.items()))})
    unknown = set(groups) - set(REVENUE_SOURCES)
    if unknown:
        print("! revenue sources not shown:", unknown)
    return out


def build_funds():
    rows = read("funds_raw.csv") + read("res_funds_raw.csv")
    return [
        {"year": int(r["year"]), "type": FUND_TYPE_SHORT[r["fund_type"]],
         "code": r["fund_code"], "name": r["fund"], "expense": num(r["expense"])}
        for r in rows
    ]


def build_staffing():
    """County-wide authorized FTEs by year: General Fund, other funds, total."""
    rows = read("staffing_raw.csv")
    picks = defaultdict(dict)  # year -> measure -> (book, value)
    for r in rows:
        u = r["unit"].replace(" ", "").lower()
        if u in ("total-generalfund", "grandtotal-generalfund"):
            m = "general_fund"
        elif u in ("total-otherfunds", "grandtotal-otherfunds"):
            m = "other_funds"
        elif u == "grandtotal":
            m = "total"
        else:
            continue
        y, b, v = int(r["year"]), int(r["book"]), float(r["fte"])
        if b >= picks[y].get(m, (0, 0))[0]:
            picks[y][m] = (b, v)
    out = []
    for y in sorted(picks):
        d = {m: num(v) for m, (b, v) in picks[y].items()}
        if "total" not in d and {"general_fund", "other_funds"} <= d.keys():
            d["total"] = num(d["general_fund"] + d["other_funds"])
        out.append({"year": y, **d})
    return out


def build_indicators():
    rows = read("indicators_raw.csv")
    groups = defaultdict(list)
    for r in rows:
        if r["value"] == "":
            continue  # "N/A" in the book
        k = (dept(r["department"]), r["program"], r["kind"], r["indicator"])
        groups[k].append((int(r["book"]), int(r["year"]), r["status"], float(r["value"])))
    out = []
    for (d, prog, kind, label), vals in groups.items():
        ch = choose(vals)
        out.append({
            "department": d, "program": prog, "kind": kind, "indicator": label,
            "years": {str(y): {"value": num(v), "status": s} for y, (v, s, b) in sorted(ch.items())},
        })
    return out


def main():
    DATA.mkdir(exist_ok=True)
    revisions = []
    programs = build_programs(revisions)
    depts = sorted({p["department"] for p in programs} | {"General Administration & Operations"})
    unknown = [d for d in depts if d not in AREA_OF]
    if unknown:
        print("! departments without a service area:", unknown)
    budget = {
        "generated": date.today().isoformat(),
        "sources": SOURCES,
        "hearing_decks": HEARING_DECKS,
        "areas": [{"name": a, "departments": ds} for a, ds in AREAS.items()],
        "departments": build_departments(),
        "programs": programs,
        "gf_departments": build_gf_depts(),
        "gf_revenue": build_gf_revenue(),
        "forecasts": build_forecasts(),
        "funds": build_funds(),
        "staffing": build_staffing(),
    }
    (DATA / "budget.json").write_text(json.dumps(budget, separators=(",", ":")))
    inds = build_indicators()
    (DATA / "indicators.json").write_text(json.dumps(inds, separators=(",", ":")))
    cols = sorted({k for r in revisions for k in r}, key=lambda c: (not c.startswith(("table", "fund", "department", "item", "measure", "year")), c))
    with open(DATA / "revisions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(sorted(revisions, key=lambda r: (r["department"], r["item"], r["year"])))
    print(f"programs: {len(programs)}  departments: {len(depts)}  "
          f"indicators: {len(inds)}  revisions: {len(revisions)}")
    for f in ("budget.json", "indicators.json"):
        print(f"  data/{f}: {(DATA / f).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
