"""Generate a synthetic order file with a KNOWN switching rate.

Nothing here is copied from, or fitted to, a real company. Because the true switching
rate is an input, the tests can check that the analysis recovers it.

Run: python -m cod_impact.sample_data
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import COD, PREPAID_METHODS, SAMPLE_CSV, STATUSES, StudyWindow

TRUE_SWITCH_RATE = 0.35     # share of blocked COD customers who pay another way instead
ORDERS_PER_DAY = 500
COD_SHARE = 0.30
PREPAID_MIX = (0.50, 0.31, 0.19)
WEEKDAY_FACTOR = np.array([0.95, 0.94, 0.96, 1.06, 1.10, 1.02, 0.97])  # Monday first
HOUR_PROFILE = np.array([5, 3, 2, 1, 1, 1, 2, 3, 4, 5, 6, 6, 6, 6, 6, 6, 7, 7, 8, 9, 10, 10, 9, 7], float)
CITIES = {"Riyadh": 0.40, "Jeddah": 0.25, "Dammam": 0.15, "Medina": 0.12, "Abha": 0.08}
REMOTE_RISK = {"Medina": 1.15, "Abha": 1.40}
COURIERS = ("Courier A", "Courier B", "Courier C")
RETURN_RATE = {"cod": 0.22, "prepaid": 0.02}
CANCEL_RATE = {"cod": 0.07, "prepaid": 0.025}
PENDING_RATE = 0.005


def generate_orders(seed: int = 42, switch_rate: float = TRUE_SWITCH_RATE,
                    window: StudyWindow = StudyWindow()) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    hours = pd.date_range(window.start, window.end, freq="h", inclusive="left")
    expected = (ORDERS_PER_DAY * WEEKDAY_FACTOR[hours.dayofweek]
                * (HOUR_PROFILE / HOUR_PROFILE.sum())[hours.hour])
    slot = np.repeat(hours.to_numpy(), rng.poisson(expected))
    n = len(slot)
    time = pd.DatetimeIndex(slot) + pd.to_timedelta(rng.integers(0, 3600, n), unit="s")

    wants_cod = rng.random(n) < COD_SHARE
    prepaid_choice = rng.choice(PREPAID_METHODS, n, p=PREPAID_MIX)
    blocked = wants_cod & (time >= window.stop) & (time < window.resume)
    switches = blocked & (rng.random(n) < switch_rate)
    is_cod = wants_cod & ~blocked

    city = rng.choice(list(CITIES), n, p=list(CITIES.values()))
    risk = pd.Series(city).map(REMOTE_RISK).fillna(1.0).to_numpy()
    p_return = np.where(is_cod, RETURN_RATE["cod"], RETURN_RATE["prepaid"]) * risk
    p_cancel = np.where(is_cod, CANCEL_RATE["cod"], CANCEL_RATE["prepaid"])
    draw = rng.random(n)
    status = np.select(
        [draw < p_return, draw < p_return + p_cancel, draw < p_return + p_cancel + PENDING_RATE],
        ["Returned", "Cancelled", "Pending"], default="Delivered")

    orders = pd.DataFrame({
        "order_time": time,
        "payment_method": np.where(is_cod, COD, prepaid_choice),
        "status": status,
        "order_value": np.round(rng.lognormal(np.log(np.where(wants_cod, 220, 240)), 0.45), 2),
        "city": city,
        "courier": rng.choice(COURIERS, n, p=(0.5, 0.3, 0.2)),
    })
    assert set(status) <= set(STATUSES)
    orders = orders[~blocked | switches].sort_values("order_time").reset_index(drop=True)
    orders.insert(0, "order_id", [f"S{i:06d}" for i in range(1, len(orders) + 1)])
    return orders


if __name__ == "__main__":
    SAMPLE_CSV.parent.mkdir(exist_ok=True)
    data = generate_orders()
    data.to_csv(SAMPLE_CSV, index=False)
    print(f"{len(data):,} synthetic orders written to {SAMPLE_CSV}")
