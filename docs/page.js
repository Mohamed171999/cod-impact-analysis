// Draws the page from data.js. The numbers come from Python; the live calculation is in calculator.js.
const $ = (id) => document.getElementById(id);
const int = (v) => Math.round(v).toLocaleString("en-US");
const signed = (v) => (Math.round(v) > 0 ? "+" : "") + int(v);
const pct = (v, d = 1) => `${v.toFixed(d)}%`;
const share = (v, d = 1) => pct(v * 100, d);
const signedShare = (v) => `${v > 0 ? "+" : ""}${share(v)}`;
const COLOR = { COD: "var(--cod)", Prepaid: "var(--prepaid)", Policy: "var(--policy)" };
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

// ---- inputs. Each field: [name, label, min, max, step, default]. Percent fields are divided by 100 when read.
const S = DATA.store, K = DATA.costs, X = DATA.scenario, C = DATA.calls;
const r1 = (v) => Math.round(v * 10) / 10;
const FIELDS = {
  "f-costs": [
    ["gross_margin%", "Gross margin (%)", 0, 95, 1, K.gross_margin * 100],
    ["outbound_shipping", "Outbound shipping (SAR)", 0, 1000, 1, K.outbound_shipping],
    ["return_shipping", "Return shipping (SAR)", 0, 1000, 1, K.return_shipping],
    ["cancel_handling", "Cost of a cancelled order (SAR)", 0, 1000, 1, K.cancel_handling],
    ["cod_fee", "Courier fee per COD order (SAR)", 0, 500, 1, K.cod_fee],
    ["prepaid_fee%", "Online payment fee (%)", 0, 20, 0.1, r1(K.prepaid_fee * 100)]],
  "f-cod": [
    ["cod_orders", "Orders per month", 1, 10000000, 1, S.cod_orders],
    ["cod_returned%", "Returned (%)", 0, 60, 0.1, r1(S.cod.returned * 100)],
    ["cod_cancelled%", "Cancelled (%)", 0, 35, 0.1, r1(S.cod.cancelled * 100)],
    ["cod_value", "Average delivered order (SAR)", 1, 100000, 1, Math.round(S.cod.order_value)]],
  "f-prepaid": [
    ["prepaid_orders", "Orders per month", 1, 10000000, 1, S.prepaid_orders],
    ["prepaid_returned%", "Returned (%)", 0, 60, 0.1, r1(S.prepaid.returned * 100)],
    ["prepaid_cancelled%", "Cancelled (%)", 0, 35, 0.1, r1(S.prepaid.cancelled * 100)],
    ["prepaid_value", "Average delivered order (SAR)", 1, 100000, 1, Math.round(S.prepaid.order_value)]],
  "f-switch": [
    ["switch%", "Best estimate (%)", 0, 100, 0.1, r1(S.switch * 100)],
    ["switch_low%", "Low (%)", 0, 100, 0.1, r1(S.switch_low * 100)],
    ["switch_high%", "High (%)", 0, 100, 0.1, r1(S.switch_high * 100)],
    ["quality%", "Profit of a switched order vs prepaid (%)", 10, 100, 1, 100]],
  scenario: [
    ["customer_fee", "Customer COD fee (SAR)", 0, 500, 1, X.customer_fee],
    ["leave_share%", "COD customers who refuse the fee (%)", 0, 100, 1, X.leave_share * 100],
    ["min_value", "Minimum order for COD (SAR)", 0, 100000, 5, X.min_value],
    ["call_cost", "Cost of one call (SAR)", 0, 500, 0.5, X.call_cost],
    ["returns_prevented%", "Returns that a call stops (%)", 0, 100, 0.1, X.returns_prevented * 100]],
};
const inputs = {};
for (const [id, fields] of Object.entries(FIELDS)) for (const [name, label, min, max, step, value] of fields) {
  const box = document.createElement("label"), input = document.createElement("input");
  Object.assign(input, { type: "number", name, min, max, step, defaultValue: Math.round(value * 100) / 100 });
  box.append(label, input);
  $(id).append(box);
  inputs[name] = input;
}
function read(name) {
  const percent = name + "%" in inputs, f = inputs[percent ? name + "%" : name];
  const v = Number.isFinite(f.valueAsNumber) ? f.valueAsNumber : +f.defaultValue;
  return Math.min(+f.max, Math.max(+f.min, v)) / (percent ? 100 : 1);
}
const readAll = (names) => Object.fromEntries(names.map((n) => [n, read(n)]));
const group = (p) => ({ returned: read(p + "_returned"), cancelled: read(p + "_cancelled"), order_value: read(p + "_value") });

// The sample store is evaluated with unrounded numbers, so an untouched page matches Python exactly.
const SAMPLE = evaluate(S, K, X, 1, DATA.valueShape, C.risks);
function current() {
  const scenario = readAll(Object.keys(X)), touched = [...$("store").querySelectorAll("input")].some((f) => f.value !== f.defaultValue);
  if (!touched) return { store: S, scenario, r: evaluate(S, K, scenario, 1, DATA.valueShape, C.risks) };
  const s = read("switch");
  const store = { cod: group("cod"), prepaid: group("prepaid"), ...readAll(["cod_orders", "prepaid_orders"]),
    switch: s, switch_low: Math.min(s, read("switch_low")), switch_high: Math.max(s, read("switch_high")) };
  return { store, scenario, r: evaluate(store, readAll(Object.keys(K)), scenario, read("quality"), DATA.valueShape, C.risks) };
}
const sar = (v) => `${signed(v)} SAR`;
const range = (o, f) => (Math.abs(o.high - o.low) < 1e-9 ? "" : `${f(Math.min(o.low, o.high))} to ${f(Math.max(o.low, o.high))}`);

function policies({ scenario: x, r }) {
  const l = r.limits, v = l.min_order_value;
  const refuse = l.max_leave.rate === null ? "No limit: customers who leave are worth more as prepaid"
    : `Loses money if more than ${share(Math.min(1, l.max_leave.rate))} refuse the fee (${l.max_leave_no_switch === null ? "no limit" : share(Math.min(1, l.max_leave_no_switch))} if none of them switch)`;
  const same = Math.abs(x.returns_prevented - X.returns_prevented) < 1e-9, stops = C.test.stopped;
  const effect = same ? `Measured in section 8: a call stops ${share(x.returns_prevented, 0)} of returns (${share(stops.low, 0)} to ${share(stops.high, 0)})`
    : `Assumption: a call stops ${share(x.returns_prevented, 0)} of returns`;
  return [
    { name: `COD fee of ${int(x.customer_fee)} SAR`, change: r.changes.fee, limit: refuse, basis: `Assumption: ${share(x.leave_share, 0)} refuse` },
    { name: `No COD below ${int(x.min_value)} SAR`, change: r.changes.min_value,
      limit: v.rate === null ? "No order value makes COD better" : `Pays off for orders below ${int(v.rate)} SAR`,
      basis: `Switching rate, same for small orders. Affects ${share(r.smallShare, 0)} of COD orders` },
    { name: "Call the risky orders (model)", change: r.changes.risky_call,
      limit: l.min_prevented === null ? "No order is worth a call" : `Loses money if a call stops less than ${share(l.min_prevented)} of returns`,
      basis: r.calledShare ? `Calls ${share(r.calledShare, 0)} of COD orders: a predicted chance above ${share(r.callFrom, 0)}. ${effect}` : effect },
    { name: "Call every COD order", change: r.changes.call, limit: `Loses money if a call costs more than ${l.max_call_cost.toFixed(1)} SAR`, basis: effect },
    { name: "Remove COD", change: r.changes.remove, limit: r.breakEven === null ? "Prepaid orders lose money" : `Pays off if more than ${share(r.breakEven)} switch`, basis: "Switching rate" },
  ];
}

function drawAnswers() {
  const d = DATA.shutdown, r = SAMPLE, l = r.limits;
  const [everyone, , model] = C.ways, stops = C.test.stopped;
  const rows = [
    ["s-demand", "Did stopping COD hurt sales?", `Yes. Sales value was ${share(-d.sales)} below expected, but estimated profit only ${share(-d.profit)} (${signedShare(d.profit_low)} to ${signedShare(d.profit_high)}).`],
    ["s-quality", "Is the return rate a reason to stop COD?", `Not alone. COD fails ${DATA.risk.ratio.toFixed(1)} times as often and still earns ${r.cod.toFixed(1)} SAR per order.`],
    ["s-remove", "Should the store remove COD?", `${r.decision}. ${share(r.breakEven, 0)} of COD customers would have to switch, and about ${share(S.switch, 0)} did (${share(S.switch_low, 0)} to ${share(S.switch_high, 0)}).` + (r.decision === "Not enough evidence" ? " Keep COD until a longer test." : "")],
    ["s-policy", "Which policy looks best?", `A COD fee of ${X.customer_fee} SAR, if fewer than ${share(l.max_leave_no_switch, 0)} to ${share(l.max_leave.rate, 0)} of COD customers refuse it. That share still needs a test.`],
    ["s-where", "Where should COD stop?", `On small orders: below about ${int(l.min_order_value.low)} SAR, COD earns less than the customers who would switch.`],
    ["s-test", "How long should the next shutdown test run?", `At least ${r.test.days} days. A 3-day test was often too short in simulations.`],
    ["s-calls", "Which orders are worth a call before shipping?", `Those with a predicted chance of a return above ${share(C.from, 0)}, about half of them. That earns ${int(model.value)} SAR a month, against ${int(everyone.value)} for calling everyone.`],
    ["s-calltest", "Does the call work?", `Yes. In a ${C.test.days}-day test it stopped ${share(stops.value, 0)} of the returns (${share(stops.low, 0)} to ${share(stops.high, 0)}).`]];
  $("answers").replaceChildren(...rows.map(([section, q, a]) => {
    const box = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd"), link = document.createElement("a");
    link.href = `#${section}`; link.textContent = q; dt.append(link); dd.textContent = a; box.append(dt, dd);
    return box;
  }));
}

function drawModel() {
  const now = current(), { store: s, r } = now;
  // 3. Remove COD?
  $("verdict").textContent = r.decision;
  tiles("tiles", [
    ["Contribution per COD order", `${r.cod.toFixed(1)} SAR`],
    ["Contribution per prepaid order", `${r.prepaid.toFixed(1)} SAR`],
    ["Break-even switching rate", r.breakEven === null ? "n/a" : share(r.breakEven)],
    ["Switching rate", share(s.switch), `Range ${share(s.switch_low, 0)} to ${share(s.switch_high, 0)}`]]);
  drawInterval(s, r.breakEven);

  // 4. Policies
  const rows = policies(now), top = rows.reduce((a, b) => (b.change.rate > a.change.rate ? b : a));
  $("best").textContent = top.change.rate > 0 ? `Highest under these inputs: ${top.name}` : "No policy beats keeping COD as it is";
  drawPolicies(rows);
  table("t-policy", ["Policy", "SAR per month", "Limit", "What it rests on"], [
    ["Keep COD as it is", "0", "", "Today's orders"],
    ...rows.map((p) => [p.name, signed(p.change.rate) + (range(p.change, signed) ? ` (${range(p.change, signed)})` : ""), p.limit, p.basis])]);

  // 5. Where should COD stop?
  const v = r.limits.min_order_value, m = r.limits.max_return_share;
  const has = (o) => o.rate !== null && o.low !== null && o.high !== null;
  tiles("limits", [
    ["COD does not pay below an order value of", v.rate === null ? "Any value" : `${int(v.rate)} SAR`, has(v) ? `Range ${range(v, int) || int(v.rate)} SAR` : ""],
    ["COD does not pay above a return rate of", m.rate === null ? "n/a" : share(m.rate), has(m) ? `Range ${range(m, share) || share(m.rate)}` : ""]]);
  drawWhere(m);

  // 6. Test length
  const t = r.test, long = t.days === null || t.days > 365;
  tiles("test", [
    ["COD off for at least", long ? "Over a year" : `${int(t.days)} ${t.days === 1 ? "day" : "days"}`],
    ["Profit change during the test", long ? "n/a" : sar(t.days * t.profit_change_per_day), long ? "" : `${sar(t.profit_change_per_day)} per day`]]);
  $("test-text").textContent = long
    ? "The switching rate is too close to break-even for a shutdown test to separate them. The two choices earn about the same."
    : "To lower the cost, turn COD off in some cities only and compare them with similar cities where it stays on. That needs more days.";
}

function drawInterval(s, breakEven) {
  const { svg, width } = canvas("c-interval", 104, "Switching rate with its range and the break-even rate");
  const x = (v) => 14 + (width - 28) * v;
  for (let v = 0; v <= 1.001; v += 0.2) {
    el(svg, "line", { class: "grid", x1: x(v), x2: x(v), y1: 26, y2: 76 });
    el(svg, "text", { x: x(v), y: 94, "text-anchor": "middle" }, share(v, 0));
  }
  el(svg, "line", { x1: x(s.switch_low), x2: x(s.switch_high), y1: 51, y2: 51, stroke: COLOR.COD, "stroke-width": 4, "stroke-linecap": "round" });
  el(svg, "circle", { cx: x(s.switch), cy: 51, r: 8, fill: COLOR.COD, stroke: "var(--surface)", "stroke-width": 2 });
  el(svg, "rect", { x: x(s.switch_low) - 8, y: 36, width: x(s.switch_high) - x(s.switch_low) + 16, height: 30, fill: "transparent", tabindex: 0,
    "data-tip": `Switching rate ${share(s.switch)}\nRange ${share(s.switch_low)} to ${share(s.switch_high)}` });
  if (breakEven === null) return;
  const b = Math.min(1, Math.max(0, breakEven)), over = b !== breakEven;
  el(svg, "line", { class: "ref", x1: x(b), x2: x(b), y1: 22, y2: 76 });
  el(svg, "text", { class: "strong", x: x(b), y: 14, "text-anchor": b > 0.8 ? "end" : b < 0.2 ? "start" : "middle" },
    `Break-even ${share(breakEven)}${over ? " (off the scale)" : ""}`);
}

function drawPolicies(rows) {
  const rowH = 50, side = 74, H = rows.length * rowH + 4;
  const { svg, width } = canvas("c-policy", H, "Monthly contribution change by policy");
  const all = rows.flatMap((p) => Object.values(p.change)), low = Math.min(0, ...all), high = Math.max(0, ...all);
  const x = (v) => side + (width - 2 * side) * (v - low) / (high - low || 1);
  rows.forEach((p, i) => {
    const y = i * rowH, c = p.change, a = x(Math.min(0, c.rate)), w = Math.max(1, Math.abs(x(c.rate) - x(0)));
    el(svg, "text", { x: 0, y: y + 13 }, p.name);
    el(svg, "path", { d: barPath(a, y + 20, w, c.rate >= 0), fill: COLOR.Policy });
    const lo = Math.min(c.low, c.high), hi = Math.max(c.low, c.high);
    if (x(hi) - x(lo) > 2) el(svg, "line", { x1: x(lo), x2: x(hi), y1: y + 30, y2: y + 30, stroke: "var(--text)", "stroke-width": 1.5 });
    const right = c.rate >= 0;
    el(svg, "text", { class: "strong", x: right ? Math.max(x(hi), x(0)) + 6 : Math.min(x(lo), x(0)) - 6, y: y + 34, "text-anchor": right ? "start" : "end" }, signed(c.rate));
    el(svg, "rect", { x: 0, y, width, height: rowH, fill: "transparent", tabindex: 0,
      "data-tip": `${p.name}\n${sar(c.rate)} per month${range(c, signed) ? `\nRange ${range(c, signed)}` : ""}` });
  });
  el(svg, "line", { x1: x(0), x2: x(0), y1: 16, y2: H, stroke: "var(--muted)" });
}

function drawWhere(limit) {
  const rows = [...DATA.cities].sort((a, b) => b.returned - a.returned);
  const line = limit.rate === null ? null : { value: limit.rate * 100, label: `Limit ${share(limit.rate)}` };
  bars("c-where", "COD return rate by sample city", rows.map((r) => ({ name: r.name, group: "COD", value: r.returned * 100,
    tip: `${r.name}\n${share(r.returned)} of ${int(r.orders)} COD orders returned` })), (v) => pct(v), line);
  if (limit.rate === null) { $("where-text").textContent = "No return rate limit exists with these costs."; return; }
  const over = rows.filter((r) => r.returned > limit.rate).map((r) => r.name);
  const lowest = Math.min(limit.low, limit.high), unclear = rows.filter((r) => r.returned > lowest && r.returned <= limit.rate).map((r) => r.name);
  $("where-text").textContent = (over.length ? `Above the limit: ${over.join(", ")}.` : "No sample city is above the limit.")
    + (unclear.length ? ` Not certain for ${unclear.join(", ")}: the limit could be as low as ${share(lowest)}.` : "");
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

function barPath(a, y, w, right) {
  const c = Math.min(4, w);
  return right ? `M${a},${y}h${w - c}q${c},0 ${c},${c}v${20 - 2 * c}q0,${c} ${-c},${c}h${c - w}z`
    : `M${a + w},${y}h${c - w}q${-c},0 ${-c},${c}v${20 - 2 * c}q0,${c} ${c},${c}h${w - c}z`;
}
function bars(id, label, rows, format, line = null) {
  // Horizontal bars from a shared zero line. rows: {name, group, value, tip}
  const left = 128, gap = 58, rowH = 34;
  const { svg, width } = canvas(id, rows.length * rowH + (line ? 24 : 6), label);
  const all = [0, ...rows.map((r) => r.value), ...(line ? [line.value] : [])], low = Math.min(...all), high = Math.max(...all);
  const from = left + (low < 0 ? gap : 0), x = (v) => from + (width - gap - from) * (v - low) / (high - low);
  rows.forEach((r, i) => {
    const y = i * rowH + 7, a = x(Math.min(0, r.value)), w = Math.max(1, Math.abs(x(r.value) - x(0)));
    const right = r.value >= 0, d = barPath(a, y, w, right);
    if (r.name !== rows[i - 1]?.name) el(svg, "text", { x: 0, y: y + 14 }, r.name);
    el(svg, "path", { d, fill: COLOR[r.group] });
    el(svg, "text", { class: "strong", x: right ? a + w + 6 : a - 6, y: y + 14, "text-anchor": right ? "start" : "end" }, format(r.value));
    el(svg, "rect", { x: 0, y: y - 6, width, height: rowH, fill: "transparent", tabindex: 0, "data-tip": r.tip });
  });
  el(svg, "line", { x1: x(0), x2: x(0), y1: 0, y2: rows.length * rowH, stroke: "var(--muted)" });
  if (line) {
    el(svg, "line", { class: "ref", x1: x(line.value), x2: x(line.value), y1: 0, y2: rows.length * rowH + 4 });
    el(svg, "text", { class: "strong", x: x(line.value), y: rows.length * rowH + 18, "text-anchor": x(line.value) > width - 60 ? "end" : "middle" }, line.label);
  }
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

function drawDemand() {
  const d = DATA.shutdown;
  tiles("shutdown", [
    ["Orders vs expected", signedShare(d.orders)],
    ["Sales value vs expected", signedShare(d.sales)],
    ["Estimated profit vs expected", signedShare(d.profit), `95% interval ${signedShare(d.profit_low)} to ${signedShare(d.profit_high)}`]]);
  $("demand-text").textContent = `COD was off for ${(new Date(DATA.window.resume) - new Date(DATA.window.stop)) / 36e5} hours. ` +
    `About ${share(S.switch, 0)} of the missing COD orders came back through other payment methods. Profit fell less than sales ` +
    "because the lost COD orders earned less each. Profit here uses the sample store's costs.";
  $("quality-text").textContent = `COD orders are returned or cancelled ${DATA.risk.ratio.toFixed(1)} times as often as prepaid orders ` +
    `(${share(DATA.risk.cod)} against ${share(DATA.risk.prepaid)}), yet an average COD order still earns ${SAMPLE.cod.toFixed(1)} SAR. ` +
    "The rate matters only after costs. It is also a difference between groups, not proof that COD causes returns: customers choose their own payment method.";
}

function drawAll() { drawHourly(); drawGap(); drawQuality(); drawModel(); drawCalls(); }
drawAnswers();
drawDemand();
writeCalls();
for (const form of [$("store"), $("scenario")]) {
  form.addEventListener("input", drawModel);
  form.addEventListener("submit", (e) => e.preventDefault());
}
$("store").addEventListener("reset", () => setTimeout(drawModel));
$("by").addEventListener("change", drawQuality);
drawAll();
let lastWidth = innerWidth;
addEventListener("resize", () => { if (innerWidth !== lastWidth) { lastWidth = innerWidth; drawAll(); } });
