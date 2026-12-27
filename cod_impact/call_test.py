"""Does the call work, and does it pay? A test in which chance decides which risky orders get a call.

plan()      how long must it run? Long enough to separate the assumed effect from the one that only pays for the calls
measured()  the scenario that the store uses after the test
run_test()  plays the test in the synthetic store, day by day
result()    compares the returns of the two halves and turns the difference into SAR

Run: python -m cod_impact.call_test
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from .config import CALL_TEST_CSV, Costs
from .policy import Scenario, call_from
from .risk import score, train


def needed_effect(returned: float, costs: Costs = Costs(), scenario: Scenario = Scenario()) -> float:
    """Share of the returns that a call must stop to pay for itself, among orders with this return rate."""
    return scenario.call_cost / (returned * costs.stopped_return)


def plan(risky: pd.DataFrame, days: float, costs: Costs = Costs(), scenario: Scenario = Scenario()) -> dict:
    """Orders and days for an 80% chance that the 95% range stays above the needed effect, if the assumption is right."""
    waiting = risky["returned"].mean()
    needed, called = needed_effect(waiting, costs, scenario), waiting * (1 - scenario.returns_prevented)
    spread = (1 - scenario.returns_prevented) ** 2 * ((1 - called) / called + (1 - waiting) / waiting)
    half = spread * (2.8 / (scenario.returns_prevented - needed)) ** 2
    return {"needed": needed, "half": int(np.ceil(half)), "days": int(np.ceil(2 * half / (len(risky) / days)))}


def run_test(orders: pd.DataFrame, coming: pd.DataFrame, effect: float | None = None, seed: int = 9):
    """Each day the model scores the new orders and a coin decides which risky ones get a call.

    Returns the risky orders, which are the test, and every order of these days with its final result.
    A stopped return is cancelled before shipping. The next days see that result, as they would in a real store.
    """
    from .sample_data import TRUE_CALL_EFFECT
    effect = TRUE_CALL_EFFECT if effect is None else effect
    rng = np.random.default_rng(seed)
    orders, coming = (frame.assign(order_time=pd.to_datetime(frame["order_time"]), result_time=pd.to_datetime(frame["result_time"]))
                      for frame in (orders, coming))
    model, days = train(orders, coming["order_time"].min().normalize()), []
    for _, today in coming.groupby(coming["order_time"].dt.normalize()):
        known = score(model, orders, today.assign(status=None, result_time=pd.NaT)).set_index("order_id")["chance"]
        today = today.assign(chance=today["order_id"].map(known))
        risky = today["chance"] > call_from()
        today["called"] = np.where(risky, rng.random(len(today)) < 0.5, False).astype(int)
        stopped = today["called"].eq(1) & today["status"].eq("Returned") & (rng.random(len(today)) < effect)
        today.loc[stopped, "status"] = "Cancelled"
        today.loc[stopped, "result_time"] = (today.loc[stopped, "order_time"] + pd.Timedelta(days=1))
        orders = pd.concat([orders, today[orders.columns]], ignore_index=True)
        days.append(today)
    played = pd.concat(days)
    risky = played[played["chance"] > call_from()]
    return risky[["order_id", "order_time", "chance", "called", "status"]].round({"chance": 4}), played[orders.columns]


def result(test: pd.DataFrame, costs: Costs = Costs(), scenario: Scenario = Scenario()) -> dict:
    final = test[test["status"].ne("Pending")]
    groups = final.assign(returned=final["status"].eq("Returned")).groupby("called")["returned"].agg(["size", "sum", "mean"])
    (n0, r0, p0), (n1, r1, p1) = groups.loc[0], groups.loc[1]
    error = np.sqrt((1 - p1) / r1 + (1 - p0) / r0)  # of the log of the ratio between the two shares
    ratio, low, high = (p1 / p0 * np.exp(z * error) for z in (0, 1.96, -1.96))
    stopped = {"value": 1 - ratio, "low": 1 - low, "high": 1 - high}
    return {"days": int(test["order_time"].pipe(pd.to_datetime).dt.normalize().nunique()),
            "waiting": {"orders": int(n0), "returned": p0}, "called": {"orders": int(n1), "returned": p1},
            "stopped": stopped,
            "each_call": {key: share * p0 * costs.stopped_return - scenario.call_cost for key, share in stopped.items()},
            "needed": needed_effect(p0, costs, scenario)}


def measured(path=CALL_TEST_CSV) -> Scenario:
    """The scenario with the share of returns that the test measured, in place of the assumption."""
    return replace(Scenario(), returns_prevented=round(result(pd.read_csv(path))["stopped"]["value"], 3))


if __name__ == "__main__":
    for name, value in result(pd.read_csv(CALL_TEST_CSV)).items():
        print(f"{name:10}", {k: round(float(v), 3) for k, v in value.items()} if isinstance(value, dict) else round(value, 3))
