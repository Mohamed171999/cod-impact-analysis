// Browser version of cod_impact/policy.py. tests/test_site.py checks that both give the same answers.

const delivered = (g) => 1 - g.returned - g.cancelled;
function deliveredProfit(costs, isCod, value) {
  return value * costs.gross_margin - costs.outbound_shipping - (isCod ? costs.cod_fee : value * costs.prepaid_fee);
}
function contribution(group, costs, isCod, value = group.order_value) {
  return delivered(group) * deliveredProfit(costs, isCod, value)
    - group.returned * (costs.outbound_shipping + costs.return_shipping) - group.cancelled * costs.cancel_handling;
}

function evaluate(store, costs, scenario, quality, valueShape, risks) {
  const cod = contribution(store.cod, costs, true);
  const prepaid = contribution(store.prepaid, costs, false);
  const switched = prepaid * quality;
  const points = { rate: store.switch, low: store.switch_low, high: store.switch_high };
  const atEach = (f) => Object.fromEntries(Object.entries(points).map(([k, s]) => [k, f(s)]));

  // Remove COD?
  const breakEven = switched > 0 ? cod / switched : null;
  let decision = "Not enough evidence";
  if (breakEven === null) decision = "Prepaid orders lose money: fix unit economics first";
  else if (points.high < breakEven) decision = "Keep COD";
  else if (points.low > breakEven) decision = "Remove COD";

  // Change in contribution per month for each policy
  const fee = scenario.customer_fee * delivered(store.cod), leave = scenario.leave_share;
  const small = valueShape.map((r) => r * store.cod.order_value).filter((v) => v < scenario.min_value);
  const share = small.length / valueShape.length;
  const mean = (f) => (small.length ? small.reduce((t, v) => t + f(v), 0) / small.length : 0);
  const smallCod = mean((v) => contribution(store.cod, costs, true, v));
  const smallSwitched = quality * mean((v) => contribution(store.prepaid, costs, false, v));
  const saved = store.cod.returned * scenario.returns_prevented
    * (costs.outbound_shipping + costs.return_shipping - costs.cancel_handling);

  // The model calls an order when its chance of a return is worth more than the call.
  // risks: predicted chance and result of each tested order. Another return rate moves both in proportion.
  const stopped = costs.outbound_shipping + costs.return_shipping - costs.cancel_handling, worth = scenario.returns_prevented * stopped;
  const callFrom = worth > 0 ? scenario.call_cost / worth : Infinity;
  const scale = store.cod.returned / (risks.reduce((t, [, back]) => t + back, 0) / risks.length);
  const risky = risks.filter(([chance]) => chance * scale > callFrom), called = risky.length / risks.length;
  const caught = risky.reduce((t, [, back]) => t + back, 0) / risks.length * scale;
  const n = store.cod_orders;
  const changes = {
    remove: atEach((s) => n * (s * switched - cod)),
    fee: atEach((s) => n * ((1 - leave) * fee + leave * (s * switched - cod))),
    min_value: atEach((s) => n * share * (s * smallSwitched - smallCod)),
    call: atEach(() => n * (saved - scenario.call_cost)),
    risky_call: atEach(() => n * (caught * worth - called * scenario.call_cost)),
  };

  // The value of each unknown at which a policy stops paying off
  const maxLeave = (s) => { const loss = cod + fee - s * switched; return loss <= fee ? null : fee / loss; };
  const gapAt = (s, v) => contribution(store.cod, costs, true, v) - s * quality * contribution(store.prepaid, costs, false, v);
  const minValue = (s) => {
    const slope = gapAt(s, 1) - gapAt(s, 0);
    return slope <= 0 ? null : Math.max(0, -gapAt(s, 0) / slope);
  };
  const good = deliveredProfit(costs, true, store.cod.order_value), bad = costs.outbound_shipping + costs.return_shipping;
  const c = store.cod.cancelled;
  const maxReturn = (s) => (good + bad <= 0 ? null
    : Math.min(1 - c, Math.max(0, ((1 - c) * good - c * costs.cancel_handling - s * switched) / (good + bad))));
  const limits = { max_leave: atEach(maxLeave), max_leave_no_switch: maxLeave(0), min_order_value: atEach(minValue),
    max_return_share: atEach(maxReturn), max_call_cost: saved,
    min_prevented: caught * stopped > 0 ? (called * scenario.call_cost) / (caught * stopped) : null };

  // Days COD must be off: 80% power, 95% interval, Poisson counts, seven reference weeks
  const cDay = n / 30, pDay = store.prepaid_orders / 30, s = store.switch, weeks = 7;
  const oneDayError = Math.sqrt(pDay * (1 + 1 / weeks) + s * cDay + s * s * cDay / weeks) / cDay;
  const days = breakEven === null || breakEven === s ? null
    : Math.ceil((((1.96 + 0.84) * oneDayError) / Math.abs(s - breakEven)) ** 2);
  return { cod, prepaid, breakEven, decision, changes, limits, smallShare: share, callFrom, calledShare: called,
    test: { days, profit_change_per_day: cDay * (s * switched - cod) } };
}

if (typeof module !== "undefined") module.exports = { evaluate };
