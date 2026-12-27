"""Generate one synthetic store with KNOWN answers.

Nothing here is copied from, or fitted to, a real company. The switching rate, the chance that each COD order
comes back and the effect of a call are inputs, so the tests can check that the analysis recovers them.

Run: python -m cod_impact.sample_data
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import (CALL_TEST, CALL_TEST_CSV, COD, COD_CSV, HISTORY_START, NEW_CSV, ORDERS_CSV, PREPAID_METHODS,
                     REQUIRED_COLUMNS, TODAY, StudyWindow)

TRUE_SWITCH_RATE = 0.35     # share of blocked COD customers who pay another way instead
TRUE_CALL_EFFECT = 0.27     # share of returns that a confirmation call stops
ORDERS_PER_DAY = 500
COD_SHARE = 0.30
PREPAID_MIX = (0.50, 0.31, 0.19)
WEEKDAY_FACTOR = np.array([0.95, 0.94, 0.96, 1.06, 1.10, 1.02, 0.97])  # Monday first
HOUR_PROFILE = np.array([5, 3, 2, 1, 1, 1, 2, 3, 4, 5, 6, 6, 6, 6, 6, 6, 7, 7, 8, 9, 10, 10, 9, 7], float)
COURIERS = ("Courier A", "Courier B", "Courier C")
CANCEL_RATE = {"cod": 0.07, "prepaid": 0.025}
PENDING_RATE = 0.005
PREPAID_RETURN = 0.02
# Share of the orders, and what the city or the source adds to the risk of a COD return.
CITIES = {"Riyadh": (0.40, 0.0), "Jeddah": (0.25, 0.0), "Dammam": (0.15, 0.1), "Medina": (0.12, 0.3), "Abha": (0.08, 0.6)}
SOURCES = {"Snapchat": (0.27, 0.15), "TikTok": (0.23, 0.45), "Google Ads": (0.18, -0.15), "Meta": (0.14, 0.15),
           "Organic Search": (0.12, -0.3), "CRM": (0.06, -0.5)}
REPEAT = 0.45               # share of COD orders from customers who ordered before

COD_COLUMNS = ["order_id", "customer_id", "order_time", "city", "source", "order_value", "address_complete", "status", "result_time"]


def _pick(rng, table: dict, n: int) -> np.ndarray:
    return rng.choice(list(table), n, p=[share for share, _ in table.values()])


def _customers(rng, n: int):
    """Each order is from a new customer, or from one who ordered before."""
    customer, first, repeats, picks = np.empty(n, int), np.zeros(n, bool), rng.random(n) < REPEAT, rng.random(n)
    count = 0
    for i in range(n):
        if count and repeats[i]:
            customer[i] = int(picks[i] * count)
        else:
            customer[i], first[i], count = count, True, count + 1
    return customer, first


def _return_chance(orders: pd.DataFrame, habit, first) -> np.ndarray:
    """The true chance that a COD order comes back. The habit of a customer is hidden: only earlier orders hint at it."""
    score = (-1.98 + habit
             + orders["city"].map({name: add for name, (_, add) in CITIES.items()})
             + orders["source"].map({name: add for name, (_, add) in SOURCES.items()})
             + 0.6 * np.log(orders["order_value"] / 220)
             + 0.9 * (orders["address_complete"] == 0)
             + 0.35 * (orders["order_time"].dt.hour < 6)
             + 0.35 * first)
    return (1 / (1 + np.exp(-score))).to_numpy()


def generate_orders(seed: int = 42, switch_rate: float = TRUE_SWITCH_RATE, window: StudyWindow = StudyWindow(),
                    start: pd.Timestamp | None = None, end: pd.Timestamp | None = None) -> pd.DataFrame:
    """All orders from start to end, the study window by default. return_chance is the hidden truth."""
    rng = np.random.default_rng(seed)
    hours = pd.date_range(start or window.start, end or window.end, freq="h", inclusive="left")
    expected = ORDERS_PER_DAY * WEEKDAY_FACTOR[hours.dayofweek] * (HOUR_PROFILE / HOUR_PROFILE.sum())[hours.hour]
    slot = np.repeat(hours.to_numpy(), rng.poisson(expected))
    n = len(slot)
    time = pd.DatetimeIndex(np.sort(slot + rng.integers(0, 3600, n).astype("timedelta64[s]")))

    wants_cod = rng.random(n) < COD_SHARE
    blocked = wants_cod & (time >= window.stop) & (time < window.resume)
    switches = blocked & (rng.random(n) < switch_rate)
    is_cod = wants_cod & ~blocked
    customer, first = _customers(rng, wants_cod.sum())
    home, habit = _pick(rng, CITIES, customer.max() + 1), rng.normal(0, 1.0, customer.max() + 1)

    city = _pick(rng, CITIES, n)
    city[wants_cod] = home[customer]
    names = np.full(n, None, dtype=object)
    names[wants_cod] = [f"C{c + 1:05d}" for c in customer]
    orders = pd.DataFrame({
        "customer_id": names,
        "order_time": time,
        "payment_method": np.where(is_cod, COD, rng.choice(PREPAID_METHODS, n, p=PREPAID_MIX)),
        "order_value": np.round(rng.lognormal(np.log(np.where(wants_cod, 220, 240)), 0.45), 2),
        "city": city,
        "source": _pick(rng, SOURCES, n),
        "courier": rng.choice(COURIERS, n, p=(0.5, 0.3, 0.2)),
        "address_complete": (rng.random(n) > 0.14).astype(int),
    })
    chance = np.full(n, PREPAID_RETURN)
    chance[wants_cod] = _return_chance(orders[wants_cod], habit[customer], first)
    chance = np.where(is_cod, chance, PREPAID_RETURN)
    cancel = np.where(is_cod, CANCEL_RATE["cod"], CANCEL_RATE["prepaid"])
    draw = rng.random(n)
    orders["status"] = np.select([draw < cancel, draw < cancel + PENDING_RATE, draw < cancel + PENDING_RATE + (1 - cancel - PENDING_RATE) * chance],
                                 ["Cancelled", "Pending", "Returned"], default="Delivered")
    # The store learns the result later: within a day for a cancelled order, 2 to 5 days for a delivery, 6 to 14 for a return.
    wait = np.select([orders["status"].eq("Cancelled"), orders["status"].eq("Returned")],
                     [rng.uniform(0, 1, n), rng.uniform(6, 14, n)], default=rng.uniform(2, 5, n))
    orders["result_time"] = (orders["order_time"] + pd.to_timedelta(wait, unit="D")).dt.floor("s").where(orders["status"].ne("Pending"))
    orders["return_chance"] = (1 - cancel - PENDING_RATE) * chance
    orders = orders[~blocked | switches].reset_index(drop=True)
    orders.insert(0, "order_id", [f"S{i:06d}" for i in range(1, len(orders) + 1)])
    return orders


def whole_store(seed: int = 42) -> pd.DataFrame:
    """Every order from the first day of the history to the end of today. No calls were made here."""
    return generate_orders(seed, start=HISTORY_START, end=TODAY + pd.Timedelta(days=1))


def write_files(window: StudyWindow = StudyWindow()) -> None:
    from .call_test import run_test  # it needs the model, and the model needs the first orders

    ORDERS_CSV.parent.mkdir(exist_ok=True)
    save = {"index": False, "lineterminator": "\n"}
    orders = whole_store()
    in_window = orders["order_time"].between(window.start, window.end, inclusive="left")
    orders.loc[in_window, list(REQUIRED_COLUMNS)].to_csv(ORDERS_CSV, **save)

    cod = orders.loc[orders["payment_method"].eq(COD), COD_COLUMNS]
    time = cod["order_time"]
    test, played = run_test(cod[time < CALL_TEST[0]], cod[(time >= CALL_TEST[0]) & (time < CALL_TEST[1])])
    test.to_csv(CALL_TEST_CSV, **save)
    past = pd.concat([cod[time < CALL_TEST[0]], played, cod[(time >= CALL_TEST[1]) & (time < TODAY)]])
    past.loc[past["result_time"] >= TODAY, ["status", "result_time"]] = ["Pending", pd.NaT]  # not known yet
    past.to_csv(COD_CSV, **save)
    today = cod[time >= TODAY].drop(columns=["status", "result_time"])
    today.to_csv(NEW_CSV, **save)
    print(f"{in_window.sum():,} orders in the study window, {len(past):,} COD orders, {len(test):,} orders in the call test, {len(today)} today")


if __name__ == "__main__":
    write_files()
