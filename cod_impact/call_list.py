"""Make the list of today's COD orders to call before shipping, the riskiest first.

Run: python -m cod_impact.call_list [new_orders.csv]        writes call_list.csv
"""
from __future__ import annotations

import sys

import pandas as pd

from .call_test import measured
from .config import CALL_TEST_CSV, NEW_CSV, ROOT
from .risk import FEATURES, call_from, load_cod, score, train

# Columns that say one thing together get one reason.
REASONS = {"address": ["address_missing"], "night": ["night"], "value": ["order_value"], "history": ["no_history", "past_delivered", "past_returned"]}


def _words(reason, row) -> str:
    if reason == "history":
        return "no earlier result" if row["no_history"] else "returned before" if row["past_returned"] else "few accepted orders"
    return {"address": "incomplete address", "night": "ordered at night", "value": "high order value"}.get(reason) or row[reason]


def reasons(model, rows: pd.DataFrame) -> pd.Series:
    """The two facts that raise the chance of each order most, against the average order."""
    columns, regression = model[0], model[-1]
    values = columns.transform(rows[FEATURES])
    values = pd.DataFrame(values.toarray() if hasattr(values, "toarray") else values, index=rows.index,
                          columns=[name.split("__")[1] for name in columns.get_feature_names_out()])
    push = (values - model.average) * regression.coef_[0]
    parts = REASONS | {text: [name for name in push if name.startswith(f"{text}_")] for text in ("city", "source")}
    push = pd.DataFrame({reason: push[names].sum(axis=1) for reason, names in parts.items()})
    return push.apply(lambda row: ", ".join(_words(reason, rows.loc[row.name]) for reason in row[row > 0.05].nlargest(2).index), axis=1)


def make_list(orders: pd.DataFrame, new: pd.DataFrame, called=()) -> pd.DataFrame:
    """called: earlier orders that got a call. The call changed their result, so the model must not learn from them."""
    model = train(orders[~orders["order_id"].isin(called)], new["order_time"].min().normalize())
    rows = score(model, orders, new)
    rows = rows[rows["chance"] > call_from(scenario=measured())].sort_values("chance", ascending=False)
    rows["why"] = reasons(model, rows)
    return rows[["order_id", "city", "order_value", "chance", "why"]].round({"chance": 2})


def todays_list(path=NEW_CSV) -> tuple[pd.DataFrame, pd.DataFrame]:
    new, test = load_cod(path), pd.read_csv(CALL_TEST_CSV)
    return new, make_list(load_cod(), new, test.loc[test["called"].eq(1), "order_id"])


if __name__ == "__main__":
    new_orders, calls = todays_list(*sys.argv[1:2])
    calls.to_csv(ROOT / "call_list.csv", index=False, lineterminator="\n")
    print(f"Call {len(calls)} of {len(new_orders)} new COD orders. The list is in call_list.csv\n")
    print(calls.head(8).to_string(index=False))
