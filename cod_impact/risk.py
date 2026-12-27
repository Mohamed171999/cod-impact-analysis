"""Which COD orders will come back? Predict it at the moment of the order, and call only when the call pays."""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
from sklearn.compose import make_column_transformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder

from .config import COD_CSV, ROOT, TRAIN, WAIT_DAYS, Costs, StudyWindow
from .policy import Scenario, call_from

# The facts that passed the steps in study.py.
TEXT = ["city", "source"]
COUNTS = ["past_delivered", "past_returned"]
FEATURES = TEXT + ["address_missing", "night", "no_history"] + COUNTS + ["order_value"]


def load_cod(path=COD_CSV) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"customer_id": str}, parse_dates=["order_time"])


def features(orders: pd.DataFrame) -> pd.DataFrame:
    """Run sql/features.sql on the orders."""
    orders = orders.assign(order_time=pd.to_datetime(orders["order_time"]).dt.strftime("%Y-%m-%d %H:%M:%S"),
                           result_time=pd.to_datetime(orders["result_time"]).dt.strftime("%Y-%m-%d %H:%M:%S"))
    with sqlite3.connect(":memory:") as database:
        orders.to_sql("orders", database, index=False)
        database.execute("CREATE INDEX by_customer ON orders (customer_id, result_time)")
        table = pd.read_sql((ROOT / "sql" / "features.sql").read_text(encoding="utf-8"), database)
    return table.assign(order_time=pd.to_datetime(table["order_time"]))


def between(table: pd.DataFrame, period) -> pd.DataFrame:
    """Orders of a period that have a final result."""
    start, end = period
    return table[(table["order_time"] >= start) & (table["order_time"] < end) & table["status"].isin(["Delivered", "Returned", "Cancelled"])]


def study_orders(table: pd.DataFrame, window: StudyWindow = StudyWindow()) -> pd.DataFrame:
    """The COD orders that also describe the store in the policy comparison."""
    return between(table, (window.start, window.end))


def models(facts=None) -> dict:
    """A simple model and a complex one. The simple one gives each fact a fixed weight."""
    facts = FEATURES if facts is None else facts
    text = [name for name in facts if name in TEXT]
    numbers = [name for name in facts if name in COUNTS + ["order_value"]]
    columns = make_column_transformer(
        (OneHotEncoder(handle_unknown="ignore"), text),
        (FunctionTransformer(np.log1p, feature_names_out="one-to-one"), numbers), remainder="passthrough")
    trees = make_column_transformer((OneHotEncoder(handle_unknown="ignore", sparse_output=False), text), remainder="passthrough")
    return {"Logistic regression": make_pipeline(columns, LogisticRegression(max_iter=2000)),
            "Gradient boosting": make_pipeline(trees, HistGradientBoostingClassifier(
                learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, max_iter=150, random_state=0))}


def train(orders: pd.DataFrame, today: pd.Timestamp):
    """The model that the store has on a given day.

    Orders of the last two weeks are left out: the finished ones are nearly all deliveries, so returns would look rare.
    """
    table = features(orders)
    past = between(table, (TRAIN[0], today - pd.Timedelta(days=WAIT_DAYS)))
    model = models()["Logistic regression"].fit(past[FEATURES], past["returned"].astype(int))
    model.average = np.asarray(model[0].transform(past[FEATURES]).mean(axis=0)).ravel()
    return model


def score(model, orders: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """The new orders with their chance of a return. Only the earlier orders of the same customers matter."""
    past = orders[orders["customer_id"].isin(new["customer_id"])]
    both = pd.concat([past, new.reindex(columns=orders.columns).astype({"status": object})], ignore_index=True)
    rows = features(both)
    rows = rows[rows["order_id"].isin(new["order_id"])]
    return rows.assign(chance=model.predict_proba(rows[FEATURES])[:, 1])


def saving(returned, called, costs: Costs = Costs(), scenario: Scenario = Scenario()) -> np.ndarray:
    """SAR saved on each order: a call always costs, and it saves only on orders that would come back."""
    return np.asarray(called) * (np.asarray(returned) * scenario.returns_prevented * costs.stopped_return - scenario.call_cost)


# Rules a manager could use without a model.
RULES = {
    "Returned an order before": lambda t: t["past_returned"] > 0,
    "Address is incomplete": lambda t: t["address_missing"] == 1,
    "Returned before, or incomplete address": lambda t: (t["past_returned"] > 0) | (t["address_missing"] == 1),
    "No history, or returned before": lambda t: (t["no_history"] == 1) | (t["past_returned"] > 0),
    "No history, returned before, or incomplete address":
        lambda t: (t["no_history"] == 1) | (t["past_returned"] > 0) | (t["address_missing"] == 1),
    "Order above 300 SAR": lambda t: t["order_value"] > 300,
}

__all__ = ["FEATURES", "RULES", "between", "call_from", "features", "load_cod", "models", "saving", "score", "study_orders", "train"]
