import {
  css, h, money, moneyFull, number, stackedColumns, lineChart, legend, hbars,
  segmentedBar, tableView,
} from "./charts.js?v=dev";

const state = { year: null, mode: "nominal", dept: null, excludeIsf: false, whereView: "all" };
let B, REF = null;

// ------------------------------------------------------------ helpers
// Color has one meaning per family (see style.css): service-area colors only
// where departments appear, teal for General Fund money, grays for the rest.
const AREA_SLOTS = ["--s1", "--s2", "--s3", "--s4", "--s5"];
const FUND_TYPES = ["General Fund", "Special Revenue", "Enterprise", "Internal Service", "Capital Projects", "Debt Service"];
const FUND_SLOTS = ["--gf1", "--n1", "--n2", "--n3", "--n4", "--n5"];
const isDark = () => matchMedia("(prefers-color-scheme: dark)").matches;

const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const toHex = c => `#${c.map(v => Math.round(v).toString(16).padStart(2, "0")).join("")}`;
const mix = (a, b, t) => toHex(rgb(a).map((v, i) => v + (rgb(b)[i] - v) * t));
// text on a filled block: near-black on light fills, white on dark ones
function inkFor(hex) {
  const L = rgb(hex).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * L[0] + 0.7152 * L[1] + 0.0722 * L[2] > 0.36 ? "#0b0b0b" : "#ffffff";
}
// n shades of one color, strongest first: darker on light pages, lighter on dark
function shades(base, n) {
  const steps = [-0.34, -0.17, 0, 0.3, 0.52].slice(0, n);
  return steps.map(t => (t === 0 ? base
    : isDark() ? mix(base, t < 0 ? "#ffffff" : "#000000", Math.abs(t) * (t < 0 ? 1 : 0.8))
    : mix(base, t < 0 ? "#000000" : "#ffffff", Math.abs(t))));
}

const areaOf = d => (B.areas.find(a => a.departments.includes(d)) || {}).name;
const areaColor = a => css(AREA_SLOTS[B.areas.findIndex(x => x.name === a)] || "--other");
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const lastKey = o => Math.max(...Object.keys(o).map(Number));
// Years after the latest published figure use that figure: CPI for 2026 and
// population for 2027 aren't out yet. MODE_NOTES says so.
const cpiYear = y => Math.min(y, lastKey(REF.cpi.values));
const popYear = y => Math.min(y, lastKey(REF.population.total));
const cpi = y => REF.cpi.values[String(cpiYear(y))];
const pop = y => REF.population.total[String(popYear(y))];
const BASE_YEAR = 2025; // dollars are shown in this year's dollars when adjusted
const gfYears = () => Object.keys(B.gf_departments.find(d => d.department === "General Fund total").years).map(Number);
const lastGfYear = () => Math.max(...gfYears());
const lastActualGfYear = () => Math.max(...gfYears().filter(y => gfTotalRec(y).expense_status === "actual"));

function adjust(v, year, mode = state.mode) {
  if (v == null) return null;
  if (mode === "nominal") return v;
  const real = (v * cpi(BASE_YEAR)) / cpi(year);
  return mode === "real" ? real : real / pop(year);
}
const pct = (a, b) => `${a >= b ? "+" : "−"}${Math.abs(Math.round((a / b - 1) * 100))}%`;

function tile(el, label, value, delta) {
  const t = h("div", { class: "tile" });
  t.append(h("div", { class: "label" }, label), h("div", { class: "value" }, value));
  if (delta) t.appendChild(h("div", { class: "delta" }, delta));
  el.appendChild(t);
}

// ------------------------------------------------------------ overview
function renderOverview() {
  const y = Math.max(...B.funds.map(f => f.year));
  const total = B.funds.filter(f => f.year === y).reduce((s, f) => s + f.expense, 0);
  document.getElementById("hero-total").textContent = money(total);
  document.querySelectorAll(".hero-year").forEach(e => (e.textContent = y));
  document.getElementById("hero-pop").textContent = number(Math.round(pop(y) / 100) * 100);
  const gf = gfTotal(y, "adopted");
  const gf19 = gfTotal(2019, "actual");
  const staff = B.staffing[B.staffing.length - 1];
  const staff18 = B.staffing[0];
  const depts = gfDepts(y, "adopted").sort((a, b) => b.value - a.value);
  const el = document.getElementById("tiles");
  el.replaceChildren();
  tile(el, `General Fund, ${y} adopted`, money(gf), `${pct(gf, gf19)} vs. 2019 actual spending, before inflation`);
  tile(el, "General Fund per resident", money(gf / pop(y)), `${y} budget ÷ ${number(pop(y))} residents${popYear(y) !== y ? ` (${popYear(y)} estimate)` : ""}`);
  tile(el, `County staff (FTEs), ${staff.year}`, number(staff.total), `${pct(staff.total, staff18.total)} since ${staff18.year}. Newer counts aren't published yet.`);
  tile(el, "Largest General Fund department", depts[0].name, `${Math.round((depts[0].value / gf) * 100)}% of the General Fund`);
}

// ---------------------------------------------------- data accessors
function gfDepts(year, which) {
  // which: "adopted" (that year's adopted budget) or "best" (actual if known)
  return B.gf_departments
    .filter(d => d.department !== "General Fund total")
    .map(d => {
      const y = d.years[String(year)] || {};
      const value = which === "adopted" ? y.expense_adopted : y.expense;
      return { name: d.department, value, status: y.expense_status };
    })
    .filter(d => d.value > 0);
}
function gfTotalRec(year) {
  return B.gf_departments.find(d => d.department === "General Fund total").years[String(year)] || {};
}
function gfTotal(year, which) {
  const t = gfTotalRec(year);
  return which === "adopted" ? t.expense_adopted : t.expense;
}

// ------------------------------------------------------- where it goes
function renderWhere() {
  const y = state.year;
  let funds = B.funds.filter(f => f.year === y);
  const allTotal = funds.reduce((s, f) => s + f.expense, 0);
  if (state.excludeIsf) funds = funds.filter(f => f.type !== "Internal Service");
  const total = funds.reduce((s, f) => s + f.expense, 0);
  const gfView = state.whereView === "gf";
  const gfFund = funds.filter(f => f.type === "General Fund").reduce((s, f) => s + f.expense, 0);

  // the switch: both totals visible, so the size difference shows without switching
  document.getElementById("sw-all").textContent = money(total);
  document.getElementById("sw-gf").textContent = money(gfFund);
  document.querySelectorAll("[data-view]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.view === state.whereView)));
  document.getElementById("view-all").hidden = gfView;
  document.getElementById("view-gf").hidden = !gfView;
  document.getElementById("where-title").textContent = gfView ? "General Fund, within all county funds" : "All county funds, by type";

  const isfNote = state.excludeIsf ? ` without internal service funds (${money(allTotal)} with them, as the county reports it)` : "";
  document.getElementById("funds-sub").textContent = gfView
    ? `${y} adopted budget: the General Fund is ${money(gfFund)} of ${money(total)}${isfNote}, or ${Math.round((gfFund / total) * 100)}%. It's the flexible money the commissioners can direct; the rest is restricted to a purpose.`
    : state.excludeIsf
      ? `${y} adopted budget: ${money(total)}${isfNote}.`
      : `${y} adopted budget: ${money(total)} across ${funds.length} funds. General Fund money is flexible; the rest is restricted to a purpose.`;

  // the all-funds bar stays in both views; in the General Fund view the other
  // fund types fade, and the General Fund slice zooms in to its departments
  const parts = FUND_TYPES.map((t, i) => ({
    name: t, color: css(FUND_SLOTS[i]), ink: inkFor(css(FUND_SLOTS[i])),
    value: funds.filter(f => f.type === t).reduce((s, f) => s + f.expense, 0),
    dim: gfView && t !== "General Fund",
    ...(t === "General Fund" && !gfView ? { onClick: () => setWhereView("gf"), clickLabel: "Select to see its departments" } : {}),
  })).filter(p => p.value > 0);
  segmentedBar(document.getElementById("funds-bar"), parts);
  document.getElementById("funds-hint").textContent = gfView
    ? "The highlighted slice is the General Fund. Choose \u201cAll funds\u201d to see every fund."
    : "Select the General Fund slice, or the switch above, to see its departments.";
  const lg = document.getElementById("funds-legend");
  lg.replaceChildren();
  legend(lg, parts.map(p => ({ name: `${p.name} · ${money(p.value)}`, color: p.color })));
  const top = [...funds].sort((a, b) => b.expense - a.expense).slice(0, 12);
  hbars(document.getElementById("funds-top"), top.map(f => ({
    label: f.name, value: f.expense, note: `${f.type} fund ${f.code}`,
    color: css(FUND_SLOTS[FUND_TYPES.indexOf(f.type)]),
  })), { total });
  const tv = document.getElementById("funds-table");
  tv.replaceChildren();
  tableView(tv, `All funds, ${y} adopted budget (expenses)`, ["Fund", "Type", "Budget"],
    [...funds].sort((a, b) => b.expense - a.expense).map(f => [`${f.name} (${f.code})`, f.type, moneyFull(f.expense)]));

  // General Fund by department
  const depts = gfDepts(y, "adopted").sort((a, b) => b.value - a.value);
  const gf = gfTotal(y, "adopted");
  const gl = document.getElementById("gf-legend");
  gl.replaceChildren();
  legend(gl, B.areas.map(a => ({ name: a.name, color: areaColor(a.name) })));
  hbars(document.getElementById("gf-bars"), depts.map(d => ({
    label: d.name, value: d.value, color: areaColor(areaOf(d.name)), note: areaOf(d.name),
    onClick: () => selectDept(d.name, true),
  })), { total: gf });
  const gt = document.getElementById("gf-table");
  gt.replaceChildren();
  tableView(gt, `General Fund by department, ${y} adopted budget`, ["Department", "Service area", "Budget", "Share"],
    depts.map(d => [d.name, areaOf(d.name) || "", moneyFull(d.value), `${((d.value / gf) * 100).toFixed(1)}%`]));
  renderRevenueYear();
}

function setWhereView(v) {
  state.whereView = v;
  safely(renderWhere, "where");
}

// ------------------------------------------------------------ revenue
// All of it is General Fund money, so every source is a shade of teal,
// strongest for the largest. The small taxes and fees share one group so the
// shades stay tellable apart (six, not eight).
const REV_GROUPS = [
  ["Sales tax", ["Sales Tax"]],
  ["Property tax", ["Property Tax"]],
  ["Miscellaneous & other", ["Miscellaneous & Other Sources"]],
  ["Intergovernmental", ["Intergovernmental"]],
  ["Charges for services", ["Charges for Service"]],
  ["Other taxes, fines & permits", ["Other Taxes", "Fines & Forfeits", "Licenses & Permits"]],
];
const REV_SLOTS = ["--t6", "--t5", "--t4", "--t3", "--t2", "--t1"];

function revenue(year, key = "value") {
  // [{name, value, status, color}] for one year; key "adopted" for the adopted budget
  return REV_GROUPS.map(([name, srcs], i) => {
    const recs = srcs.map(s => (B.gf_revenue.find(r => r.source === s)?.years[String(year)]) || {});
    const vals = recs.map(r => r[key]);
    return {
      name, color: css(REV_SLOTS[i]), status: recs[0].status,
      value: vals.some(v => v != null) ? vals.reduce((t, v) => t + (v || 0), 0) : null,
    };
  });
}
const revYears = () => Object.keys(B.gf_revenue[0].years).map(Number).sort((a, b) => a - b);

function renderRevenueYear() {
  const y = state.year;
  const parts = revenue(y, "adopted").filter(p => p.value > 0);
  const total = parts.reduce((t, p) => t + p.value, 0);
  const sub = document.getElementById("rev-year-sub");
  const bars = document.getElementById("rev-year-bars"), tv = document.getElementById("rev-year-table");
  tv.replaceChildren();
  if (!parts.length) { bars.replaceChildren(); sub.textContent = `No revenue detail for ${y}.`; return; }
  const big2 = parts.filter(p => p.name === "Sales tax" || p.name === "Property tax").reduce((t, p) => t + p.value, 0);
  sub.textContent = `${y} adopted General Fund revenue: ${money(total)}. Sales and property taxes are ${Math.round((big2 / total) * 100)}% of it.`;
  const sorted = [...parts].sort((a, b) => b.value - a.value);
  // same color per source as the over-time chart
  hbars(bars, sorted.map(p => ({ label: p.name, value: p.value, color: p.color })), { total });
  tableView(tv, `General Fund revenue by source, ${y} adopted budget`, ["Source", "Budget", "Share"],
    sorted.map(p => [p.name, moneyFull(p.value), `${((p.value / total) * 100).toFixed(1)}%`]));
}

function renderRevenueTrend() {
  const years = range(2019, Math.max(...revYears()));
  const hatched = new Set();
  const series = REV_GROUPS.map(([name], i) => ({ name, color: css(REV_SLOTS[i]), values: [] }));
  years.forEach(y => {
    revenue(y).forEach((p, i) => { series[i].values.push(adjust(p.value || 0, y)); if (p.status === "budget") hatched.add(String(y)); });
  });
  const lg = document.getElementById("rev-legend");
  lg.replaceChildren();
  legend(lg, series.map(s => ({ name: s.name, color: s.color })));
  stackedColumns(document.getElementById("rev-chart"), {
    x: years.map(String), series, hatched, format: fmtMode, height: 320,
    title: `General Fund revenue by source, 2019 to ${years[years.length - 1]}`,
  });
  const tt = document.getElementById("rev-table");
  tt.replaceChildren();
  tableView(tt, `General Fund revenue by source (${MODE_NOTES[state.mode]})`, ["Source", ...years.map(y => `${y}${hatched.has(String(y)) ? " (budget)" : ""}`)],
    [...series.map(s => [s.name, ...s.values.map(v => fmtMode(v))]),
     ["Total", ...years.map((_, i) => fmtMode(series.reduce((t, s) => t + s.values[i], 0)))]]);

  // insight: the two big taxes, actual years only, before and after inflation
  const a0 = years[0], a1 = Math.max(...years.filter(y => !hatched.has(String(y))));
  document.getElementById("rev-sub-years").textContent = `Actual revenue through ${a1}.`;
  const v = (name, y) => revenue(y).find(p => p.name === name).value;
  const g = (name, m) => Math.round((adjust(v(name, a1), a1, m) / adjust(v(name, a0), a0, m) - 1) * 100);
  const word = n => (n >= 0 ? `up ${n}%` : `down ${Math.abs(n)}%`);
  const ly = years[years.length - 1];
  const latest = revenue(ly).filter(p => p.value > 0).sort((a, b) => b.value - a.value);
  const lt = latest.reduce((t, p) => t + p.value, 0);
  const share = p => `${Math.round((p.value / lt) * 100)}%`;
  document.getElementById("rev-insight").textContent =
    `From ${a0} to ${a1}, sales tax revenue was ${word(g("Sales tax", "nominal"))} and property tax ${word(g("Property tax", "nominal"))}. ` +
    `After inflation, sales tax was ${word(g("Sales tax", "real"))} and property tax ${word(g("Property tax", "real"))}. ` +
    `State law limits growth in the county's regular property tax levy to 1% a year, plus new construction, so it falls behind when prices rise faster. ` +
    `In the ${ly} budget, ${latest[0].name.toLowerCase()} is the largest source (${share(latest[0])}), followed by ${latest[1].name.toLowerCase()} (${share(latest[1])}).`;
}

// ------------------------------------------------------------ trends
const MODE_NOTES = {
  nominal: "Dollars as the county reported them, not adjusted for inflation.",
  real: `Adjusted for inflation to ${BASE_YEAR} dollars, using the Seattle-area Consumer Price Index. Years after ${BASE_YEAR} are left as budgeted, because their inflation isn't known yet.`,
  percap: `${BASE_YEAR} dollars per Kitsap County resident (adjusted for inflation and population growth). Years after ${BASE_YEAR} are left as budgeted, and the latest population estimate is used for years without one.`,
};

function fmtMode(v, o) {
  if (state.mode === "percap") return money(v, { digits: 0 });
  return money(v, o);
}

function renderTrends() {
  document.getElementById("mode-note").textContent = MODE_NOTES[state.mode];
  const years = range(2019, lastGfYear());
  const hatched = new Set();
  const series = B.areas.map(a => ({ name: a.name, color: areaColor(a.name), values: years.map(() => 0) }));
  years.forEach((y, i) => {
    for (const d of gfDepts(y, "best")) {
      const s = series.find(se => se.name === areaOf(d.name));
      if (s) s.values[i] += adjust(d.value, y);
      if (d.status === "budget") hatched.add(String(y));
    }
  });
  const lg = document.getElementById("trend-legend");
  lg.replaceChildren();
  legend(lg, series.map(s => ({ name: s.name, color: s.color })));
  stackedColumns(document.getElementById("trend-chart"), {
    x: years.map(String), series, hatched, format: fmtMode, height: 320,
    title: `General Fund spending by service area, 2019 to ${years[years.length - 1]}`,
  });
  document.getElementById("trend-sub-years").textContent = `Actual spending through ${lastActualGfYear()}.`;
  const tt = document.getElementById("trend-table");
  tt.replaceChildren();
  tableView(tt, `General Fund spending by service area (${MODE_NOTES[state.mode]})`, ["Service area", ...years.map(y => `${y}${hatched.has(String(y)) ? " (budget)" : ""}`)],
    [...series.map(s => [s.name, ...s.values.map(v => fmtMode(v))]),
     ["Total", ...years.map((_, i) => fmtMode(series.reduce((t, s) => t + s.values[i], 0)))]]);

  // insight: compare actual years only
  const a0 = 2019, a1 = Math.max(...years.filter(y => !hatched.has(String(y))));
  const t0 = gfTotal(a0, "best"), t1 = gfTotal(a1, "best");
  const g = m => Math.round(((adjust(t1, a1, m) / adjust(t0, a0, m)) - 1) * 100);
  const word = n => (n >= 0 ? `rose ${n}%` : `fell ${Math.abs(n)}%`);
  document.getElementById("trend-insight").textContent =
    `From ${a0} to ${a1}, the latest year with actual results, General Fund spending ${word(g("nominal"))} in dollars. ` +
    `After inflation it ${word(g("real"))}, and per resident it ${word(g("percap"))}.`;

  renderRevenueTrend();

  // staffing
  const st = B.staffing;
  const perK = state.mode === "percap";
  const sv = (s, k) => (perK ? (s[k] / pop(s.year)) * 1000 : s[k]);
  const sSeries = [
    { name: "General Fund", color: css("--gf1"), values: st.map(s => sv(s, "general_fund")) },
    { name: "Other funds", color: css("--n3"), values: st.map(s => sv(s, "other_funds")) },
  ];
  document.getElementById("staff-sub").textContent = perK
    ? "Authorized full-time-equivalent positions (FTEs) per 1,000 residents, on January 1 of each year."
    : "Authorized full-time-equivalent positions (FTEs) on January 1 of each year. Two half-time jobs count as one FTE. Not adjusted for inflation; it's a head count.";
  const sl = document.getElementById("staff-legend");
  sl.replaceChildren();
  legend(sl, sSeries.map(s => ({ name: s.name, color: s.color })));
  const f = v => number(v, perK ? 2 : 0);
  stackedColumns(document.getElementById("staff-chart"), {
    x: st.map(s => String(s.year)), series: sSeries, format: f, height: 260, title: "County staff (FTEs)",
  });
  const stt = document.getElementById("staff-table");
  stt.replaceChildren();
  tableView(stt, perK ? "FTEs per 1,000 residents" : "Authorized FTEs", ["Year", "General Fund", "Other funds", "Total"],
    st.map(s => [String(s.year), f(sv(s, "general_fund")), f(sv(s, "other_funds")), f(sv(s, "total"))]));
}

// ------------------------------------------------------- departments
function deptNames() {
  const names = new Set(B.departments.map(d => d.department));
  B.gf_departments.forEach(d => d.department !== "General Fund total" && names.add(d.department));
  return [...names];
}

function buildDeptSelect() {
  const sel = document.getElementById("dept");
  const names = deptNames();
  for (const a of B.areas) {
    const og = document.createElement("optgroup");
    og.label = a.name;
    for (const d of a.departments.filter(n => names.includes(n))) og.appendChild(new Option(d, d));
    sel.appendChild(og);
  }
  sel.addEventListener("change", () => selectDept(sel.value));
}

function selectDept(name, scroll) {
  state.dept = name;
  document.getElementById("dept").value = name;
  history.replaceState(null, "", `#dept=${encodeURIComponent(name)}`);
  safely(renderDept, "departments");
  if (scroll) document.getElementById("departments").scrollIntoView();
}

function renderDept() {
  const name = state.dept;
  const recs = B.departments.filter(d => d.department === name);
  const progs = B.programs.filter(p => p.department === name);
  document.getElementById("dept-name").textContent = name;
  const funds = [...new Set(recs.map(r => r.fund))];
  document.getElementById("dept-sub").textContent =
    `${areaOf(name) || ""}${funds.length ? ` · funded from: ${funds.join(", ")}` : ""}`;

  const years = range(2016, 2025);
  const yv = (y, k) => recs.reduce((s, r) => s + ((r.years[String(y)] || {})[k] || 0), 0);
  const tiles = document.getElementById("dept-tiles");
  tiles.replaceChildren();
  const legendEl = document.getElementById("dept-legend");
  const chartEl = document.getElementById("dept-chart");
  const tableEl = document.getElementById("dept-table");
  const progEl = document.getElementById("dept-programs");
  [legendEl, tableEl, progEl].forEach(e => e.replaceChildren());
  const deck = B.hearing_decks[name];
  const deckEl = document.getElementById("dept-deck");
  deckEl.replaceChildren();
  if (deck) {
    deckEl.append("What the department told the commissioners about its 2027 budget: ",
      h("a", { href: deck }, "September 2026 hearing presentation (PDF)"), ".");
  }

  if (!progs.length) {
    // General Administration & Operations: only the department table
    const d = B.gf_departments.find(x => x.department === name);
    const ys = range(2019, lastGfYear());
    const ly = ys[ys.length - 1];
    tile(tiles, `${ly} budget`, money(d.years[String(ly)]?.expense_adopted));
    const hatched = new Set(ys.filter(y => d.years[String(y)]?.expense_status === "budget").map(String));
    stackedColumns(chartEl, {
      x: ys.map(String), hatched, format: fmtMode, height: 260, title: `${name} spending`,
      series: [{ name, color: areaColor(areaOf(name)), values: ys.map(y => adjust(d.years[String(y)]?.expense, y)) }],
    });
    document.getElementById("dept-chart-title").textContent = "Spending";
    document.getElementById("dept-chart-sub").textContent = `General Fund only. Actual spending through ${lastActualGfYear()}; striped columns are adopted budgets.`;
    progEl.appendChild(h("p", { class: "note" }, "The budget books don't break this department into programs. It holds county-wide General Fund costs: memberships, payments to partner agencies (such as the Health District, Humane Society and WSU Extension), utilities for county buildings, and contributions to other county funds. It swings with one-time transfers."));
    return;
  }

  document.getElementById("dept-chart-title").textContent = "Spending by program, all funds";
  document.getElementById("dept-chart-sub").textContent = "Actual spending through 2023; striped columns are adopted budgets. Program detail comes from the budget books, the last of which was for 2025.";
  // newer General Fund totals come from the budget resolutions
  const gfd = B.gf_departments.find(x => x.department === name);
  const gy = lastGfYear(), ga = lastActualGfYear();
  if (gfd?.years[String(gy)]?.expense_adopted && gy > 2025) {
    const now = gfd.years[String(gy)].expense_adopted, then = gfd.years[String(ga)]?.expense;
    tile(tiles, `General Fund budget, ${gy}`, money(now), then ? `${pct(now, then)} vs. ${ga} actual (${money(then)})` : null);
  }
  tile(tiles, "2025 budget, all funds", money(yv(2025, "expense")));
  tile(tiles, "Staff (FTEs), 2025", number(yv(2025, "fte"), 1), `${number(yv(2021, "fte"), 1)} in 2021`);
  tile(tiles, "Revenue it brings in, 2025", money(yv(2025, "revenue")), "fees, grants and dedicated taxes");

  // programs: top 5 by recent size, in shades of the department's area color;
  // the rest folded into a gray "Other"
  const recent = p => [2023, 2024, 2025].reduce((s, y) => s + ((p.years[String(y)] || {}).expense || 0), 0);
  const ranked = [...progs].sort((a, b) => recent(b) - recent(a) || a.name.localeCompare(b.name));
  const shown = ranked.slice(0, 5), rest = ranked.slice(5);
  const progColors = shades(areaColor(areaOf(name)), shown.length);
  const hatched = new Set(years.filter(y => recs.some(r => r.years[String(y)]?.status === "budget")).map(String));
  const val = (p, y) => adjust((p.years[String(y)] || {}).expense || 0, y);
  const series = shown.map((p, i) => ({
    name: progs.filter(q => q.name === p.name).length > 1 ? `${p.name} (${p.fund})` : p.name,
    color: progColors[i], values: years.map(y => val(p, y)),
  }));
  if (rest.length) series.push({ name: `Other (${rest.length} programs)`, color: css("--other"), values: years.map(y => rest.reduce((s, p) => s + val(p, y), 0)) });
  legend(legendEl, series.map(s => ({ name: s.name, color: s.color })));
  stackedColumns(chartEl, { x: years.map(String), series, hatched, format: fmtMode, height: 300, title: `${name} spending by program` });
  tableView(tableEl, `${name}: spending by program (${MODE_NOTES[state.mode]})`, ["Program", ...years.map(String)],
    series.map(s => [s.name, ...s.values.map(v => (v ? fmtMode(v) : "–"))]));

  // programs table
  const t = h("table", { class: "programs" });
  const head = h("tr");
  ["Program", "Fund", "2023 actual", "2025 budget", "Staff 2025"].forEach((c, i) => head.appendChild(h("th", { scope: "col", class: i > 1 ? "num" : "" }, c)));
  t.appendChild(h("thead")).appendChild(head);
  const tb = h("tbody");
  for (const p of ranked) {
    const r = h("tr");
    const nameCell = h("td", { class: "name" }, p.name);
    if (p.formerly) nameCell.appendChild(h("div", { class: "formerly" }, `formerly ${p.formerly.join(", ")}`));
    const y23 = p.years["2023"], y25 = p.years["2025"];
    r.append(nameCell, h("td", {}, p.fund),
      h("td", { class: "num" }, y23?.status === "actual" && y23.expense != null ? moneyFull(y23.expense) : "–"),
      h("td", { class: "num" }, y25?.expense != null ? moneyFull(y25.expense) : "–"),
      h("td", { class: "num" }, y25?.fte != null ? number(y25.fte, 2) : "–"));
    tb.appendChild(r);
  }
  t.appendChild(tb);
  const sc = h("div", { class: "table-scroll" });
  sc.appendChild(t);
  progEl.appendChild(sc);
}

// ------------------------------------------------------------ forecasts
function forecastLine(book, kind, line) {
  const l = book.lines.find(x => x.kind === kind && x.line === line);
  return l ? l.values : {};
}

function renderForecasts() {
  const books = B.forecasts;
  const slots = ["--t1", "--t2", "--t3", "--t4", "--t5", "--t6"];
  const short = b => (b.source === "hearing" ? `Sep ’${String(b.book - 1).slice(2)}` : String(b.book));
  const years = range(2018, Math.max(...books.flatMap(b => Object.keys(b.status).map(Number))));
  const x = years.map(String);

  const build = (kind, line, el, tableEl, title, extra = []) => {
    const actual = {};
    for (const b of books) {
      const vals = forecastLine(b, kind, line);
      for (const [y, s] of Object.entries(b.status)) if (s === "actual" && vals[y] != null) actual[y] = vals[y];
    }
    const series = books.map((b, i) => {
      const vals = forecastLine(b, kind, line);
      const proj = {};
      for (const [y, v] of Object.entries(vals)) if (b.status[y] !== "actual") proj[y] = v;
      // start each projection from the last actual year it knew, if any
      const firstProj = Math.min(...Object.keys(proj).map(Number));
      if (vals[firstProj - 1] != null) proj[firstProj - 1] = vals[firstProj - 1];
      return { name: `${b.label} forecast`, endLabel: short(b), color: css(slots[i] || "--t6"), values: proj };
    });
    // actual revenue minus spending from the resolutions fills years no forecast reports
    if (kind === "total" && line === "Revenues minus expenditures") {
      for (const y of gfYears()) {
        const t = gfTotalRec(y);
        if (actual[y] == null && y >= 2018 && t.expense_status === "actual" && t.revenue_status === "actual") actual[y] = t.revenue - t.expense;
      }
    }
    series.push({ name: "Actual", endLabel: "Actual", color: css("--actual"), values: actual, width: 3 });
    const all = [...series, ...extra];
    lineChart(el, { x, series: all, height: 340, endLabels: true, title, tipTitle: y => y });
    tableEl.replaceChildren();
    tableView(tableEl, title, ["Series", ...x], all.map(s => [s.name, ...x.map(y => (s.values[y] != null ? money(s.values[y]) : ""))]));
    return { series, actual };
  };

  const latest = books[books.length - 1];
  const withGuide = [...books].reverse().find(b => b.lines.some(l => l.kind === "reference"));
  const guide = { name: `Two months of revenue (GFOA minimum, ${withGuide.label}'s figures)`, color: css("--muted"), values: forecastLine(withGuide, "reference", "Two months of revenue"), dash: "6 4", width: 1.5, endLabel: "2-month min." };
  const fl = document.getElementById("fc-legend");
  fl.replaceChildren();
  legend(fl, [...books.map((b, i) => ({ name: `${b.label} forecast`, color: css(slots[i]) })), { name: "Actual", color: css("--actual") }, { name: "Two months of revenue", color: css("--muted") }], "line");
  const { actual } = build("fund_balance", "Ending fund balance", document.getElementById("fc-chart"), document.getElementById("fc-table"), "General Fund ending fund balance: forecasts and actual", [guide]);

  // insight: how earlier forecasts compared with what happened
  const lastActualYear = Math.max(...Object.keys(actual).map(Number));
  const latestEst = forecastLine(latest, "fund_balance", "Ending fund balance");
  // known outcome: an actual, or the newest book's estimate for its prior year
  const known = y => actual[y] ?? (latest.status[y] === "estimate" ? latestEst[y] : null);
  const byYear = new Map(); // target year -> [{label, projected}]
  for (const b of books.slice(0, -1)) {
    const vals = forecastLine(b, "fund_balance", "Ending fund balance");
    // the furthest projected year with an actual result; failing that, an estimate
    const proj = Object.keys(vals).map(Number).filter(y => b.status[y] !== "actual");
    const cands = proj.filter(y => actual[y] != null);
    const pool = cands.length ? cands : proj.filter(y => known(y) != null);
    if (!pool.length) continue;
    const y = Math.max(...pool);
    if (!byYear.has(y)) byYear.set(y, []);
    byYear.get(y).push({ label: b.label, projected: vals[y] });
  }
  const list = xs => (xs.length < 3 ? xs.join(" and ") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
  const parts = [];
  let allBetter = true;
  for (const [y, ps] of [...byYear].sort((a, b) => a[0] - b[0])) {
    const real = known(y);
    if (ps.some(p => p.projected > real)) allBetter = false;
    const proj = list(ps.map((p, i) => `${i ? "" : "the "}${p.label} ${i ? "" : "projected "}${money(p.projected)}`));
    parts.push(`for the end of ${y}, ${proj}; ${actual[y] != null ? `it came in at ${money(real)}` : `the county now estimates ${money(real)}`}`);
  }
  const neg = Object.entries(latestEst).filter(([y, v]) => latest.status[y] === "forecast" && v < 0).map(([y]) => +y);
  let text = "";
  if (parts.length) {
    const s = parts.join(". And ");
    text += `${allBetter ? "So far the reserve has stayed higher than each forecast expected" : "Forecasts and results have differed"}: ${s.charAt(0).toLowerCase()}${s.slice(1)}. `;
  }
  if (neg.length) text += `Still, the newest forecast (${latest.label}) shows spending outgrowing revenue, with the reserve falling below zero in ${Math.min(...neg)} unless the county changes course.`;
  text += ` Actual results are shown through ${lastActualYear}.`;
  document.getElementById("fc-insight").textContent = text;

  build("total", "Revenues minus expenditures", document.getElementById("gap-chart"), document.getElementById("gap-table"), "General Fund revenue minus spending: forecasts and actual");
}

// ------------------------------------------------------------ about
function renderAbout() {
  const el = document.getElementById("book-links");
  el.replaceChildren();
  B.sources.forEach((s, i) => {
    if (i) el.appendChild(document.createTextNode(i === B.sources.length - 1 ? " and " : ", "));
    el.appendChild(h("a", { href: s.url }, s.label));
  });
  document.getElementById("generated").textContent = `Data built ${B.generated}. Population and inflation figures retrieved ${REF.generated}.`;
}

// ------------------------------------------------------------ wiring
// Each section renders on its own, so a failure in one (for example a stale
// cached file after an update) doesn't leave every later section blank.
function safely(fn, sectionId) {
  try {
    fn();
    document.querySelector(`#${sectionId} > .render-error`)?.remove();
  } catch (err) {
    console.error(err);
    const sec = document.getElementById(sectionId);
    if (sec && !sec.querySelector(":scope > .render-error")) {
      sec.appendChild(h("p", { class: "insight render-error" },
        `This section couldn't be drawn (${err.message}). Try reloading the page while holding Shift.`));
    }
  }
}

function renderAll() {
  safely(renderOverview, "overview");
  safely(renderWhere, "where");
  safely(renderTrends, "trends");
  safely(renderDept, "departments");
  safely(renderForecasts, "forecasts");
}

async function main() {
  [B, REF] = await Promise.all([
    fetch("data/budget.json", { cache: "no-cache" }).then(r => r.json()),
    fetch("data/reference.json", { cache: "no-cache" }).then(r => r.json()),
  ]);
  const years = [...new Set(B.funds.map(f => f.year))].sort();
  state.year = years[years.length - 1];
  const ysel = document.getElementById("year");
  years.slice().reverse().forEach(y => ysel.appendChild(new Option(`${y} adopted`, y)));
  ysel.addEventListener("change", () => { state.year = +ysel.value; safely(renderWhere, "where"); });
  document.getElementById("exclude-isf").addEventListener("change", e => { state.excludeIsf = e.target.checked; safely(renderWhere, "where"); });
  document.querySelectorAll("[data-view]").forEach(b => b.addEventListener("click", () => setWhereView(b.dataset.view)));
  document.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
    state.mode = b.dataset.mode;
    document.querySelectorAll("[data-mode]").forEach(x => x.setAttribute("aria-checked", String(x === b)));
    safely(renderTrends, "trends");
    safely(renderDept, "departments");
  }));
  buildDeptSelect();
  const m = location.hash.match(/^#dept=(.+)$/);
  const fromHash = m && decodeURIComponent(m[1]);
  state.dept = deptNames().includes(fromHash) ? fromHash : "Sheriff";
  document.getElementById("dept").value = state.dept;
  renderAll();
  safely(renderAbout, "about");
  if (fromHash) document.getElementById("departments").scrollIntoView();

  // re-render on resize and on light/dark change (colors come from CSS)
  let t;
  window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(renderAll, 150); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", renderAll);

  // highlight the section in view
  const links = [...document.querySelectorAll(".sections a")];
  const io = new IntersectionObserver(entries => {
    for (const e of entries) if (e.isIntersecting) links.forEach(a => a.classList.toggle("active", a.getAttribute("href") === `#${e.target.id}`));
  }, { rootMargin: "-40% 0px -55% 0px" });
  document.querySelectorAll("main section[id]").forEach(s => io.observe(s));
}

main().catch(err => {
  document.querySelector("main").prepend(h("p", { class: "insight" }, `Couldn't load the budget data: ${err.message}`));
  console.error(err);
});
