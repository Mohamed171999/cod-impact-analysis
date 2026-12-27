"""Study window, column names and default cost assumptions."""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ORDERS_CSV = ROOT / "data" / "orders.csv"          # all payment methods, the eight weeks around the shutdown
COD_CSV = ROOT / "data" / "cod_orders.csv"         # every COD order from June 2025 to today, with what the store knew about it
NEW_CSV = ROOT / "data" / "new_orders.csv"         # today's COD orders, without a result
CALL_TEST_CSV = ROOT / "data" / "call_test.csv"    # the risky orders of nine weeks: chance decided which half got a call

COD = "Cash on Delivery"
PREPAID_METHODS = ("Card", "Digital Wallet", "BNPL")
STATUSES = ("Delivered", "Returned", "Cancelled", "Pending")
REQUIRED_COLUMNS = (
    "order_id", "order_time", "payment_method", "status", "order_value", "city", "courier",
)


@dataclass(frozen=True)
class StudyWindow:
    """All intervals include the start and exclude the end."""

    start: pd.Timestamp = pd.Timestamp("2026-07-05")
    end: pd.Timestamp = pd.Timestamp("2026-08-30")
    stop: pd.Timestamp = pd.Timestamp("2026-07-28 10:00")
    resume: pd.Timestamp = pd.Timestamp("2026-07-31 10:00")


# The model learns from the months before the shutdown study and is tested on the study itself, so every
# number on the page describes the same orders. June to August 2025 only fill the customer history.
HISTORY_START = pd.Timestamp("2025-06-01")
TRAIN = (pd.Timestamp("2025-09-01"), pd.Timestamp("2026-05-01"))
CHOOSE = (pd.Timestamp("2026-05-01"), StudyWindow.start)
CALL_TEST = (StudyWindow.end, StudyWindow.end + pd.Timedelta(days=63))  # nine weeks: call_test.plan() asks for about 50 days or more
# A delivery is known in 2 to 5 days and a return in 6 to 14, so every result needs this long.
WAIT_DAYS = 14
TODAY = CALL_TEST[1] + pd.Timedelta(days=WAIT_DAYS)  # the test is finished and the store makes its call list


@dataclass(frozen=True)
class Costs:
    """Illustrative unit economics. Replace them with finance-approved numbers."""

    gross_margin: float = 0.45        # share of order value left after product cost
    outbound_shipping: float = 20.0   # SAR, every shipped order
    return_shipping: float = 20.0     # SAR, every returned order
    cancel_handling: float = 3.0      # SAR, every cancelled order
    cod_fee: float = 10.0             # SAR, paid to the courier per collected COD order
    prepaid_fee: float = 0.025        # share of order value paid to the gateway

    @property
    def stopped_return(self) -> float:
        """Saved when a return is stopped before shipping: both trips, less the cost of a cancelled order."""
        return self.outbound_shipping + self.return_shipping - self.cancel_handling
