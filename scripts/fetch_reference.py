"""Download the reference series used to adjust budget figures.

  * Inflation: Consumer Price Index for All Urban Consumers (CPI-U),
    Seattle-Tacoma-Bellevue, annual average (BLS series CUURS49DSA0).
  * Population: Washington OFM April 1 estimates for Kitsap County, total and
    unincorporated (the county is the local government for unincorporated
    residents). 2010-2019 from the intercensal series, 2020+ from the
    current April 1 release.

Writes data/reference.json. Run occasionally (new figures come out each
year: CPI in January/February, OFM population in late June).

    .venv/bin/python scripts/fetch_reference.py
"""
import io
import json
import urllib.request
from datetime import date

import openpyxl

from booktext import ROOT

UA = {"User-Agent": "openkitsap-budget-build", "Content-Type": "application/json"}
BLS_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
CPI_SERIES = "CUURS49DSA0"
OFM_CURRENT = "https://ofm.wa.gov/sites/default/files/public/dataresearch/pop/april1/ofm_april1_population_final.xlsx"
OFM_INTERCENSAL = "https://ofm.wa.gov/sites/default/files/public/dataresearch/pop/april1/hseries/ofm_april1_intercensal_estimates_2010_2020.xlsx"
FIRST_YEAR = 2014


def get(url, body=None):
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def fetch_cpi():
    """Annual averages. Without an API key BLS allows 10 years per request."""
    out = {}
    this_year = date.today().year
    start = FIRST_YEAR
    while start <= this_year:
        end = min(start + 9, this_year)
        resp = json.loads(get(BLS_URL, {
            "seriesid": [CPI_SERIES], "startyear": str(start),
            "endyear": str(end), "annualaverage": True}))
        if resp.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS: {resp.get('message')}")
        for row in resp["Results"]["series"][0]["data"]:
            if row["period"] == "M13":
                out[row["year"]] = float(row["value"])
        start = end + 1
    return dict(sorted(out.items()))


def kitsap_rows(xlsx_bytes, sheet=None):
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    header = None
    rows = {}
    for row in ws.iter_rows(values_only=True):
        if row and row[0] == "Line":
            header = row
            continue
        if not header or not row:
            continue
        names = [c.strip() for c in row if isinstance(c, str)]
        for want, keyname in (("Kitsap County", "total"), ("Unincorporated Kitsap County", "unincorporated")):
            if want in names and keyname not in rows:
                rows[keyname] = {}
                for h, v in zip(header, row):
                    if isinstance(h, str) and h[:4].isdigit() and isinstance(v, (int, float)):
                        rows[keyname][h[:4]] = int(v)
    return rows


def fetch_population():
    pop = {"total": {}, "unincorporated": {}}
    for url, sheet in ((OFM_INTERCENSAL, "Total Population"), (OFM_CURRENT, None)):
        rows = kitsap_rows(get(url), sheet)
        for k in pop:
            pop[k].update(rows.get(k, {}))  # current release overrides 2020
    return {k: dict(sorted(v.items())) for k, v in pop.items()}


def main():
    ref = {
        "generated": date.today().isoformat(),
        "cpi": {
            "series": CPI_SERIES,
            "name": "CPI-U, Seattle-Tacoma-Bellevue, annual average (1982-84=100)",
            "source": "https://data.bls.gov/timeseries/CUURS49DSA0",
            "values": fetch_cpi(),
        },
        "population": {
            "name": "Kitsap County April 1 population (Washington OFM)",
            "source": "https://ofm.wa.gov/data-research/population-demographics/estimates/april-1-official/",
            **fetch_population(),
        },
    }
    (ROOT / "data" / "reference.json").write_text(json.dumps(ref, indent=1))
    print("CPI:", ref["cpi"]["values"])
    print("Population:", ref["population"]["total"])
    print("Unincorporated:", ref["population"]["unincorporated"])


if __name__ == "__main__":
    main()
