// Sections 7 to 9: the model, the call test and the call list. Uses the helpers of page.js.
const range2 = (o, f) => `${f(o.low)} to ${f(o.high)}`;
const day = (iso, back = 0) => new Date(Date.parse(`${iso}T00:00:00Z`) - back * 864e5)
  .toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const WAYS = ["Call everyone", "Simple rule", "Model"];

function writeCalls() {
  const [everyone, rule, model] = C.ways, t = C.test, all = C.against_everyone, simple = C.against_rule;

  // 7. Which orders?
  $("calls-text").textContent = `A call costs ${X.call_cost} SAR and a stopped return saves ${K.outbound_shipping + K.return_shipping - K.cancel_handling}. ` +
    `A call stops ${share(X.returns_prevented, 0)} of returns (section 8), so it pays only when the chance of a return is above ${share(C.from, 0)}. The model predicts that chance for each order. ` +
    `Calling only the orders above it earns ${int(all.value)} SAR a month more than calling everyone (${range2(all, signed)}), with ${share(1 - model.calls / everyone.calls, 0)} fewer calls, ` +
    `and ${int(simple.value)} more than a simple rule (${range2(simple, signed)}). The rule is free, so a small store can start with it.`;
  table("t-ways", ["Way", "Calls each month", "Returned among the called", "Share of all returns", "SAR per month", "Range"], C.ways.map((w, i) =>
    [WAYS[i], int(w.calls), share(w.rate, 0), share(w.caught, 0), signed(w.value), range2(w, signed)]));
  $("ways-note").textContent = `Simple rule: ${rule.name[0].toLowerCase()}${rule.name.slice(1)}. Tested on the ${int(C.orders.study)} COD orders of the shutdown study, ` +
    `which the model did not see. The range covers chance in these orders only. The doubt about the call itself is larger: section 8 has it.`;
  table("t-effect", ["A call stops", "Call from", ...WAYS], C.by_effect.map((e) =>
    [share(e.share, 0) + (e.share === X.returns_prevented ? " (measured)" : e.share === C.planned.share ? " (first assumption)" : ""),
      share(e.from, 0), signed(e.everyone), signed(e.rule), signed(e.model)]));
  const last = C.groups.at(-1), gap = Math.max(...C.groups.map((g) => Math.abs(g.chance - g.returned)));
  $("groups-text").textContent = `Yes, for this decision. The orders are sorted by predicted chance and split into ten equal groups. In every group the prediction is within ` +
    `${Math.ceil(100 * gap)} points of what happened: in the riskiest one it said ${share(last.chance, 0)} and ${share(last.returned, 0)} came back. ` +
    `It cannot name each return. Given one returned and one delivered order, it ranks the returned one higher ${share(C.auc, 0)} of the time.`;
  table("t-groups", ["Group", "Predicted", "Returned"], C.groups.map((g, i) => [i + 1, share(g.chance), share(g.returned)]));

  // How it was built
  const s = C.study, out = s.steps.filter((x) => !x.stays), facts = s.mistakes.facts, [logistic, trees] = C.tried;
  $("build-text").textContent = `The model learned from ${int(C.orders.train)} orders (${day(C.periods.train[0])} to ${day(C.periods.train[1], 1)}). Every choice below used the next ` +
    `${int(C.orders.choose)} orders, and the study window was used once, for the result. At that time the effect of a call was an assumption of ${share(C.planned.share, 0)}. ` +
    `${trees.name} earned ${int(trees.saving)} SAR a month there and logistic regression ${int(logistic.saving)}, so the simpler one was chosen.`;
  table("t-ask", ["Question", "Lowest return rate", "Highest", "Clear difference"], s.answers.map((a) =>
    [a.question, `${share(a.low_rate, 0)} ${a.low}`, `${share(a.high_rate, 0)} ${a.high}`, a.yes ? "Yes" : "No"]));
  $("add-text").textContent = `Each clear difference enters the model, the largest first. It stays only if the error on new orders clearly falls.` +
    (out.length ? ` ${out.map((x) => x.name).join(" and ")} did not pass.` : "");
  table("t-add", ["Added", "Fall in the error", "Range", "SAR per month", "Stays"], s.steps.map((x) =>
    [x.name, share(x.fall, 2), range2(x, (v) => share(v, 2)), signed(x.saving), x.stays ? "Yes" : "No"]));
  const clear = facts.filter((f) => f.different).map((f) => f.name.toLowerCase());
  $("miss-text").textContent = `The model does not call ${int(s.mistakes.orders)} of these orders, and ${int(s.mistakes.missed)} of them come back. ` + (clear.length
    ? `They differ a little from the good orders (${clear.join(", ")}), but the model already uses these facts. Better predictions need new data and not a more complex model.`
    : "No fact here separates them from the good orders, so better predictions need new data and not a more complex model.");
  table("t-miss", ["Fact", "In the missed returns", "In the good orders", "Clear difference"], facts.map((f) =>
    [f.name, share(f.missed, 0), share(f.good, 0), f.different ? "Yes" : "No"]));
  const [ordinary, ...changed] = C.effects;
  table("t-effects", ["The order", "Chance of a return"], [ordinary, ...changed.sort((a, b) => b.chance - a.chance)].map((e) => [e.name, share(e.chance, 0)]));

  // 8. The test
  $("calltest-text").textContent = `The policy comparison first assumed that a call stops ${share(C.planned.share, 0)} of returns. To check it, from ${day(C.periods.test[0])} to ${day(C.periods.test[1], 1)} ` +
    `chance decided which half of the risky orders got a call. The two halves are alike in everything else, so the difference comes from the call.`;
  tiles("calltest", [
    ["Returns that the call stopped", share(t.stopped.value, 0), `95% interval ${range2(t.stopped, (v) => share(v, 0))}`],
    ["Needed to pay for the calls", share(t.needed, 0)],
    ["Earned on each call in the test", `${t.each_call.value.toFixed(2)} SAR`, `95% interval ${range2(t.each_call, (v) => v.toFixed(2))}`]]);
  const model2 = C.at_range, sure = C.sure;
  $("calltest-decision").textContent = `The call works: the whole interval is above zero. Whether it paid for every order in the test is less certain, because the interval includes a small loss. ` +
    `So the store raises the line from ${share(C.planned.from, 0)} to ${share(C.from, 0)}. Above it, the calls earn about ${int(model.value)} SAR a month, and between ${int(model2.low)} and ${int(model2.high)} ` +
    `over the measured interval. A careful store can start with orders above ${share(sure.from, 0)}: ${int(sure.calls)} calls a month that earn ${int(sure.low)} to ${int(sure.high)}.`;
  $("calltest-note").textContent = `Planned for at least ${C.test_plan.days} days, and run for ${t.days}. Assumes that a call stops the same share of returns at every risk above the line, and that no good order is lost because of a call.`;

  // 9. Today
  $("list-text").textContent = `On ${day(C.list.day)} the model picks ${C.list.calls} of ${C.list.new} new COD orders. The riskiest come first, with the two facts that raise the chance most.`;
  table("t-list", ["Order", "City", "Value, SAR", "Chance of a return", "Why"], C.list.rows.map((r) => [r.order_id, r.city, r.order_value.toFixed(2), share(r.chance, 0), r.why]));
}

function drawCalls() {
  bars("c-ways", "SAR earned each month by each way of choosing the calls", C.ways.map((w, i) => ({ name: WAYS[i], group: "Policy", value: w.value,
    tip: `${WAYS[i]}\n${int(w.calls)} calls a month\n${sar(w.value)}` })), signed);
  const { waiting, called } = C.test;
  bars("c-calltest", "Share of risky orders returned, with and without a call", [["No call", waiting], ["Call", called]].map(([name, g]) => ({ name, group: "COD",
    value: 100 * g.returned, tip: `${name}\n${share(g.returned)} of ${int(g.orders)} orders returned` })), (v) => pct(v));
  drawGroups();
}

function drawGroups() {
  const H = 240, base = 208, left = 40, { svg, width } = canvas("c-groups", H, "Predicted and actual share of returns in ten groups of orders");
  const top = Math.ceil(10 * Math.max(...C.groups.flatMap((g) => [g.chance, g.returned]))) / 10, y = (v) => base - (base - 14) * v / top;
  const step = (width - left) / C.groups.length, wide = Math.min(46, step - 10);
  for (let v = 0; v <= top + 1e-9; v += 0.1) {
    el(svg, "line", { class: "grid", x1: left, x2: width, y1: y(v), y2: y(v) });
    el(svg, "text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" }, share(v, 0));
  }
  C.groups.forEach((g, i) => {
    const x = left + i * step + (step - wide) / 2, t = y(g.returned);
    el(svg, "path", { d: `M${x},${base}V${t + 4}q0,-4 4,-4h${wide - 8}q4,0 4,4V${base}z`, fill: COLOR.COD });
    el(svg, "rect", { x: x - 3, y: y(g.chance) - 2, width: wide + 6, height: 4, rx: 2, fill: "var(--text)", stroke: "var(--surface)", "stroke-width": 1 });
    el(svg, "text", { x: x + wide / 2, y: base + 18, "text-anchor": "middle" }, i + 1);
    el(svg, "rect", { x: left + i * step, y: 0, width: step, height: base, fill: "transparent", tabindex: 0,
      "data-tip": `Group ${i + 1}\nPredicted ${share(g.chance)}\nReturned ${share(g.returned)}` });
  });
}
