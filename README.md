# Kitsap County Budget Explorer

An interactive guide to Kitsap County, WA's budget, for budget.openkitsap.org. It's a sibling of [housing.openkitsap.org](https://housing.openkitsap.org). The site shows:

- where the money goes in a given year: all funds by type, and the General Fund by department;
- where General Fund money comes from (property tax, sales tax, state and federal money, interest and more), for a given year and over time;
- how General Fund spending and county staffing have changed since 2016–2019, as reported, adjusted for inflation, or per resident;
- each department's programs and staff;
- each year's six-year General Fund forecast compared with what actually happened;
- how the budget gets made, and how to take part.

## Run it

```sh
python3 -m http.server 8765     # then open http://localhost:8765
```

It's a static site (`index.html`, `app.js`, `charts.js`, `style.css`, `data/`) with no dependencies, so it can be hosted anywhere.

## Rebuild the data

All numbers come from county PDFs: the 2021–2025 budget books, the 2026 and 2027 budget resolutions (the county hasn't published a book since 2025), and the September 2026 budget-hearing slides. To rebuild:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
sh scripts/build_all.sh
```

| Step | Script | Output |
|---|---|---|
| Download the books, resolutions and hearing slides | `scripts/fetch_books.py` | `budget_books/*.pdf` |
| PDF → page text (cached; `--force` to redo) | `scripts/pdf_to_text.py` | `build/text/<year>.txt`, `resolution_<year>.txt`, `hearing_<year>.txt` |
| Program tables and performance measures | `scripts/extract_programs.py` | `build/programs_raw.csv`, `build/indicators_raw.csv` |
| Forecast, funds, department and staffing tables | `scripts/extract_tables.py` | `build/*_raw.csv` |
| Funds, departments and revenue sources from resolutions; hearing forecast | `scripts/extract_resolutions.py` | `build/res_*_raw.csv`, `build/hearing_forecast_raw.csv` |
| Merge, choose and clean | `scripts/build_data.py` | `data/budget.json`, `data/indicators.json`, `data/revisions.csv` |
| Inflation and population (run once a year) | `scripts/fetch_reference.py` | `data/reference.json` |

`build/` holds intermediate files and isn't committed. `data/` is what the site loads, so commit it.

### When a new budget book comes out

1. Add its URL to `BOOKS` in `scripts/fetch_books.py` and to `SOURCES` in `scripts/build_data.py`.
2. Run `sh scripts/build_all.sh` and read the output for warnings. Department or program names the county changed show up as new lines. Map them in `DEPT_ALIASES` or `PROGRAM_ALIASES` in `build_data.py`.
3. Run `scripts/fetch_reference.py` for the latest inflation and population figures.
4. Look at the site locally, then push.

### When a budget is adopted and there's no book

Each December the commissioners adopt a resolution. Its attachments list every fund's budget and the General Fund revenue and expenses by department, with actual results from two years earlier. The 2027 resolution was posted on the commissioners' agenda (agendasuite.org/iip/kitsap, Dec 7, 2026 meeting) before it reached the county budget page.

1. Add its URL to `RESOLUTIONS` in `scripts/fetch_books.py` and to `SOURCES` in `build_data.py`. Do the same for the September hearing slides (`HEARINGS`) when they include the "General Fund – Status Quo Services" table, and update `HEARING_DECKS` with the departments' presentations.
2. Run `sh scripts/build_all.sh`. `extract_resolutions.py` checks every table against its printed totals and stops if they don't add up. The 2027 resolution's numbers come out of the PDF with stray spaces ("1 40,804,593"), which it rejoins, so the check matters.

If a full budget book for 2026 or later appears, add it as above. Its program pages and staffing appendix extend the views that now stop at 2025.

## How the numbers are chosen

- **Actual results** come from the newest book or resolution that reports them. The county sometimes restates past years; `data/revisions.csv` lists every figure that differs between books.
- **A year's budget** is the adopted budget printed in that year's own book or resolution, without later amendments.
- **General Fund revenue by source** comes from the books' forecast revenue lines (actual years, and each book's own budget year) and from the resolutions' revenue-by-account totals. The resolutions are grouped to match the books, which was checked against the 2025 budget, where both report every line: property tax is the 3110 accounts plus timber excise tax; sales tax is the 3130 accounts; the books' "Miscellaneous" and "Other Sources" are combined because the resolutions combine them. The site shows other taxes, fines, licenses and permits as one group, so its six teal shades stay distinguishable.
- **Program detail and staffing** come only from budget books, so they stop at 2025. Funds and General Fund departments run through 2027.
- **The newest forecast** is the "Status Quo Services" table in the September 2026 hearing slides: revenue, spending and reserves for 2025–2029. It comes before the final 2027 budget, which differs slightly ($147.12M adopted vs. $147.19M in the slides).
- **General Fund departments** come from the books' "Expenses by Department/Office" tables, which add up to the General Fund total. **Programs** come from each program page.
- **Department totals across all funds** are summed within each book first, then chosen across books. Summing merged program histories would double-count renamed programs.
- **Inflation** uses the Seattle-Tacoma-Bellevue CPI-U annual average, shown in 2025 dollars. 2026–2027 aren't adjusted, because those years' CPI isn't published yet. **Per resident** uses OFM's April 1 population estimates for the whole county, with 2027 using the 2026 estimate.

### Known problems in the source books

- **2021:** The "Revenue by Department" table repeats the expense table, so the build skips it.
- **2021:** The staffing appendix text comes out with its letters shuffled. County totals still parse; unit detail for 2018 is missing.
- **2024:** Several pages use a font with no text mapping, including the Commissioners, Emergency Management, Facilities and Information Services program pages. Their figures come from the 2023 and 2025 books, which overlap.
- **2023:** Human Resources history is shifted by one year compared with the 2021 and 2022 books.
- **2024 reserve:** No document read so far gives the actual General Fund ending balance for 2024 (the 2025 book estimated it; the hearing slides start at 2025). The reserve chart's actual line skips that year.
- **Performance measures are not on the site (removed Dec 2026).** The 2021–2023 books' measures end in 2021 at best, and the extraction misreads some tables. For example, Assessor "Cost per Parcel" came out as 4, 1, 9, 1 instead of $21.09–$18.23. The build still writes `data/indicators.json`, but the site doesn't load or publish it. 

## Publish (GitHub Pages)

`.github/workflows/deploy.yml` publishes the page files and `data/` on every push to `main`. One-time setup is the same as the housing site:

1. Create an empty GitHub repository and push this folder.
2. Go to **Settings → Pages → Source** and choose **GitHub Actions**.
3. Set the custom domain (budget.openkitsap.org) under **Settings → Pages**, and add a CNAME DNS record pointing to `<you>.github.io`.

The budget book PDFs (about 90 MB) are in `.gitignore`. `scripts/fetch_books.py` re-downloads them.

## Ideas for next steps

- **Your share:** a property-tax calculator. Enter a home value to see what the county portion of the bill pays for, using Appendix B, Property Tax Levy Rates. Make clear that schools, fire districts and others get most of the bill.
- **Bring back performance measures (planned).** Hand-pick 3–5 measures per department, with 2020–2024 results, from the 2025 book's appendix "Performance Measures & Budget Questions" (book page 338 on). Add each department's answer on what a 6% cut in 2026 would mean. See `archive/performance-measures/NOTES.md`.
- **Staffing after 2025:** the 2026 Resident's Guide has headcounts by department (not FTEs, so not directly comparable).
- **2027 by function:** the 2027 resolution's first attachment splits revenue and spending by function (public safety, transportation and more) across fund types.
- **Revenue detail:** the resolutions list every General Fund revenue account (investment interest alone was $14.2M in 2025). A drill-down could show it.
- **Audited totals** from the Auditor's annual financial reports (ACFR) for 2024 and 2025, as a cross-check.
- **Longer history**, from the Washington State Auditor's Financial Intelligence Tool (FIT).
- **Quarterly amendments:** how much the budget changes after adoption.

## Sources

- [Kitsap County Budget & Finance](https://www.kitsap.gov/das/Pages/bgt.aspx): budget books 2021–2025, budget resolutions, hearing presentations.
- [Kitsap County commissioners' agendas](https://agendasuite.org/iip/kitsap): the 2027 budget resolution (Dec 7, 2026).
- [BLS CPI-U, Seattle-Tacoma-Bellevue (CUURS49DSA0)](https://data.bls.gov/timeseries/CUURS49DSA0).
- [Washington OFM April 1 population estimates](https://ofm.wa.gov/data-research/population-demographics/estimates/april-1-official/), current release and 2010–2020 intercensal series.

This is an independent OpenKitsap project. It isn't affiliated with Kitsap County.
