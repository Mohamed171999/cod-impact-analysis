"""Demand impact, payment substitution and order-quality statistics."""
from __future__ import annotations

import numpy as np
import pandas as pd
from statsmodels.stats.contingency_tables import Table2x2

from .config import COD, REQUIRED_COLUMNS, STATUSES, StudyWindow

HOUR = pd.Timedelta(hours=1)


def load_orders(path, window: StudyWindow = StudyWindow()) -> pd.DataFrame:
    """Read the CSV, keep only the needed columns and stop on data-quality problems."""
    df = pd.read_csv(path, dtype={"order_id": "string"})
    missing = sorted(set(REQUIRED_COLUMNS) - set(df.columns))
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")
    df = df[list(REQUIRED_COLUMNS)].copy()   # drops phones, names or anything else in the file
    df["order_time"] = pd.to_datetime(df["order_time"], errors="coerce")
    df["order_value"] = pd.to_numeric(df["order_value"], errors="coerce")
    if df[["order_id", "order_time", "payment_method", "status", "order_value"]].isna().any().any():
        raise ValueError("Empty or invalid values in a required column.")
    if df["order_id"].duplicated().any():
        raise ValueError("order_id must be unique: one row per order.")
    if not df["order_time"].between(window.start, window.end, inclusive="left").all():
        raise ValueError("Orders found outside the study window.")
    unknown = sorted(set(df["status"]) - set(STATUSES))
    if unknown:
        raise ValueError(f"Unknown statuses: {unknown}")
    df["is_cod"] = df["payment_method"].eq(COD)
    df["group"] = np.where(df["is_cod"], "COD", "Prepaid")
    df["failed"] = df["status"].isin(["Returned", "Cancelled"])
    df["during_shutdown"] = (df["order_time"] >= window.stop) & (df["order_time"] < window.resume)
    return df


def hourly_orders(df: pd.DataFrame, window: StudyWindow = StudyWindow()) -> pd.DataFrame:
    slots = pd.date_range(window.start, window.end, freq="h", inclusive="left")
    table = pd.crosstab(df["order_time"].dt.floor("h"), df["group"])
    return table.reindex(index=slots, columns=["COD", "Prepaid"], fill_value=0)


def _reference_blocks(df: pd.DataFrame, window: StudyWindow, measure: str) -> list[pd.DataFrame]:
    """One table per shutdown date: rows are normal days of the same weekday, columns are payment
    methods, values are what those days produced in the hours when COD was off."""
    slot = df["order_time"].dt.floor("h")
    methods = sorted(df["payment_method"].unique())
    all_slots = pd.date_range(window.start, window.end, freq="h", inclusive="left")
    values = df["order_value"] if measure == "value" else pd.Series(1.0, index=df.index)
    hourly = (values.groupby([slot, df["payment_method"]]).sum().unstack(fill_value=0.0)
              .reindex(index=all_slots, columns=methods, fill_value=0.0))

    first, last = window.stop.normalize(), (window.resume - pd.Timedelta(1, "ns")).normalize()
    off_dates = pd.date_range(first, last)
    normal_days = pd.date_range(window.start, window.end, inclusive="left").difference(off_dates)
    blocks = []
    for day in off_dates:
        starts = day + pd.to_timedelta(np.arange(24), unit="h")
        off_share = np.array([max(0.0, (min(s + HOUR, window.resume) - max(s, window.stop)) / HOUR)
                              for s in starts])
        rows = {}
        for ref in normal_days[normal_days.dayofweek == day.dayofweek]:
            ref_hours = hourly.loc[ref: ref + pd.Timedelta(hours=23)]
            rows[ref] = off_share @ ref_hours.to_numpy()
        if not rows:
            raise ValueError(f"No normal {day.day_name()} available as a reference.")
        blocks.append(pd.DataFrame.from_dict(rows, orient="index", columns=methods))
    return blocks


def shutdown_impact(df: pd.DataFrame, window: StudyWindow = StudyWindow()) -> pd.DataFrame:
    """Actual vs expected per payment method.

    Expected = average of the same weekday and the same hours in the other weeks.
    """
    during = df[df["during_shutdown"]]
    result = pd.DataFrame({
        "expected_orders": sum(b.mean() for b in _reference_blocks(df, window, "orders")),
        "actual_orders": during.groupby("payment_method").size(),
        "expected_value": sum(b.mean() for b in _reference_blocks(df, window, "value")),
        "actual_value": during.groupby("payment_method")["order_value"].sum(),
    }).fillna(0.0)
    result["orders_gap"] = result["actual_orders"] - result["expected_orders"]
    result["value_gap"] = result["actual_value"] - result["expected_value"]
    return result


def switching_rate(df: pd.DataFrame, window: StudyWindow = StudyWindow(),
                   n_boot: int = 5000, seed: int = 0) -> dict:
    """Extra prepaid orders divided by missing COD orders, with a 95% bootstrap interval.

    The bootstrap resamples the reference days and adds Poisson noise to the actual count.
    This is an aggregate estimate: it does not follow individual customers.
    """
    impact = shutdown_impact(df, window)
    prepaid = impact.index != COD
    lost = -impact.loc[COD, "orders_gap"]
    if lost <= 0:
        raise ValueError("COD orders did not fall during the shutdown; the rate is undefined.")
    gained = impact.loc[prepaid, "orders_gap"].sum()

    rng = np.random.default_rng(seed)
    expected = np.zeros((n_boot, len(impact)))
    for block in _reference_blocks(df, window, "orders"):
        picks = rng.integers(0, len(block), size=(n_boot, len(block)))
        expected += block[impact.index].to_numpy()[picks].mean(axis=1)
    actual = rng.poisson(impact.loc[prepaid, "actual_orders"].sum(), n_boot)
    boot_lost = expected[:, ~prepaid].sum(axis=1) - impact.loc[COD, "actual_orders"]
    rates = (actual - expected[:, prepaid].sum(axis=1)) / boot_lost
    low, high = np.percentile(rates, [2.5, 97.5])
    return {"rate": gained / lost, "low": low, "high": high, "lost_cod": lost, "gained_prepaid": gained}


def outcome_rates(df: pd.DataFrame, by: str = "payment_method") -> pd.DataFrame:
    """Status mix in percent, using only orders placed while COD was available."""
    normal = df[~df["during_shutdown"]]
    return (pd.crosstab(normal[by], normal["status"], normalize="index") * 100).reindex(
        columns=list(STATUSES), fill_value=0.0)


def failure_risk(df: pd.DataFrame) -> dict:
    """Unadjusted failure risk (returned + cancelled) of COD relative to prepaid."""
    normal = df[~df["during_shutdown"]]
    table = pd.crosstab(normal["is_cod"], normal["failed"]).reindex(
        index=[True, False], columns=[True, False], fill_value=0)
    test = Table2x2(table.to_numpy())
    low, high = test.riskratio_confint()
    share = table[True] / table.sum(axis=1)
    return {"cod": share[True], "prepaid": share[False],
            "ratio": test.riskratio, "low": low, "high": high}


def segment_failure(df: pd.DataFrame, by: str, min_orders: int = 100) -> pd.DataFrame:
    normal = df[~df["during_shutdown"]]
    table = normal.groupby([by, "group"]).agg(orders=("order_id", "size"), failure_rate=("failed", "mean"))
    table["failure_rate"] *= 100
    return table[table["orders"] >= min_orders].reset_index()
