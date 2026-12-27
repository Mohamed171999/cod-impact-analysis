"""Which way of choosing the calls earns the most? The numbers behind sections 7 to 9 of the page.

The model learns from the training months, two more months make every choice, and the study window is used once, for
the result. The money uses the share of returns that the call test measured.

Run: python -m cod_impact.calls
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from .call_list import todays_list
from .call_test import measured, plan, result
from .config import CALL_TEST, CALL_TEST_CSV, CHOOSE, TODAY, TRAIN, Costs, StudyWindow
from .policy import Scenario, call_from
from .risk import FEATURES, RULES, between, features, load_cod, models, saving, study_orders
from .study import study


def _with_range(values: np.ndarray, monthly: float) -> dict:
    """SAR each month, with the 95% range that comes from chance in the orders."""
    error = 1.96 * values.std(ddof=1) / len(values) ** 0.5
    return {key: float(monthly * (values.mean() + z * error)) for key, z in (("value", 0), ("low", -1), ("high", 1))}


def _leaked_auc(orders: pd.DataFrame, table: pd.DataFrame) -> float:
    """The usual mistake: a return rate for each customer that includes the order we want to predict."""
    rate = orders["status"].eq("Returned").groupby(orders["customer_id"]).mean()
    return roc_auc_score(table["returned"], table["order_id"].map(orders.set_index("order_id")["customer_id"].map(rate)))


def _effects(model, table: pd.DataFrame) -> list[dict]:
    """The chance for an ordinary order, and what one changed fact does to it."""
    ordinary = {"city": "Riyadh", "source": "Meta", "address_missing": 0, "night": 0, "no_history": 0,
                "past_delivered": 1, "past_returned": 0, "order_value": table["order_value"].median()}
    changed = {"Ordinary order": {}, "Incomplete address": {"address_missing": 1},
               "Returned the only earlier order": {"past_delivered": 0, "past_returned": 1},
               "No earlier result": {"no_history": 1, "past_delivered": 0}, "Sent to Abha": {"city": "Abha"}, "Ordered at night": {"night": 1},
               "Came from TikTok": {"source": "TikTok"}, "Costs twice as much": {"order_value": 2 * ordinary["order_value"]},
               "Came from a CRM message": {"source": "CRM"}}
    rows = pd.DataFrame([ordinary | change for change in changed.values()])
    return [{"name": name, "chance": chance} for name, chance in zip(changed, model.predict_proba(rows[FEATURES])[:, 1])]


def calls_report(monthly: float, costs: Costs = Costs()) -> dict:
    """monthly: COD orders in a month, the same number as in the policy comparison."""
    orders = load_cod()
    table = features(orders)
    train, choose, tested = between(table, TRAIN), between(table, CHOOSE), study_orders(table)
    planned, scenario = Scenario(), measured()

    # Everything is chosen before the study window is used. Trees must be clearly better (2%), because they are harder to explain.
    trained = {name: model.fit(train[FEATURES], train["returned"]) for name, model in models().items()}
    early = {name: model.predict_proba(choose[FEATURES])[:, 1] for name, model in trained.items()}
    tried = [{"name": name, "auc": roc_auc_score(choose["returned"], chance),
              "saving": monthly * saving(choose["returned"], chance > call_from()).mean()} for name, chance in early.items()]
    simple, trees = tried
    chosen = trees["name"] if trees["saving"] > 1.02 * simple["saving"] else simple["name"]
    chance = trained[chosen].predict_proba(tested[FEATURES])[:, 1].round(4)
    returned = tested["returned"].to_numpy()

    def ways(s: Scenario) -> dict:
        rule = max(RULES, key=lambda name: saving(choose["returned"], RULES[name](choose), costs, s).sum())
        return {"Call everyone": np.ones(len(tested), bool), rule: RULES[rule](tested).to_numpy(), "Model": chance > call_from(costs, s)}

    def month(called, s: Scenario) -> float:
        return float(monthly * saving(returned, called, costs, s).mean())

    called = ways(scenario)
    money = {name: saving(returned, who, costs, scenario) for name, who in called.items()}
    everyone, rule, model = money.values()
    test = result(pd.read_csv(CALL_TEST_CSV), costs)
    ends = {key: replace(scenario, returns_prevented=test["stopped"][key]) for key in ("low", "high")}
    sure = call_from(costs, ends["low"])  # above this chance a call pays even at the low end of the measured range
    shares = sorted({0.15, 0.20, scenario.returns_prevented, 0.25, planned.returns_prevented})
    by_effect = []
    for share in shares:
        s = replace(scenario, returns_prevented=share)
        by_effect.append({"share": share, "from": call_from(costs, s)}
                         | {key: month(who, s) for key, who in zip(("everyone", "rule", "model"), ways(s).values())})

    groups = pd.DataFrame({"chance": chance, "returned": returned})
    groups = groups.groupby(pd.qcut(groups["chance"].rank(method="first"), 10, labels=False)).mean()
    new, calls = todays_list()
    risky = choose[early["Logistic regression"] > call_from()]
    day = lambda period: [str(d.date()) for d in period]
    return {
        "monthly": monthly, "chosen": chosen, "tried": tried,
        "planned": {"share": planned.returns_prevented, "from": call_from()}, "from": call_from(costs, scenario),
        "periods": {"train": day(TRAIN), "choose": day(CHOOSE), "study": day((StudyWindow.start, StudyWindow.end)), "test": day(CALL_TEST)},
        "orders": {"train": len(train), "choose": len(choose), "study": len(tested)},
        "auc": roc_auc_score(returned, chance), "leaked_auc": _leaked_auc(orders, tested), "return_rate": returned.mean(),
        "ways": [{"name": name, "calls": monthly * who.mean(), "caught": returned[who].sum() / returned.sum(),
                  "rate": returned[who].mean()} | _with_range(money[name], monthly) for name, who in called.items()],
        "against_everyone": _with_range(model - everyone, monthly), "against_rule": _with_range(model - rule, monthly),
        "at_range": {key: month(called["Model"], s) for key, s in ends.items()},
        "sure": {"from": sure, "calls": monthly * (chance > sure).mean(), "value": month(chance > sure, scenario),
                 "low": month(chance > sure, ends["low"]), "high": month(chance > sure, ends["high"])},
        "by_effect": by_effect, "groups": groups.to_dict("records"), "effects": _effects(trained[chosen], train), "study": study(table),
        "test": test, "test_plan": plan(risky, (CHOOSE[1] - CHOOSE[0]).days, costs),
        "list": {"day": str(TODAY.date()), "new": len(new), "calls": len(calls), "rows": calls.head(8).to_dict("records")},
        # The tested orders for the policy comparison: chance of a return, and whether the order came back.
        "risks": [[float(c), int(r)] for c, r in zip(chance, returned)],
    }


if __name__ == "__main__":
    import json

    report = calls_report(4400)
    print(json.dumps({k: v for k, v in report.items() if k not in ("risks", "study")}, default=lambda x: round(float(x), 3), indent=1))
