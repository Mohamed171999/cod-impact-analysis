// Draws the page from data.js. The numbers come from Python; the live calculation is in calculator.js.
const $ = (id) => document.getElementById(id);
const int = (v) => Math.round(v).toLocaleString("en-US");
const signed = (v) => (Math.round(v) > 0 ? "+" : "") + int(v);
const pct = (v, d = 1) => `${v.toFixed(d)}%`;
const COLOR = { COD: "var(--cod)", Prepaid: "var(--prepaid)" };
const COD_NAME = "Cash on Delivery";

function el(parent, tag, attrs = {}, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  parent.appendChild(node);
  return node;
}
function canvas(id, height, label) {
  const box = $(id);
  box.replaceChildren();
  const width = Math.max(280, box.clientWidth);
  return { width, svg: el(box, "svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": label }) };
}
function tiles(id, rows) {
  $(id).replaceChildren(...rows.map(([name, value, detail]) => {
    const box = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = name; dd.textContent = value;
    if (detail) { const s = document.createElement("small"); s.textContent = detail; dd.append(s); }
    box.append(dt, dd);
    return box;
  }));
}
function table(id, head, rows) {
  const t = document.createElement("table");
  [head, ...rows].forEach((cells, i) => {
    const tr = t.insertRow();
    cells.forEach((c) => { const cell = document.createElement(i ? "td" : "th"); cell.textContent = c; tr.append(cell); });
  });
  $(id).replaceChildren(t);
}

// ---- tooltip, shared by pointer and keyboard
const tip = $("tip");
function showTip(text, x, y) {
  tip.textContent = text; tip.hidden = false;
  tip.style.left = `${Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8))}px`;
  tip.style.top = `${y - tip.offsetHeight - 12 < 8 ? y + 18 : y - tip.offsetHeight - 12}px`;
}
document.addEventListener("pointermove", (e) => {
  const mark = e.target.closest?.("[data-tip]");
  if (mark) showTip(mark.dataset.tip, e.clientX, e.clientY);
  else if (!e.target.closest?.("#c-hourly")) tip.hidden = true;
});
document.addEventListener("focusin", (e) => {
  if (!e.target.dataset?.tip) { tip.hidden = true; return; }
  const r = e.target.getBoundingClientRect();
  showTip(e.target.dataset.tip, r.left + r.width / 2, r.top);
});

// ---- decision
const inputs = $("inputs"), scale = $("scale");
function setDefaults() {
  for (const k of ["gross_margin", "outbound_shipping", "return_shipping", "cod_fee"])
    inputs[k].defaultValue = k === "gross_margin" ? DATA.costs[k] * 100 : DATA.costs[k];
}
const read = (field) => Math.min(+field.max, Math.max(+field.min, Number.isFinite(field.valueAsNumber) ? field.valueAsNumber : +field.defaultValue));

function drawDecision() {
  const costs = { ...DATA.costs, gross_margin: read(inputs.gross_margin) / 100 };
  for (const k of ["outbound_shipping", "return_shipping", "cod_fee"]) costs[k] = read(inputs[k]);
  const r = evaluate(DATA, costs, read(inputs.quality) / 100, read(scale.orders), read(scale.rescued) / 100);
  const s = DATA.switching;
  $("verdict").textContent = r.decision;
  tiles("tiles", [
    ["Contribution per COD order", `${r.cod.toFixed(1)} SAR`],
    ["Contribution per prepaid order", `${r.prepaid.toFixed(1)} SAR`],
    ["Break-even switching rate", r.breakEven === null ? "n/a" : pct(r.breakEven * 100)],
    ["Estimated switching rate", pct(s.rate * 100), `95% interval ${pct(s.low * 100, 0)} to ${pct(s.high * 100, 0)}`]]);
  tiles("value", [
    ["Removing COD", `${signed(r.remove.rate)} SAR`, `95% interval ${signed(r.remove.low)} to ${signed(r.remove.high)}`],
    ["Rescuing returned orders instead", `${signed(r.rescue)} SAR`]]);

  const { svg, width } = canvas("c-interval", 104, "Estimated switching rate with its 95% interval and the break-even rate");
  const x = (v) => 14 + (width - 28) * v;
  for (let v = 0; v <= 1.001; v += 0.2) {
    el(svg, "line", { class: "grid", x1: x(v), x2: x(v), y1: 26, y2: 76 });
    el(svg, "text", { x: x(v), y: 94, "text-anchor": "middle" }, pct(v * 100, 0));
  }
  el(svg, "line", { x1: x(s.low), x2: x(s.high), y1: 51, y2: 51, stroke: COLOR.COD, "stroke-width": 4, "stroke-linecap": "round" });
  el(svg, "circle", { cx: x(s.rate), cy: 51, r: 8, fill: COLOR.COD, stroke: "var(--surface)", "stroke-width": 2 });
  el(svg, "rect", { x: x(s.low) - 8, y: 36, width: x(s.high) - x(s.low) + 16, height: 30, fill: "transparent", tabindex: 0,
    "data-tip": `Switching rate ${pct(s.rate * 100)}\n95% interval ${pct(s.low * 100)} to ${pct(s.high * 100)}` });
  if (r.breakEven !== null) {
    const b = Math.min(1, Math.max(0, r.breakEven)), over = b !== r.breakEven;
    el(svg, "line", { class: "ref", x1: x(b), x2: x(b), y1: 22, y2: 76 });
    el(svg, "text", { class: "strong", x: x(b), y: 14, "text-anchor": b > 0.8 ? "end" : b < 0.2 ? "start" : "middle" },
      `Break-even ${pct(r.breakEven * 100)}${over ? " (off the scale)" : ""}`);
  }
}

// ---- demand
function drawHourly() {
  const h = DATA.hourly, n = h.cod.length, H = 260, top = 12, bottom = 232, left = 30;
  const { svg, width } = canvas("c-hourly", H, "Hourly COD and prepaid orders around the shutdown");
  const max = Math.ceil(Math.max(...h.cod, ...h.prepaid) / 10) * 10;
  const x = (i) => left + (width - left - 6) * i / (n - 1), y = (v) => bottom - (bottom - top) * v / max;
  const start = new Date(h.start + "Z"), at = (iso) => (new Date(iso + "Z") - start) / 36e5;
  const when = (i, o) => new Date(+start + i * 36e5).toLocaleString("en-GB", { timeZone: "UTC", ...o });
  const off = [at(DATA.window.stop), at(DATA.window.resume)];
  el(svg, "rect", { x: x(off[0]), y: top, width: x(off[1]) - x(off[0]), height: bottom - top, fill: "var(--off)" });
  for (let v = 0; v <= max; v += 10) {
    el(svg, "line", { class: "grid", x1: left, x2: width - 6, y1: y(v), y2: y(v) });
    el(svg, "text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" }, v);
  }
  const step = width < 520 ? 72 : 24;
  for (let i = (24 - start.getUTCHours()) % 24; i < n; i += step)
    el(svg, "text", { x: x(i), y: H - 8, "text-anchor": "middle" }, when(i, { day: "numeric", month: "short" }));
  for (const [key, color] of [["prepaid", COLOR.Prepaid], ["cod", COLOR.COD]])
    el(svg, "path", { d: h[key].map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(""),
      fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round" });
  const hair = el(svg, "line", { class: "grid", y1: top, y2: bottom, visibility: "hidden", style: "stroke:var(--muted)" });
  let current = 0;
  const point = (i, cx, cy) => {
    current = Math.max(0, Math.min(n - 1, i));
    hair.setAttribute("x1", x(current)); hair.setAttribute("x2", x(current)); hair.setAttribute("visibility", "visible");
    showTip(`${when(current, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}\nPrepaid ${h.prepaid[current]}\nCOD ${h.cod[current]}`, cx, cy);
  };
  const hide = () => { hair.setAttribute("visibility", "hidden"); tip.hidden = true; };
  svg.setAttribute("tabindex", 0);
  svg.addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect(), px = (e.clientX - box.left) * width / box.width;
    point(Math.round((px - left) / (width - left - 6) * (n - 1)), e.clientX, e.clientY);
  });
  svg.addEventListener("pointerleave", hide); svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const box = svg.getBoundingClientRect(), i = current + (e.key === "ArrowRight" ? 1 : -1);
    point(i, box.left + x(Math.max(0, Math.min(n - 1, i))) * box.width / width, box.top + 40);
  });
}

function bars(id, label, rows, format) {
  // Horizontal bars from a shared zero line. rows: {name, group, value, tip}
  const left = 128, gap = 58, rowH = 34;
  const { svg, width } = canvas(id, rows.length * rowH + 6, label);
  const low = Math.min(0, ...rows.map((r) => r.value)), high = Math.max(0, ...rows.map((r) => r.value));
  const from = left + (low < 0 ? gap : 0), x = (v) => from + (width - gap - from) * (v - low) / (high - low);
  rows.forEach((r, i) => {
    const y = i * rowH + 7, a = x(Math.min(0, r.value)), w = Math.max(1, Math.abs(x(r.value) - x(0)));
    const c = Math.min(4, w), right = r.value >= 0;
    const d = right ? `M${a},${y}h${w - c}q${c},0 ${c},${c}v${20 - 2 * c}q0,${c} ${-c},${c}h${c - w}z`
      : `M${a + w},${y}h${c - w}q${-c},0 ${-c},${c}v${20 - 2 * c}q0,${c} ${c},${c}h${w - c}z`;
    if (r.name !== rows[i - 1]?.name) el(svg, "text", { x: 0, y: y + 14 }, r.name);
    el(svg, "path", { d, fill: COLOR[r.group] });
    el(svg, "text", { class: "strong", x: right ? a + w + 6 : a - 6, y: y + 14, "text-anchor": right ? "start" : "end" }, format(r.value));
    el(svg, "rect", { x: 0, y: y - 6, width, height: rowH, fill: "transparent", tabindex: 0, "data-tip": r.tip });
  });
  el(svg, "line", { x1: x(0), x2: x(0), y1: 0, y2: rows.length * rowH, stroke: "var(--muted)" });
}
const groupOf = (method) => (method === COD_NAME ? "COD" : "Prepaid");

function drawGap() {
  const rows = [...DATA.impact].sort((a, b) => a.orders_gap - b.orders_gap);
  bars("c-gap", "Order gap by payment method", rows.map((r) => ({ name: r.method, group: groupOf(r.method), value: r.orders_gap,
    tip: `${r.method}\nExpected ${int(r.expected_orders)}\nActual ${int(r.actual_orders)}` })), signed);
  table("t-gap", ["Payment method", "Expected orders", "Actual orders", "Gap", "Value gap (SAR)"],
    rows.map((r) => [r.method, int(r.expected_orders), int(r.actual_orders), signed(r.orders_gap), signed(r.value_gap)]));
}
function drawQuality() {
  const by = $("by").value;
  if (by === "method") {
    const rows = [...DATA.outcomes].sort((a, b) => b.Returned + b.Cancelled - a.Returned - a.Cancelled);
    bars("c-quality", "Failure rate by payment method", rows.map((r) => ({ name: r.method, group: groupOf(r.method), value: r.Returned + r.Cancelled,
      tip: `${r.method}\nReturned ${pct(r.Returned)}\nCancelled ${pct(r.Cancelled)}` })), (v) => pct(v));
    table("t-quality", ["Payment method", "Delivered", "Returned", "Cancelled", "Pending"],
      rows.map((r) => [r.method, pct(r.Delivered), pct(r.Returned), pct(r.Cancelled), pct(r.Pending)]));
    return;
  }
  const rows = DATA.segments[by];
  bars("c-quality", `Failure rate by ${by}`, rows.map((r) => ({ name: r.name, group: r.group, value: r.rate,
    tip: `${r.name}, ${r.group}\n${pct(r.rate)} of ${int(r.orders)} orders` })), (v) => pct(v));
  table("t-quality", [by === "city" ? "City" : "Courier", "Group", "Orders", "Returned or cancelled"],
    rows.map((r) => [r.name, r.group, int(r.orders), pct(r.rate)]));
}

const sum = (key) => DATA.impact.reduce((t, r) => t + r[key], 0);
$("demand-text").textContent = `COD was off for ${(new Date(DATA.window.resume) - new Date(DATA.window.stop)) / 36e5} hours. ` +
  `Total orders were ${pct(-100 * sum("orders_gap") / sum("expected_orders"))} below expected. Other payment methods recovered ` +
  `about ${pct(DATA.switching.rate * 100, 0)} of the missing COD orders.`;
$("quality-text").textContent = `COD orders are returned or cancelled ${DATA.risk.ratio.toFixed(1)} times as often as prepaid orders ` +
  `(${pct(DATA.risk.cod * 100)} against ${pct(DATA.risk.prepaid * 100)}). This is a difference between groups, not proof that COD ` +
  "causes returns: customers choose their own payment method.";

function drawAll() { drawDecision(); drawHourly(); drawGap(); drawQuality(); }
setDefaults();
for (const form of [inputs, scale]) {
  form.addEventListener("input", drawDecision);
  form.addEventListener("submit", (e) => e.preventDefault());
}
inputs.addEventListener("reset", () => setTimeout(drawDecision));
$("by").addEventListener("change", drawQuality);
drawAll();
let lastWidth = innerWidth;
addEventListener("resize", () => { if (innerWidth !== lastWidth) { lastWidth = innerWidth; drawAll(); } });
