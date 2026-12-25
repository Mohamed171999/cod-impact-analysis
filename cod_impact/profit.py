"""Turn order outcomes into contribution margin (profit after product, shipping and payment costs)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import Costs


def order_contribution(df: pd.DataFrame, costs: Costs = Costs()) -> pd.Series:
    """Contribution per order in SAR. Pending orders have no final result and stay empty.

    Assumes a returned product goes back to stock at full value.
    """
    fee = np.where(df["is_cod"], costs.cod_fee, df["order_value"] * costs.prepaid_fee)
    delivered = df["order_value"] * costs.gross_margin - costs.outbound_shipping - fee
    returned = -(costs.outbound_shipping + costs.return_shipping)
    return pd.Series(np.select(
        [df["status"].eq("Delivered"), df["status"].eq("Returned"), df["status"].eq("Cancelled")],
        [delivered, returned, -costs.cancel_handling], default=np.nan), index=df.index)


@dataclass(frozen=True)
class Group:
    """COD or prepaid orders described by three numbers any store can look up."""

    returned: float     # share of orders
    cancelled: float    # share of orders
    order_value: float  # average SAR of a delivered order

    @property
    def delivered(self) -> float:
        return 1 - self.returned - self.cancelled


@dataclass(frozen=True)
class Store:
    cod: Group
    prepaid: Group
    cod_orders: float      # per month
    prepaid_orders: float  # per month
    switch: float          # share of COD customers who pay another way when COD is off
    switch_low: float
    switch_high: float


def delivered_profit(costs: Costs, is_cod: bool, order_value):
    fee = costs.cod_fee if is_cod else order_value * costs.prepaid_fee
    return order_value * costs.gross_margin - costs.outbound_shipping - fee


def contribution(group: Group, costs: Costs, is_cod: bool, order_value=None):
    """Average contribution per order. Same result as the mean of order_contribution."""
    value = group.order_value if order_value is None else order_value
    return (group.delivered * delivered_profit(costs, is_cod, value)
            - group.returned * (costs.outbound_shipping + costs.return_shipping)
            - group.cancelled * costs.cancel_handling)


def store_from_orders(df: pd.DataFrame, switching: dict) -> Store:
    """Summarise the order file, using final orders placed while COD was available."""
    normal = df[~df["during_shutdown"]]
    days = normal["order_time"].dt.normalize().nunique()
    groups, monthly = {}, {}
    for is_cod, orders in normal.groupby("is_cod"):
        final = orders[orders["status"].ne("Pending")]
        groups[is_cod] = Group(final["status"].eq("Returned").mean(), final["status"].eq("Cancelled").mean(),
                               final.loc[final["status"].eq("Delivered"), "order_value"].mean())
        monthly[is_cod] = round(len(orders) / days * 30, -2)
    return Store(groups[True], groups[False], monthly[True], monthly[False],
                 switching["rate"], switching["low"], switching["high"])
