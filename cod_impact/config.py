"""Study window, column names and default cost assumptions."""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CSV = ROOT / "data" / "sample_orders.csv"

COD = "Cash on Delivery"
PREPAID_METHODS = ("Card", "Digital Wallet", "BNPL")
STATUSES = ("Delivered", "Returned", "Cancelled", "Pending")
REQUIRED_COLUMNS = (
    "order_id", "order_time", "payment_method", "status", "order_value", "city", "courier",
)


@dataclass(frozen=True)
class StudyWindow:
    """All intervals include the start and exclude the end."""

    start: pd.Timestamp = pd.Timestamp("2025-07-06")
    end: pd.Timestamp = pd.Timestamp("2025-08-31")
    stop: pd.Timestamp = pd.Timestamp("2025-07-29 10:00")
    resume: pd.Timestamp = pd.Timestamp("2025-08-01 10:00")


@dataclass(frozen=True)
class Costs:
    """Illustrative unit economics. Replace them with finance-approved numbers."""

    gross_margin: float = 0.45        # share of order value left after product cost
    outbound_shipping: float = 20.0   # SAR, every shipped order
    return_shipping: float = 20.0     # SAR, every returned order
    cancel_handling: float = 3.0      # SAR, every cancelled order
    cod_fee: float = 10.0             # SAR, paid to the courier per collected COD order
    prepaid_fee: float = 0.025        # share of order value paid to the gateway
