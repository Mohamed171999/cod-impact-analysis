"""Checks against hand-calculated cases and against the known truth of the synthetic data."""
import numpy as np
import pandas as pd
import pytest

from cod_impact.analytics import failure_risk, load_orders, shutdown_impact, switching_rate
from cod_impact.config import COD, COD_CSV, ORDERS_CSV, Costs, StudyWindow
from cod_impact.profit import order_contribution
from cod_impact.sample_data import TRUE_SWITCH_RATE, generate_orders, whole_store


def prepared(orders, tmp_path, window=StudyWindow()):
    path = tmp_path / "orders.csv"
    orders.to_csv(path, index=False)
    return load_orders(path, window)


def test_expected_orders_use_same_weekday_and_hours(tmp_path):
    # Three weeks, COD off on the middle Tuesday from 10:00 to 12:00.
    window = StudyWindow(pd.Timestamp("2025-07-06"), pd.Timestamp("2025-07-27"),
                         pd.Timestamp("2025-07-15 10:00"), pd.Timestamp("2025-07-15 12:00"))
    times = (["2025-07-08 10:30"] * 4 + ["2025-07-22 11:30"] * 6      # COD reference: mean 5
             + ["2025-07-08 15:00"] * 50 + ["2025-07-09 10:30"] * 50  # other hour / weekday: ignored
             + ["2025-07-08 10:10"] * 10 + ["2025-07-22 10:10"] * 10  # card reference: mean 10
             + ["2025-07-15 10:20"] * 12)                             # card during shutdown
    methods = [COD] * 110 + ["Card"] * 32
    orders = pd.DataFrame({"order_id": range(142), "order_time": times, "payment_method": methods,
                           "status": "Delivered", "order_value": 100.0, "city": "X", "courier": "Y"})
    df = prepared(orders, tmp_path, window)
    impact = shutdown_impact(df, window)
    assert impact.loc[COD, "expected_orders"] == 5
    assert impact.loc["Card", "orders_gap"] == 2
    assert switching_rate(df, window, n_boot=10)["rate"] == pytest.approx(2 / 5)


def test_switching_estimate_recovers_known_truth(tmp_path):
    rates = [switching_rate(prepared(generate_orders(seed=s), tmp_path), n_boot=1)["rate"]
             for s in range(20)]
    assert np.mean(rates) == pytest.approx(TRUE_SWITCH_RATE, abs=0.06)


def test_contribution_by_hand():
    df = pd.DataFrame({"is_cod": [True, False, True, True, False],
                       "status": ["Delivered", "Delivered", "Returned", "Cancelled", "Pending"],
                       "order_value": 200.0})
    got = order_contribution(df, Costs())
    # 200*45% - 20 - 10 | 200*45% - 20 - 200*2.5% | -(20+20) | -3 | not final
    assert got[:4].tolist() == [60.0, 65.0, -40.0, -3.0]
    assert np.isnan(got[4])


def test_loader_drops_extra_columns_and_rejects_duplicates(tmp_path):
    orders = generate_orders().head(50).assign(customer_phone="not needed")
    assert "customer_phone" not in prepared(orders, tmp_path).columns
    with pytest.raises(ValueError, match="unique"):
        prepared(pd.concat([orders, orders.head(1)]), tmp_path)


def test_committed_sample_matches_generator():
    window, orders, saved = StudyWindow(), whole_store(), pd.read_csv(ORDERS_CSV)
    fresh = orders[orders["order_time"].between(window.start, window.end, inclusive="left")]
    assert saved["order_id"].tolist() == fresh["order_id"].tolist()
    assert saved["status"].tolist() == fresh["status"].tolist()
    assert failure_risk(load_orders(ORDERS_CSV))["ratio"] > 1


def test_all_files_describe_the_same_orders():
    study, cod = pd.read_csv(ORDERS_CSV), pd.read_csv(COD_CSV).set_index("order_id")
    study = study[study["payment_method"].eq(COD)].set_index("order_id")
    same = cod.loc[study.index]
    for column in ("order_time", "status", "order_value", "city"):
        assert same[column].tolist() == study[column].tolist()
    window = StudyWindow()
    in_window = pd.to_datetime(cod["order_time"]).between(window.start, window.end, inclusive="left")
    assert in_window.sum() == len(study)
