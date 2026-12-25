"""Turn order outcomes into contribution margin and a keep / remove rule."""
from __future__ import annotations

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


def profit_decision(df: pd.DataFrame, switching: dict, costs: Costs = Costs(),
                    switcher_quality: float = 1.0) -> dict:
    """Compare the profit COD earns today with the profit kept if it is removed.

    Break-even switching rate = profit per COD order / profit per switched order.
    switcher_quality scales the profit of a switched order against today's prepaid order;
    use less than 1 if switchers are expected to return or cancel more.
    """
    if switcher_quality <= 0:
        raise ValueError("switcher_quality must be positive.")
    normal = df[~df["during_shutdown"]]
    average = order_contribution(normal, costs).groupby(normal["is_cod"]).mean()
    cod, switched = average[True], average[False] * switcher_quality
    result = {"cod_per_order": cod, "prepaid_per_order": average[False]}
    if switched <= 0:
        return result | {"break_even": np.nan, "net_per_100": np.nan,
                         "decision": "Prepaid orders lose money: fix unit economics first"}
    break_even = cod / switched
    if switching["high"] < break_even:
        decision = "Keep COD"
    elif switching["low"] > break_even:
        decision = "Remove COD"
    else:
        decision = "Not enough evidence"
    return result | {"break_even": break_even, "decision": decision,
                     "net_per_100": 100 * (switching["rate"] * switched - cod)}


def monthly_value(df: pd.DataFrame, switching: dict, costs: Costs = Costs(), switcher_quality: float = 1.0,
                  cod_orders: float = 1000, rescued_share: float = 0.10) -> dict:
    """Scale the findings to SAR per month for a given number of COD orders.

    remove_cod: change in contribution if COD is removed (point estimate, low, high).
    rescue_returns: gain if rescued_share of returned COD orders were delivered instead,
    assuming a rescued order earns the same as today's average delivered COD order.
    """
    result = profit_decision(df, switching, costs, switcher_quality)
    switched = result["prepaid_per_order"] * switcher_quality
    cod = df[df["is_cod"] & ~df["during_shutdown"] & df["status"].ne("Pending")]
    by_status = order_contribution(cod, costs).groupby(cod["status"]).mean()
    gain_per_rescue = by_status.get("Delivered", 0.0) - by_status.get("Returned", 0.0)
    returned = cod_orders * cod["status"].eq("Returned").mean()
    return {
        "remove_cod": tuple(cod_orders * (switching[k] * switched - result["cod_per_order"])
                            for k in ("rate", "low", "high")),
        "rescue_returns": returned * rescued_share * gain_per_rescue,
    }
