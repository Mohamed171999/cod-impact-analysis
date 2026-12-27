"""The history, the predictions, the call test and the call list, checked in a second way."""
import numpy as np
import pandas as pd
import pytest

from cod_impact.call_list import make_list, todays_list
from cod_impact.call_test import measured, plan, result, run_test
from cod_impact.config import CALL_TEST, CALL_TEST_CSV, CHOOSE, COD, NEW_CSV, TRAIN, Costs, StudyWindow
from cod_impact.policy import Scenario, call_from
from cod_impact.risk import FEATURES, between, features, load_cod, models, saving, study_orders
from cod_impact.sample_data import COD_COLUMNS, TRUE_CALL_EFFECT, whole_store
from cod_impact.study import better, study


@pytest.fixture(scope="module")
def orders():
    return load_cod()


@pytest.fixture(scope="module")
def table(orders):
    return features(orders)


@pytest.fixture(scope="module")
def truth():
    everything = whole_store()
    return everything[everything["payment_method"].eq(COD)]


def order(number, time, status, result_time, customer="C1"):
    return {"order_id": number, "customer_id": customer, "order_time": time, "city": "Riyadh", "source": "Meta",
            "order_value": 100.0, "address_complete": 1, "status": status, "result_time": result_time}


def test_history_uses_only_known_results():
    rows = features(pd.DataFrame([
        order("A", "2026-01-01 10:00:00", "Returned", "2026-01-10 10:00:00"),
        order("B", "2026-01-05 10:00:00", "Delivered", "2026-01-08 10:00:00"),  # A is still on its way
        order("C", "2026-01-09 10:00:00", "Cancelled", "2026-01-09 20:00:00"),  # only B is known
        order("D", "2026-02-01 10:00:00", None, None),                          # A and B. C never reached the customer
        order("E", "2026-02-01 10:00:00", "Delivered", "2026-02-03 10:00:00", "C2"),
    ])).set_index("order_id")
    assert rows[["no_history", "past_delivered", "past_returned"]].T.to_dict("list") == {
        "A": [1, 0, 0], "B": [1, 0, 0], "C": [0, 1, 0], "D": [0, 1, 1], "E": [1, 0, 0]}


def test_history_matches_a_second_calculation(orders, table):
    by_customer, known = dict(list(orders.groupby("customer_id"))), table.set_index("order_id")
    for row in orders.sample(300, random_state=1).itertuples():
        theirs = by_customer[row.customer_id]
        past = theirs[pd.to_datetime(theirs["result_time"]) < row.order_time]["status"].value_counts()
        assert known.at[row.order_id, "past_delivered"] == past.get("Delivered", 0)
        assert known.at[row.order_id, "past_returned"] == past.get("Returned", 0)


def test_money_by_hand():
    # Ten calls cost 20 SAR. Two of the orders would come back, and a call stops 30% of returns: 2 x 0.3 x 37 = 22.2.
    assert saving([1, 1] + [0] * 8, [True] * 10).sum() == pytest.approx(2.2)
    assert saving([1, 0], [False, False]).sum() == 0
    # At the limit a call saves exactly its cost: 18.02% x 0.3 x 37 = 2.
    assert call_from() * 0.3 * 37 == pytest.approx(2)


def test_better_by_hand():
    # Errors were 0.25 each and are now 0.01: the error falls by 96%, and all orders agree, so the range is one point.
    assert better([1, 0], np.array([0.5, 0.5]), np.array([0.9, 0.1])) == pytest.approx({"fall": 0.96, "low": 0.96, "high": 0.96})


def test_facts_come_from_the_study(table):
    # The study gets no order of the shutdown window here, and its answer is the list that the model uses.
    found = study(table[table["order_time"] < CHOOSE[1]])
    assert sorted(found["kept"]) == sorted(FEATURES)
    assert {step["name"] for step in found["steps"]} == {a["name"] for a in found["answers"] if a["yes"]}


def test_model_finds_the_true_risk(table, truth):
    """The generator knows the true chance of each order. The model saw only the results."""
    train, tested = between(table, TRAIN), study_orders(table)
    chance = models()["Logistic regression"].fit(train[FEATURES], train["returned"]).predict_proba(tested[FEATURES])[:, 1]
    true = tested["order_id"].map(truth.set_index("order_id")["return_chance"])
    groups = pd.DataFrame({"chance": chance, "true": true.to_numpy()}).groupby(pd.qcut(chance, 10, labels=False)).mean()
    assert (groups["chance"] - groups["true"]).abs().max() < 0.025


def test_call_test_by_hand():
    # 100 waiting orders and 40 returns, 100 called and 20 returns: the call stopped half, and each call earns 0.5 x 0.4 x 37 - 2.
    rows = [(0, "Returned")] * 40 + [(0, "Delivered")] * 60 + [(1, "Returned")] * 20 + [(1, "Cancelled")] * 80 + [(1, "Pending")] * 9
    test = pd.DataFrame(rows, columns=["called", "status"]).assign(order_time="2026-09-01 10:00:00")
    found = result(test)
    assert found["stopped"]["value"] == pytest.approx(0.5)
    assert found["stopped"]["low"] < 0.5 < found["stopped"]["high"]
    assert found["each_call"]["value"] == pytest.approx(5.4)
    assert found["needed"] == pytest.approx(2 / (0.4 * 37))


def test_call_test_finds_the_true_effect():
    test = pd.read_csv(CALL_TEST_CSV)
    found = result(test)["stopped"]
    assert found["low"] < TRUE_CALL_EFFECT < found["high"]
    assert measured().returns_prevented == round(found["value"], 3)
    # Chance decided the call, so the two halves had the same risk before it. All were above the planned line.
    risk = test.groupby("called")["chance"].mean()
    assert risk[0] == pytest.approx(risk[1], abs=0.01) and test["chance"].min() >= round(call_from(), 4)


def test_planned_length_finds_the_assumed_effect():
    """Simulated tests of the planned size must separate the assumption from the needed effect about 8 times in 10."""
    p, half = 0.27, plan(pd.DataFrame({"returned": [1] * 27 + [0] * 73}), 1)["half"]
    rng, clear = np.random.default_rng(3), 0
    stop = Scenario().returns_prevented
    for _ in range(300):
        returned = np.concatenate([rng.random(half) < p, rng.random(half) < p * (1 - stop)])
        test = pd.DataFrame({"called": np.repeat([0, 1], half), "status": np.where(returned, "Returned", "Delivered"), "order_time": "2026-09-01"})
        found = result(test)
        clear += found["stopped"]["low"] > 2 / (p * Costs().stopped_return)
    assert 0.7 < clear / 300 < 0.9


def test_only_called_orders_change(truth):
    cod = truth[COD_COLUMNS]
    past, two_days = cod[cod["order_time"] < CALL_TEST[0]], cod["order_time"].between(CALL_TEST[0], CALL_TEST[0] + pd.Timedelta(days=2), inclusive="left")
    test, played = run_test(past, cod[two_days], effect=1.0)
    before, called = cod[two_days].set_index("order_id")["status"], test.loc[test["called"].eq(1), "order_id"]
    after = played.set_index("order_id")["status"]
    assert not after[called].eq("Returned").any()  # a perfect call stops every return
    assert after.drop(called).equals(before.drop(called))


def test_call_list(orders):
    new, calls = todays_list()
    assert "status" not in new and new["order_time"].min() > orders["order_time"].max()
    assert 0 < len(calls) < len(new) and set(calls["order_id"]) <= set(new["order_id"])
    assert calls["chance"].is_monotonic_decreasing and calls["chance"].min() >= round(call_from(scenario=measured()), 2)
    assert calls["why"].str.len().gt(0).all()

    # The reason about the past must be true for each order.
    history = features(pd.concat([orders, new], ignore_index=True)).set_index("order_id").loc[calls["order_id"]]
    why = calls.set_index("order_id")["why"]
    assert (history.loc[why.str.contains("returned before"), "past_returned"] > 0).all()
    assert (history.loc[why.str.contains("no earlier result"), "no_history"] == 1).all()
    assert (history.loc[why.str.contains("few accepted"), "no_history"] == 0).all()


def test_call_list_with_unfinished_orders(orders):
    waiting = orders.copy()
    waiting.loc[waiting.index[-20000::50], ["status", "result_time"]] = None
    assert len(make_list(waiting, load_cod(NEW_CSV))) > 0
