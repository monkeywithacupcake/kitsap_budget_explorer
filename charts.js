// Small SVG/HTML chart helpers for the budget explorer. No dependencies.
// Every chart gets a hover/focus tooltip and a "Show table" view, so no value
// depends on color or hovering alone.

const SVGNS = "http://www.w3.org/2000/svg";

export function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function svgEl(tag, attrs = {}, parent) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

function h(tag, attrs = {}, text) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else el.setAttribute(k, v);
  }
  if (text != null) el.textContent = text;
  return el;
}
export { h };

// ------------------------------------------------------------ formatting
export function money(v, { digits } = {}) {
  if (v == null || isNaN(v)) return "–";
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(digits ?? 2)}B`;
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(digits ?? (a >= 1e8 ? 0 : 1))}M`;
  if (a >= 1e4) return `${s}$${Math.round(a / 1e3)}K`;
  return `${s}$${Math.round(a).toLocaleString()}`;
}
export function moneyFull(v) {
  if (v == null || isNaN(v)) return "–";
  return (v < 0 ? "−$" : "$") + Math.round(Math.abs(v)).toLocaleString();
}
export function number(v, d = 0) {
  if (v == null || isNaN(v)) return "–";
  return v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
}

function niceStep(range, count) {
  const raw = range / Math.max(count, 1);
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const n = raw / mag;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
}
function ticks(min, max, count = 5) {
  if (max === min) max = min + 1;
  const step = niceStep(max - min, count);
  const out = [];
  for (let t = Math.floor(min / step) * step; t <= max + step * 1e-9; t += step) out.push(+t.toFixed(10));
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}

// --------------------------------------------------------------- tooltip
const tip = h("div", { class: "tip", role: "status", "aria-live": "polite" });
document.body.appendChild(tip);

/** rows: [{label, value, color?, line?:bool, strong?:bool}] */
export function showTip(evt, title, rows, anchor) {
  tip.replaceChildren();
  if (title) tip.appendChild(h("div", { class: "tip-title" }, title));
  for (const r of rows) {
    const row = h("div", { class: "tip-row" + (r.strong ? " strong" : "") });
    const key = h("span", { class: r.line ? "key line" : "key" });
    if (r.color) key.style.background = r.color;
    else key.style.visibility = "hidden";
    row.append(key, h("b", {}, r.value), h("span", { class: "tip-label" }, r.label));
    tip.appendChild(row);
  }
  tip.style.display = "block";
  let x, y;
  if (evt && evt.clientX != null && evt.type !== "focus") { x = evt.clientX; y = evt.clientY; }
  else {
    const b = (anchor || evt.target).getBoundingClientRect();
    x = b.left + b.width / 2; y = b.top;
  }
  const tw = tip.offsetWidth, th = tip.offsetHeight;
  let left = x + 14, top = y - th - 12;
  if (left + tw > window.innerWidth - 8) left = x - tw - 14;
  if (top < 8) top = y + 16;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${top}px`;
}
export function hideTip() { tip.style.display = "none"; }

// ---------------------------------------------------------------- table
/** Adds a "Show table" toggle under a chart. columns: [label], rows: [[cell]] */
export function tableView(container, caption, columns, rows) {
  const wrap = h("details", { class: "table-view" });
  wrap.appendChild(h("summary", {}, "Show table"));
  const scroller = h("div", { class: "table-scroll" });
  const t = h("table");
  t.appendChild(h("caption", {}, caption));
  const thead = h("thead"), tr = h("tr");
  columns.forEach((c, i) => tr.appendChild(h("th", { scope: "col", class: i ? "num" : "" }, c)));
  thead.appendChild(tr);
  const tbody = h("tbody");
  for (const r of rows) {
    const row = h("tr");
    r.forEach((c, i) => row.appendChild(h(i ? "td" : "th", i ? { class: "num" } : { scope: "row" }, c)));
    tbody.appendChild(row);
  }
  t.append(thead, tbody);
  scroller.appendChild(t);
  wrap.appendChild(scroller);
  container.appendChild(wrap);
}

// ------------------------------------------------------- hatch patterns
function hatch(defs, id, color) {
  const p = svgEl("pattern", { id, width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
  svgEl("rect", { width: 6, height: 6, fill: color }, p);
  svgEl("line", { x1: 0, y1: 0, x2: 0, y2: 6, stroke: css("--surface"), "stroke-width": 2.2, "stroke-opacity": 0.55 }, p);
  return `url(#${id})`;
}

let uid = 0;

// --------------------------------------------------------- column chart
/**
 * Stacked columns.
 * opts: { x: [labels], series: [{name, color, values: []}], hatched: Set(labels),
 *         format, height, title, totalLabel, onClick(label) }
 */
export function stackedColumns(el, opts) {
  el.replaceChildren();
  const { x, series, format = money, height = 300, hatched = new Set() } = opts;
  const W = Math.max(el.clientWidth, 300), H = height;
  const m = { t: 22, r: 12, b: 34, l: 58 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const totals = x.map((_, i) => series.reduce((s, se) => s + Math.max(0, se.values[i] || 0), 0));
  const yt = ticks(0, Math.max(...totals, 1), 5);
  const ymax = yt[yt.length - 1];
  const Y = v => m.t + ih - (v / ymax) * ih;
  const band = iw / x.length;
  const bw = Math.min(40, band * 0.62);
  const svg = svgEl("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.title || "" });
  const defs = svgEl("defs", {}, svg);
  const id = `h${++uid}`;
  for (const t of yt) {
    svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: t ? "grid" : "axis" }, svg);
    svgEl("text", { x: m.l - 8, y: Y(t) + 4, class: "tick", "text-anchor": "end" }, svg).textContent = format(t, { digits: 0 });
  }
  x.forEach((label, i) => {
    const cx = m.l + band * i + band / 2;
    const every = Math.max(1, Math.ceil(38 / band));
    if ((x.length - 1 - i) % every === 0)
      svgEl("text", { x: cx, y: H - m.b + 18, class: "tick", "text-anchor": "middle" }, svg).textContent = label;
    let acc = 0;
    const visible = series.map((s, si) => [s, si]).filter(([s]) => (s.values[i] || 0) > 0);
    visible.forEach(([s, si], k) => {
      const v = s.values[i];
      const y0 = Y(acc), y1 = Y(acc + v);
      acc += v;
      const top = k === visible.length - 1;
      const gap = k > 0 ? 2 : 0; // surface gap between segments
      const hgt = Math.max(0, y0 - y1 - gap);
      const fill = hatched.has(label) ? hatch(defs, `${id}-${si}`, s.color) : s.color;
      if (top && hgt > 4) {
        // rounded data end, square at the baseline side
        const r = 4, xL = cx - bw / 2, xR = cx + bw / 2, yT = y1, yB = y1 + hgt;
        svgEl("path", { d: `M${xL},${yB}V${yT + r}Q${xL},${yT} ${xL + r},${yT}H${xR - r}Q${xR},${yT} ${xR},${yT + r}V${yB}Z`, fill }, svg);
      } else {
        svgEl("rect", { x: cx - bw / 2, y: y1, width: bw, height: hgt, fill }, svg);
      }
    });
    if (opts.totalLabel !== false && (i === x.length - 1 || opts.labelAll)) {
      svgEl("text", { x: cx, y: Y(totals[i]) - 6, class: "val", "text-anchor": "middle" }, svg).textContent = format(totals[i]);
    }
    // hit target: the whole band
    const hit = svgEl("rect", { x: m.l + band * i, y: m.t, width: band, height: ih, class: "hit", tabindex: 0,
      "aria-label": `${label}: ${format(totals[i])}` }, svg);
    const show = e => {
      hit.classList.add("on");
      const rows = series.map(s => ({ label: s.name, value: format(s.values[i] || 0), color: s.color }))
        .filter((r, k) => series[k].values[i]).reverse();
      rows.push({ label: "Total", value: format(totals[i]), strong: true });
      showTip(e, `${label}${hatched.has(label) ? " (adopted budget)" : ""}`, rows, hit);
    };
    hit.addEventListener("pointermove", show);
    hit.addEventListener("focus", show);
    hit.addEventListener("pointerleave", () => { hit.classList.remove("on"); hideTip(); });
    hit.addEventListener("blur", () => { hit.classList.remove("on"); hideTip(); });
    if (opts.onClick) hit.addEventListener("click", () => opts.onClick(label));
  });
  el.appendChild(svg);
}

// ------------------------------------------------------------ line chart
/**
 * opts: { x: [labels], series: [{name, color, values: {label: v}, width?, dash?, endLabel?}],
 *         format, height, zero: bool, refLines: [{value, label}] }
 */
export function lineChart(el, opts) {
  el.replaceChildren();
  const { x, series, format = money, height = 320 } = opts;
  const W = Math.max(el.clientWidth, 300), H = height;
  const m = { t: 18, r: opts.endLabels ? 96 : 16, b: 34, l: 62 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const vals = series.flatMap(s => Object.values(s.values)).filter(v => v != null);
  const yt = ticks(Math.min(0, ...vals), Math.max(...vals), 6);
  const y0 = yt[0], y1 = yt[yt.length - 1];
  const Y = v => m.t + ih - ((v - y0) / (y1 - y0)) * ih;
  const X = i => m.l + (x.length === 1 ? iw / 2 : (i / (x.length - 1)) * iw);
  const svg = svgEl("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.title || "" });
  for (const t of yt) {
    svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: t === 0 ? "axis" : "grid" }, svg);
    svgEl("text", { x: m.l - 8, y: Y(t) + 4, class: "tick", "text-anchor": "end" }, svg).textContent = format(t, { digits: 0 });
  }
  const every = Math.max(1, Math.ceil((x.length * 38) / iw)); // room for "2024"
  x.forEach((label, i) => {
    if ((x.length - 1 - i) % every) return; // keep the last label
    svgEl("text", { x: X(i), y: H - m.b + 18, class: "tick", "text-anchor": "middle" }, svg).textContent = label;
  });
  for (const ref of opts.refLines || []) {
    svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(ref.value), y2: Y(ref.value), class: "ref" }, svg);
    svgEl("text", { x: W - m.r, y: Y(ref.value) - 5, class: "tick", "text-anchor": "end" }, svg).textContent = ref.label;
  }
  const ends = [];
  for (const s of series) {
    const pts = x.map((lab, i) => [i, s.values[lab]]).filter(([, v]) => v != null);
    if (!pts.length) continue;
    svgEl("path", {
      d: pts.map(([i, v], k) => `${k ? "L" : "M"}${X(i)},${Y(v)}`).join(""),
      fill: "none", stroke: s.color, "stroke-width": s.width || 2, "stroke-linejoin": "round", "stroke-linecap": "round",
      ...(s.dash ? { "stroke-dasharray": s.dash } : {}),
    }, svg);
    const [li, lv] = pts[pts.length - 1];
    svgEl("circle", { cx: X(li), cy: Y(lv), r: 4, fill: s.color, stroke: css("--surface"), "stroke-width": 2 }, svg);
    if (opts.endLabels) ends.push({ x: X(li), y: Y(lv), text: s.endLabel || s.name });
  }
  // end labels, nudged apart only slightly; legend carries identity anyway
  ends.sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 13 && Math.abs(ends[i].x - ends[i - 1].x) < 60) ends[i].y = ends[i - 1].y + 13;
  for (const e of ends) svgEl("text", { x: e.x + 8, y: e.y + 4, class: "endlabel" }, svg).textContent = e.text;
  // crosshair layer
  const cross = svgEl("line", { y1: m.t, y2: m.t + ih, class: "cross", visibility: "hidden" }, svg);
  const hit = svgEl("rect", { x: m.l, y: m.t, width: iw, height: ih, class: "hit-area", tabindex: 0, "aria-label": opts.title || "chart" }, svg);
  let focusIdx = x.length - 1;
  const showAt = (i, e) => {
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible");
    const rows = series.filter(s => s.values[x[i]] != null)
      .map(s => ({ label: s.name, value: format(s.values[x[i]]), color: s.color, line: true }));
    if (!rows.length) { hideTip(); return; }
    showTip(e, opts.tipTitle ? opts.tipTitle(x[i]) : x[i], rows, hit);
  };
  hit.addEventListener("pointermove", e => {
    const b = svg.getBoundingClientRect();
    const px = (e.clientX - b.left) * (W / b.width);
    const i = Math.max(0, Math.min(x.length - 1, Math.round(((px - m.l) / iw) * (x.length - 1))));
    showAt(i, e);
  });
  hit.addEventListener("focus", e => showAt(focusIdx, e));
  hit.addEventListener("keydown", e => {
    if (e.key === "ArrowLeft") focusIdx = Math.max(0, focusIdx - 1);
    else if (e.key === "ArrowRight") focusIdx = Math.min(x.length - 1, focusIdx + 1);
    else return;
    e.preventDefault(); showAt(focusIdx, e);
  });
  const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointerleave", off);
  hit.addEventListener("blur", off);
  el.appendChild(svg);
}

// -------------------------------------------------------------- legend
export function legend(el, items, kind = "rect") {
  const ul = h("ul", { class: "legend-list" });
  for (const it of items) {
    const li = h("li");
    const k = h("span", { class: `key ${kind}` });
    k.style.background = it.color;
    li.append(k, document.createTextNode(it.name));
    ul.appendChild(li);
  }
  el.appendChild(ul);
}

// ------------------------------------------------------ horizontal bars
/** rows: [{label, value, color, note?, onClick?}] rendered as HTML bars. */
export function hbars(el, rows, { format = money, total } = {}) {
  el.replaceChildren();
  const max = Math.max(...rows.map(r => r.value), 1);
  const list = h("div", { class: "hbars" });
  for (const r of rows) {
    const row = h(r.onClick ? "button" : "div", { class: "hbar", type: "button" });
    const name = h("span", { class: "hbar-label" }, r.label);
    const track = h("span", { class: "hbar-track" });
    const bar = h("span", { class: "hbar-fill" });
    bar.style.width = `${Math.max(0.4, (r.value / max) * 100)}%`;
    bar.style.background = r.color;
    track.appendChild(bar);
    const share = total ? ` · ${Math.round((r.value / total) * 100)}%` : "";
    const val = h("span", { class: "hbar-value" }, format(r.value));
    if (share) val.appendChild(h("span", { class: "muted" }, share));
    row.append(name, track, val);
    if (r.onClick) {
      row.addEventListener("click", r.onClick);
      row.setAttribute("aria-label", `${r.label}, ${format(r.value)}. Show details`);
    }
    const tipRows = [{ label: r.label, value: format(r.value), color: r.color }];
    if (r.note) tipRows.push({ label: r.note, value: "" });
    row.addEventListener("pointermove", e => showTip(e, null, tipRows, row));
    row.addEventListener("pointerleave", hideTip);
    list.appendChild(row);
  }
  el.appendChild(list);
}

// ------------------------------------------------------ segmented bar
/** One whole split into parts: [{name, value, color, ink}] */
export function segmentedBar(el, parts, { format = money } = {}) {
  el.replaceChildren();
  const total = parts.reduce((s, p) => s + p.value, 0);
  // parts may carry dim (fade it, to highlight the others) and onClick
  const interactive = parts.some(p => p.onClick);
  const bar = h("div", { class: "segbar", role: interactive ? "group" : "img",
    "aria-label": parts.map(p => `${p.name} ${format(p.value)} (${Math.round(p.value / total * 100)}%)`).join("; ") });
  for (const p of parts) {
    if (p.value <= 0) continue;
    const share = p.value / total;
    const seg = h("div", { class: `seg${p.dim ? " dim" : ""}${p.onClick ? " clickable" : ""}`, tabindex: 0 });
    if (p.onClick) {
      seg.setAttribute("role", "button");
      seg.setAttribute("aria-label", `${p.name}, ${format(p.value)}. ${p.clickLabel || ""}`.trim());
      seg.addEventListener("click", () => { hideTip(); p.onClick(); });
      seg.addEventListener("keydown", e => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); hideTip(); p.onClick(); }
      });
    }
    seg.style.flex = `${share} 1 0`;
    seg.style.background = p.color;
    const label = `${Math.round(share * 100)}%`;
    const txt = h("span", {}, label);
    txt.style.color = p.ink || "#fff";
    seg.appendChild(txt);
    const show = e => showTip(e, p.name, [
      { label: "of the total", value: `${(share * 100).toFixed(1)}%`, color: p.color },
      { label: "budgeted", value: format(p.value) },
      ...(p.clickLabel ? [{ label: p.clickLabel, value: "" }] : [])], seg);
    seg.addEventListener("pointermove", show);
    seg.addEventListener("focus", show);
    seg.addEventListener("pointerleave", hideTip);
    seg.addEventListener("blur", hideTip);
    bar.appendChild(seg);
  }
  el.appendChild(bar);
  // hide labels that don't fit their block
  requestAnimationFrame(() => {
    for (const seg of bar.children) {
      const s = seg.firstChild;
      if (s && s.offsetWidth + 10 > seg.clientWidth) s.style.visibility = "hidden";
    }
  });
}

// ------------------------------------------------------------ sparkline
export function sparkline(values, { width = 120, height = 28, color } = {}) {
  const pts = values.filter(v => v[1] != null);
  const svg = svgEl("svg", { width, height, viewBox: `0 0 ${width} ${height}`, class: "spark", "aria-hidden": "true" });
  if (pts.length < 2) return svg;
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const X = v => 4 + ((v - x0) / (x1 - x0 || 1)) * (width - 8);
  const Y = v => height - 4 - ((v - lo) / (hi - lo || 1)) * (height - 8);
  svgEl("path", { d: pts.map(([a, b], i) => `${i ? "L" : "M"}${X(a)},${Y(b)}`).join(""), fill: "none",
    stroke: color || css("--s1"), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
  const [la, lb] = pts[pts.length - 1];
  svgEl("circle", { cx: X(la), cy: Y(lb), r: 3, fill: color || css("--s1") }, svg);
  return svg;
}
