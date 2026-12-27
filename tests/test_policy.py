"""Policy formulas against hand calculations, brute force and the order file."""
from dataclasses import replace

import numpy as np
import pytest

from cod_impact.analytics import load_orders, switching_rate
from cod_impact.config import ORDERS_CSV, Costs
from cod_impact.policy import Scenario, compare_policies, plan_test, policy_limits, removal_decision
from cod_impact.profit import Group, Store, contribution, order_contribution, store_from_orders

# COD: half delivered (+60), half returned (-40) = 10 per order. Prepaid: always delivered = 65.
SIMPLE = Store(Group(0.5, 0.0, 200), Group(0.0, 0.0, 200), 100, 300, 0.1, 0.0, 0.2)
FLAT = np.array([0.4, 1.6])  # half the COD orders are worth 80, half 320
# Ten tested orders, half returned, as in SIMPLE. Five have a chance of 0.8 (four came back) and five 0.2 (one came back).
RISKS = [[0.8, 1]] * 4 + [[0.8, 0]] + [[0.2, 1]] + [[0.2, 0]] * 4


def test_store_summary_matches_order_level_profit():
    df = load_orders(ORDERS_CSV)
    store = store_from_orders(df, switching_rate(df, n_boot=10))
    normal = df[~df["during_shutdown"]]
    mean = order_contribution(normal).groupby(normal["is_cod"]).mean()
    assert contribution(store.cod, Costs(), True) == pytest.approx(mean[True])
    assert contribution(store.prepaid, Costs(), False) == pytest.approx(mean[False])


@pytest.mark.parametrize("low, high, expected", [
    (0.0, 0.1, "Keep COD"), (0.2, 0.9, "Remove COD"), (0.1, 0.9, "Not enough evidence")])
def test_decision_needs_the_whole_interval(low, high, expected):
    result = removal_decision(replace(SIMPLE, switch_low=low, switch_high=high))
    assert result["break_even"] == pytest.approx(10 / 65)
    assert result["decision"] == expected


def test_policies_by_hand():
    changes = compare_policies(SIMPLE, FLAT, RISKS, scenario=Scenario(10, 0.2, 100, 4, 0.5))
    assert changes["remove"]["rate"] == pytest.approx(100 * (6.5 - 10))
    # 80 stay and pay 10 on the half that is delivered; 20 leave, of whom 10% switch
    assert changes["fee"]["rate"] == pytest.approx(80 * 5 + 20 * (6.5 - 10))
    # 50 small orders: COD earns 0.5 * 6 - 20 = -17, prepaid 14; 10% switch
    assert changes["min_value"]["rate"] == pytest.approx(50 * (1.4 + 17))
    # 25 returns stopped, each saves 40 shipping and costs 3, minus 100 calls of 4
    assert changes["call"]["rate"] == pytest.approx(25 * 37 - 400)
    # A call pays above 4 / (0.5 * 37) = 22%: 50 calls reach 40 returns and stop 20
    assert changes["risky_call"]["rate"] == pytest.approx(20 * 37 - 200)


def test_each_limit_is_where_the_policy_change_is_zero():
    store = replace(SIMPLE, cod=Group(0.22, 0.07, 260), prepaid=Group(0.02, 0.025, 250), switch=0.35)
    base = Scenario()
    limits = policy_limits(store, RISKS, scenario=base)
    change = lambda key, st=store, **new: compare_policies(st, [1.0], RISKS, scenario=replace(base, **new))[key]["rate"]
    assert change("fee", leave_share=limits["max_leave"]["rate"]) == pytest.approx(0, abs=1e-6)
    assert change("call", call_cost=limits["max_call_cost"]) == pytest.approx(0, abs=1e-6)
    at_limit = replace(store, cod=replace(store.cod, returned=limits["max_return_share"]["rate"]))
    assert change("remove", at_limit) == pytest.approx(0, abs=1e-6)
    value = limits["min_order_value"]["rate"]
    assert contribution(store.cod, Costs(), True, value) == pytest.approx(
        store.switch * contribution(store.prepaid, Costs(), False, value))


def test_risky_calls_lose_money_below_the_limit():
    limit = policy_limits(SIMPLE, RISKS)["min_prevented"]
    # The line is 18%, so all 100 orders get a call of 2 SAR. They reach 50 returns, and each stopped one saves 37
    assert limit == pytest.approx(100 * 2 / (50 * 37))


def test_test_length_grows_near_break_even():
    far, near = plan_test(SIMPLE), plan_test(replace(SIMPLE, switch=0.14))
    assert near["days"] > far["days"]
    assert far["profit_change_per_day"] == pytest.approx(100 / 30 * (6.5 - 10))
