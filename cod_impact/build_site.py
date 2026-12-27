"""Write docs/data.js, the aggregated numbers behind the public web page.

Run after any change to the data or the analysis: python -m cod_impact.build_site
"""
from __future__ import annotations

import json
from dataclasses import asdict

import numpy as np
import pandas as pd

from .analytics import (failure_risk, hourly_orders, load_orders, outcome_rates, segment_failure,
                        shutdown_impact, switching_rate)
from .call_test import measured
from .calls import calls_report
from .config import ORDERS_CSV, ROOT, Costs, StudyWindow
from .policy import shutdown_profit
from .profit import store_from_orders

DATA_JS = ROOT / "docs" / "data.js"
PREFIX = "const DATA = "


def _round(values: dict) -> dict:
    return {k: round(float(v), 6) for k, v in values.items()}


def _tidy(value):
    """Plain numbers, rounded, so the file is small and does not change with the computer."""
    if isinstance(value, dict):
        return {k: _tidy(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_tidy(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    return round(float(value), 6) if isinstance(value, (float, np.floating)) else value


def value_shape(df: pd.DataFrame) -> list[float]:
    """How COD order values are spread: 200 evenly spaced quantiles divided by their average."""
    values = df.loc[df["is_cod"] & ~df["during_shutdown"], "order_value"]
    points = values.quantile((np.arange(200) + 0.5) / 200)
    return (points / points.mean()).round(4).tolist()


def page_data() -> dict:
    window = StudyWindow()
    df = load_orders(ORDERS_CSV, window)
    three_days = pd.Timedelta(days=3)
    hourly = hourly_orders(df, window).loc[window.stop - three_days: window.resume + three_days]
    impact, switching = shutdown_impact(df, window), switching_rate(df, window)
    store = store_from_orders(df, switching)
    final_cod = df[df["is_cod"] & ~df["during_shutdown"] & df["status"].ne("Pending")]
    cities = final_cod.groupby("city")["status"].agg(orders="size", returned=lambda s: s.eq("Returned").mean())
    summary = {k: _round(v) if isinstance(v, dict) else round(float(v), 6) for k, v in asdict(store).items()}
    return {
        "costs": asdict(Costs()),
        "scenario": asdict(measured()),
        "store": summary,
        "valueShape": value_shape(df),
        "window": {"stop": window.stop.isoformat(), "resume": window.resume.isoformat()},
        "shutdown": _round(shutdown_profit(impact, switching, store)),
        "risk": _round(failure_risk(df)),
        "hourly": {"start": hourly.index[0].isoformat(), "cod": hourly["COD"].tolist(),
                   "prepaid": hourly["Prepaid"].tolist()},
        "impact": [{"method": m, **_round(row)} for m, row in impact.to_dict("index").items()],
        "outcomes": [{"method": m, **_round(row)} for m, row in outcome_rates(df).to_dict("index").items()],
        "cities": [{"name": c, "orders": int(r["orders"]), "returned": round(r["returned"], 6)}
                   for c, r in cities.to_dict("index").items()],
        "segments": {by: [{"name": r[by], "group": r["group"], "orders": int(r["orders"]),
                           "rate": round(r["failure_rate"], 6)}
                          for r in segment_failure(df, by).to_dict("records")] for by in ("city", "courier")},
        "calls": _tidy(calls_report(store.cod_orders)),
    }


if __name__ == "__main__":
    DATA_JS.write_text(PREFIX + json.dumps(page_data(), separators=(",", ":")) + ";\n",
                       encoding="utf-8", newline="\n")
    print(f"Wrote {DATA_JS}")
