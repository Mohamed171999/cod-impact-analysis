"""Compare COD policies, find the limits where each one stops paying off, and plan a test.

Every policy is measured against keeping COD as it is today. docs/calculator.js repeats these
formulas in the browser, and tests/test_site.py checks that both give the same answers.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .config import Costs
from .profit import Store, contribution, delivered_profit


@dataclass(frozen=True)
class Scenario:
    """Policy settings. The two response rates are assumptions to test, not measurements."""

    customer_fee: float = 15.0       # SAR added to a COD order, collected on delivery
    leave_share: float = 0.15        # ASSUMPTION: COD customers who refuse the fee
    min_value: float = 110.0         # SAR, no COD below this order value
    call_cost: float = 2.0           # SAR per COD order
    returns_prevented: float = 0.30  # ASSUMPTION until call_test.py: returns stopped before shipping by a call


def call_from(costs: Costs = Costs(), scenario: Scenario = Scenario()) -> float:
    """Call an order when its chance of a return is above this. There, a call saves exactly what it costs."""
    worth = scenario.returns_prevented * costs.stopped_return
    return scenario.call_cost / worth if worth > 0 else math.inf


def _switch_points(store: Store) -> dict:
    return {"rate": store.switch, "low": store.switch_low, "high": store.switch_high}


def removal_decision(store: Store, costs: Costs = Costs(), quality: float = 1.0) -> dict:
    """Break-even switching rate = profit per COD order / profit per switched order.

    quality scales the profit of a switched order against today's prepaid order.
    Keep or Remove only when the whole interval is on one side of break-even.
    """
    cod, prepaid = contribution(store.cod, costs, True), contribution(store.prepaid, costs, False)
    result = {"cod": cod, "prepaid": prepaid, "break_even": None}
    if prepaid * quality <= 0:
        return result | {"decision": "Prepaid orders lose money: fix unit economics first"}
    break_even = cod / (prepaid * quality)
    decision = ("Keep COD" if store.switch_high < break_even
                else "Remove COD" if store.switch_low > break_even else "Not enough evidence")
    return result | {"break_even": break_even, "decision": decision}


def risky_calls(store: Store, risks, costs: Costs, scenario: Scenario) -> tuple[float, float]:
    """Share of the COD orders that the model calls, and the share of orders that are called and would come back.

    risks: the predicted chance of each tested order and whether it came back. Another return rate moves both in proportion.
    """
    chance, returned = np.asarray(risks, float).T
    scale = store.cod.returned / returned.mean()
    called = chance * scale > call_from(costs, scenario)
    return called.mean(), (returned * called).mean() * scale


def compare_policies(store: Store, value_shape, risks, costs: Costs = Costs(), scenario: Scenario = Scenario(),
                     quality: float = 1.0) -> dict:
    """Change in contribution, SAR per month, at the switching estimate and at both interval ends.

    value_shape: COD order values divided by their average, describing how they are spread.
    """
    cod = contribution(store.cod, costs, True)
    switched = contribution(store.prepaid, costs, False) * quality
    small = np.asarray(value_shape) * store.cod.order_value
    share = np.mean(small < scenario.min_value)
    small = small[small < scenario.min_value]
    small_cod = contribution(store.cod, costs, True, small).mean() if share else 0.0
    small_switched = contribution(store.prepaid, costs, False, small).mean() * quality if share else 0.0
    stopped = scenario.returns_prevented * costs.stopped_return
    call = store.cod.returned * stopped - scenario.call_cost
    called, caught = risky_calls(store, risks, costs, scenario)
    fee, leave = scenario.customer_fee * store.cod.delivered, scenario.leave_share

    changes = {"remove": {}, "fee": {}, "min_value": {}, "call": {}, "risky_call": {}}
    for point, s in _switch_points(store).items():
        changes["remove"][point] = store.cod_orders * (s * switched - cod)
        changes["fee"][point] = store.cod_orders * ((1 - leave) * fee + leave * (s * switched - cod))
        changes["min_value"][point] = store.cod_orders * share * (s * small_switched - small_cod)
        changes["call"][point] = store.cod_orders * call
        changes["risky_call"][point] = store.cod_orders * (caught * stopped - called * scenario.call_cost)
    return changes


def policy_limits(store: Store, risks, costs: Costs = Costs(), scenario: Scenario = Scenario(),
                  quality: float = 1.0) -> dict:
    """The value of each unknown at which a policy stops paying off. None means no limit was found."""
    cod = contribution(store.cod, costs, True)
    switched = contribution(store.prepaid, costs, False) * quality
    fee = scenario.customer_fee * store.cod.delivered

    def max_leave(s):
        loss = cod + fee - s * switched
        return None if loss <= fee else fee / loss

    def min_order_value(s):
        # Both profits are straight lines in the order value: find where they cross.
        gap_at_0 = contribution(store.cod, costs, True, 0.0) - s * quality * contribution(store.prepaid, costs, False, 0.0)
        gap_at_1 = contribution(store.cod, costs, True, 1.0) - s * quality * contribution(store.prepaid, costs, False, 1.0)
        slope = gap_at_1 - gap_at_0
        return None if slope <= 0 else max(0.0, -gap_at_0 / slope)

    def max_return_share(s):
        good = delivered_profit(costs, True, store.cod.order_value)
        bad = costs.outbound_shipping + costs.return_shipping
        if good + bad <= 0:
            return None
        cancelled = store.cod.cancelled
        limit = ((1 - cancelled) * good - cancelled * costs.cancel_handling - s * switched) / (good + bad)
        return min(1 - cancelled, max(0.0, limit))

    points = _switch_points(store)
    called, caught = risky_calls(store, risks, costs, scenario)
    return {
        "max_leave": {k: max_leave(s) for k, s in points.items()},
        "max_leave_no_switch": max_leave(0.0),
        "min_order_value": {k: min_order_value(s) for k, s in points.items()},
        "max_return_share": {k: max_return_share(s) for k, s in points.items()},
        "max_call_cost": store.cod.returned * scenario.returns_prevented * costs.stopped_return,
        # The same calls lose money if they stop a smaller share of the returns than this.
        "min_prevented": called * scenario.call_cost / (caught * costs.stopped_return) if caught * costs.stopped_return > 0 else None,
    }


def plan_test(store: Store, costs: Costs = Costs(), quality: float = 1.0, reference_weeks: int = 7) -> dict:
    """Days COD must be off to separate the switching rate from break-even (80% power, 95% interval).

    Counts are treated as Poisson. Real stores are noisier, so read the answer as a minimum.
    """
    decision = removal_decision(store, costs, quality)
    c, p, s, w = store.cod_orders / 30, store.prepaid_orders / 30, store.switch, reference_weeks
    one_day_error = math.sqrt(p * (1 + 1 / w) + s * c + s ** 2 * c / w) / c
    days = None
    if decision["break_even"] is not None and decision["break_even"] != s:
        days = math.ceil(((1.96 + 0.84) * one_day_error / abs(s - decision["break_even"])) ** 2)
    return {"days": days, "profit_change_per_day": c * (s * decision["prepaid"] * quality - decision["cod"])}


def shutdown_profit(impact, switching: dict, store: Store, costs: Costs = Costs()) -> dict:
    """Sales and contribution change during the shutdown, as a share of what was expected.

    Contribution uses the average profit per order, not the final result of each shutdown order.
    """
    cod, prepaid = contribution(store.cod, costs, True), contribution(store.prepaid, costs, False)
    lost = switching["lost_cod"]
    others = impact["expected_orders"].sum() - lost
    expected = lost * cod + others * prepaid
    total = impact.sum()
    result = {"orders": total["orders_gap"] / total["expected_orders"],
              "sales": total["value_gap"] / total["expected_value"]}
    for name, key in (("profit", "rate"), ("profit_low", "low"), ("profit_high", "high")):
        result[name] = lost * (switching[key] * prepaid - cod) / expected
    return result
