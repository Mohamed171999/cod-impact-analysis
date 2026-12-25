"""Write docs/data.js, the aggregated numbers behind the public web page.

Run after any change to the data or the analysis: python -m cod_impact.build_site
"""
from __future__ import annotations

import json
from dataclasses import asdict

import pandas as pd

from .analytics import (failure_risk, hourly_orders, load_orders, outcome_rates, segment_failure,
                        shutdown_impact, switching_rate)
from .config import ROOT, SAMPLE_CSV, Costs, StudyWindow

DATA_JS = ROOT / "docs" / "data.js"
PREFIX = "const DATA = "


def _totals(orders: pd.DataFrame) -> dict:
    count = orders["status"].value_counts()
    return {"delivered": int(count.get("Delivered", 0)), "returned": int(count.get("Returned", 0)),
            "cancelled": int(count.get("Cancelled", 0)),
            "deliveredValue": round(float(orders.loc[orders["status"].eq("Delivered"), "order_value"].sum()), 2)}


def _round(values: dict) -> dict:
    return {k: round(float(v), 6) for k, v in values.items()}


def page_data() -> dict:
    window = StudyWindow()
    df = load_orders(SAMPLE_CSV, window)
    normal = df[~df["during_shutdown"]]
    margin_days = pd.Timedelta(days=3)
    hourly = hourly_orders(df, window).loc[window.stop - margin_days: window.resume + margin_days]
    impact = shutdown_impact(df, window)
    rates = outcome_rates(df)
    return {
        "costs": asdict(Costs()),
        "window": {"stop": window.stop.isoformat(), "resume": window.resume.isoformat()},
        "orders": len(df),
        "cod": _totals(normal[normal["is_cod"]]),
        "prepaid": _totals(normal[~normal["is_cod"]]),
        "switching": _round(switching_rate(df, window)),
        "risk": _round(failure_risk(df)),
        "hourly": {"start": hourly.index[0].isoformat(), "cod": hourly["COD"].tolist(),
                   "prepaid": hourly["Prepaid"].tolist()},
        "impact": [{"method": m, **_round(row)} for m, row in impact.to_dict("index").items()],
        "outcomes": [{"method": m, **_round(row)} for m, row in rates.to_dict("index").items()],
        "segments": {by: [{"name": r[by], "group": r["group"], "orders": int(r["orders"]),
                           "rate": round(r["failure_rate"], 6)}
                          for r in segment_failure(df, by).to_dict("records")] for by in ("city", "courier")},
    }


if __name__ == "__main__":
    DATA_JS.write_text(PREFIX + json.dumps(page_data(), separators=(",", ":")) + ";\n",
                       encoding="utf-8", newline="\n")
    print(f"Wrote {DATA_JS}")
