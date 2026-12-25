// Browser version of cod_impact/profit.py. tests/test_site.py checks that both give the same answers.

function contributionPerOrder(group, costs, isCod) {
  const fees = isCod ? group.delivered * costs.cod_fee : group.deliveredValue * costs.prepaid_fee;
  const total = group.deliveredValue * costs.gross_margin - group.delivered * costs.outbound_shipping - fees
    - group.returned * (costs.outbound_shipping + costs.return_shipping)
    - group.cancelled * costs.cancel_handling;
  return total / (group.delivered + group.returned + group.cancelled);
}

function evaluate(data, costs, quality, codOrders, rescuedShare) {
  const cod = contributionPerOrder(data.cod, costs, true);
  const prepaid = contributionPerOrder(data.prepaid, costs, false);
  const switched = prepaid * quality;
  const s = data.switching;
  const breakEven = switched > 0 ? cod / switched : null;
  let decision = "Not enough evidence";
  if (breakEven === null) decision = "Prepaid orders lose money: fix unit economics first";
  else if (s.high < breakEven) decision = "Keep COD";
  else if (s.low > breakEven) decision = "Remove COD";

  const g = data.cod;
  const returnedShare = g.returned / (g.delivered + g.returned + g.cancelled);
  const gainPerRescue = (g.deliveredValue / g.delivered) * costs.gross_margin - costs.cod_fee + costs.return_shipping;
  const removal = (rate) => codOrders * (rate * switched - cod);
  return { cod, prepaid, breakEven, decision,
    remove: { rate: removal(s.rate), low: removal(s.low), high: removal(s.high) },
    rescue: codOrders * returnedShare * rescuedShare * gainPerRescue };
}

if (typeof module !== "undefined") module.exports = { evaluate };
