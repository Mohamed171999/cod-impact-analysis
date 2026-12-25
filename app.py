"""COD shutdown: decision, policies, demand and order quality. Run: streamlit run app.py"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from cod_impact.analytics import (failure_risk, hourly_orders, load_orders, outcome_rates,
                                  segment_failure, shutdown_impact, switching_rate)
from cod_impact.config import COD, SAMPLE_CSV, STATUSES, Costs, StudyWindow
from cod_impact.policy import Scenario, compare_policies, plan_test, policy_limits, removal_decision
from cod_impact.profit import store_from_orders

WINDOW = StudyWindow()
THREE_DAYS = pd.Timedelta(days=3)
RED, TEAL, GREY, AMBER, GREEN = "#FF8091", "#34D5CE", "#A6B8CE", "#FBBF70", "#4ADEAE"
STATUS_COLORS = dict(zip(STATUSES, (GREEN, AMBER, RED, GREY)))
PAGES = ["Decision", "Demand & substitution", "Order quality"]

st.set_page_config(page_title="COD impact analysis", page_icon="📦", layout="wide")


@st.cache_data
def load():
    df = load_orders(SAMPLE_CSV)
    return df, shutdown_impact(df), switching_rate(df)


def show(fig, height=380, **layout):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation="h", y=1.1), separators=".,", **layout)
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})


df, impact, switching = load()

with st.sidebar:
    st.title("COD impact")
    page = st.radio("Page", PAGES)
    st.warning("Synthetic data. The numbers show the method, not a real company.")
    st.caption(f"COD off: {WINDOW.stop:%d %b %Y %H:%M} to {WINDOW.resume:%d %b %Y %H:%M}")

if page == "Decision":
    st.title("Should we remove Cash on Delivery?")
    with st.expander("Cost assumptions (replace with finance numbers)", expanded=True):
        base = Costs()
        a, b, c, d = st.columns(4)
        costs = Costs(
            gross_margin=a.slider("Gross margin %", 10, 80, int(base.gross_margin * 100)) / 100,
            outbound_shipping=b.number_input("Outbound shipping (SAR)", 0.0, 100.0, base.outbound_shipping),
            return_shipping=c.number_input("Return shipping (SAR)", 0.0, 100.0, base.return_shipping),
            cod_fee=d.number_input("COD fee (SAR)", 0.0, 50.0, base.cod_fee))
        quality = st.slider("Profit of a switched order vs a normal prepaid order (%)", 50, 100, 100) / 100
    store = store_from_orders(df, switching)
    result = removal_decision(store, costs, quality)
    message = {"Keep COD": st.success, "Remove COD": st.error}.get(result["decision"], st.warning)
    message(f"**{result['decision']}**")

    a, b, c, d = st.columns(4)
    a.metric("Contribution per COD order", f"{result['cod']:,.1f} SAR")
    b.metric("Contribution per prepaid order", f"{result['prepaid']:,.1f} SAR")
    has_break_even = result["break_even"] is not None
    c.metric("Break-even switching rate", f"{result['break_even']:.1%}" if has_break_even else "n/a")
    d.metric("Estimated switching rate", f"{switching['rate']:.1%}",
             f"95% interval {switching['low']:.0%} to {switching['high']:.0%}",
             delta_color="off", delta_arrow="off")
    st.write("Removing COD pays off only if the share of COD customers who switch to another payment "
             "method is above the break-even rate. The failure rate alone cannot answer this.")

    if not has_break_even:
        st.stop()
    fig = go.Figure(go.Scatter(
        x=[switching["rate"] * 100], y=["Switching rate"], mode="markers", name="Estimate and 95% interval",
        marker=dict(size=14, color=TEAL),
        error_x=dict(array=[(switching["high"] - switching["rate"]) * 100],
                     arrayminus=[(switching["rate"] - switching["low"]) * 100], thickness=3)))
    fig.add_vline(x=result["break_even"] * 100, line_dash="dash", line_color=AMBER,
                  annotation_text="Break-even")
    show(fig, 230, xaxis=dict(title="COD customers who switch (%)", range=[0, 110]))
    st.caption("The interval covers sampling noise only, not errors in the cost assumptions.")

    st.subheader("Compare COD policies")
    base = Scenario()
    a, b, c, d, e = st.columns(5)
    scenario = Scenario(
        customer_fee=a.number_input("Customer COD fee (SAR)", 0.0, 100.0, base.customer_fee),
        leave_share=b.number_input("Refuse the fee (%)", 0, 100, round(base.leave_share * 100)) / 100,
        min_value=c.number_input("Minimum COD order (SAR)", 0.0, 1000.0, base.min_value),
        call_cost=d.number_input("Call cost (SAR)", 0.0, 50.0, base.call_cost),
        returns_prevented=e.number_input("Returns stopped by call (%)", 0, 100, round(base.returns_prevented * 100)) / 100)
    values = df.loc[df["is_cod"] & ~df["during_shutdown"], "order_value"]
    changes = compare_policies(store, values / values.mean(), costs, scenario, quality)
    names = {"remove": "Remove COD", "fee": "COD fee", "min_value": "Minimum order for COD", "call": "Confirmation call"}
    table = pd.DataFrame(changes).T.rename(index=names, columns={
        "rate": "SAR per month", "low": "At low switching rate", "high": "At high switching rate"})
    st.dataframe(table.sort_values("SAR per month", ascending=False).style.format("{:+,.0f}"), width="stretch")
    st.caption("Change in contribution against keeping COD as it is. The refusal and call effects are assumptions "
               "to test. Do not add the policies together: they affect the same orders.")

    limits, test = policy_limits(store, costs, scenario, quality), plan_test(store, costs, quality)
    show_limit = lambda value, style: "n/a" if value is None else format(value, style)
    a, b, c = st.columns(3)
    a.metric("COD does not pay below (SAR)", show_limit(limits["min_order_value"]["rate"], ",.0f"))
    b.metric("COD does not pay above a return rate of", show_limit(limits["max_return_share"]["rate"], ".1%"))
    c.metric("Days needed for a clear test", show_limit(test["days"], ",d"))

elif page == "Demand & substitution":
    st.title("What happened when COD was off?")
    total = impact.sum()
    a, b, c = st.columns(3)
    a.metric("Orders vs expected", f"{total['orders_gap'] / total['expected_orders']:+.1%}",
             f"{total['orders_gap']:+,.0f} orders")
    b.metric("Order value vs expected", f"{total['value_gap'] / total['expected_value']:+.1%}",
             f"{total['value_gap']:+,.0f} SAR")
    c.metric("COD orders recovered by other methods", f"{switching['rate']:.1%}")
    st.caption("Expected = average of the same weekday and hours in the other weeks.")

    hourly = hourly_orders(df)
    around = hourly.loc[WINDOW.stop - THREE_DAYS: WINDOW.resume + THREE_DAYS]
    fig = go.Figure()
    for name, color in (("Prepaid", TEAL), ("COD", RED)):
        fig.add_scatter(x=around.index, y=around[name], name=name, line=dict(color=color))
    fig.add_vrect(x0=WINDOW.stop, x1=WINDOW.resume, fillcolor=AMBER, opacity=0.13, line_width=0)
    show(fig, yaxis_title="Orders per hour")

    ordered = impact.sort_values("orders_gap", ascending=False)
    fig = go.Figure(go.Waterfall(
        x=["Expected", COD, *ordered.index.drop(COD), "Actual"],
        y=[total["expected_orders"], impact.loc[COD, "orders_gap"],
           *ordered["orders_gap"].drop(COD), total["actual_orders"]],
        measure=["absolute"] + ["relative"] * len(impact) + ["total"], texttemplate="%{y:,.0f}",
        increasing=dict(marker_color=TEAL), decreasing=dict(marker_color=RED),
        totals=dict(marker_color=GREY)))
    show(fig, yaxis_title="Orders during the shutdown")
    st.dataframe(impact.style.format("{:,.0f}"), width="stretch")

else:
    st.title("How do COD orders end?")
    risk = failure_risk(df)
    a, b, c = st.columns(3)
    a.metric("COD returned or cancelled", f"{risk['cod']:.1%}")
    b.metric("Prepaid returned or cancelled", f"{risk['prepaid']:.1%}")
    c.metric("Relative risk", f"{risk['ratio']:.1f}×",
             f"95% interval {risk['low']:.1f} to {risk['high']:.1f}", delta_color="off", delta_arrow="off")
    st.info("This is a difference between groups, not proof that COD causes returns: "
            "customers choose their own payment method.")
    rates = outcome_rates(df)
    fig = go.Figure([go.Bar(x=rates.index, y=rates[s], name=s, marker_color=STATUS_COLORS[s])
                     for s in STATUSES])
    show(fig, barmode="stack", yaxis_title="Share of orders (%)")

    by = st.selectbox("Failure rate by", ["city", "courier"])
    segments = segment_failure(df, by)
    fig = go.Figure()
    for name, color in (("COD", RED), ("Prepaid", TEAL)):
        part = segments[segments["group"] == name]
        fig.add_bar(x=part[by], y=part["failure_rate"], name=name, marker_color=color,
                    customdata=part["orders"], hovertemplate="%{y:.1f}% of %{customdata:,} orders")
    show(fig, barmode="group", yaxis_title="Returned or cancelled (%)")
