from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

STORE_COST = 2300  # rupees per night-enabled store per night
COLORS = {"night": "#4B3F99", "day": "#E09F1F"}

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
folder = Path(__file__).parent
daily = pd.read_csv(folder / "daily.csv", parse_dates=["date"])
stores = pd.read_csv(folder / "stores.csv").set_index("city")["night_stores"]
exp = pd.read_csv(folder / "experiment.csv")

st.markdown("""<div style="background:linear-gradient(120deg,#17153B,#433D8B);
padding:28px 32px;border-radius:14px;color:#fff;margin-bottom:18px">
<div style="font-size:2.1rem;font-weight:700">🌙 Zippto Night Owl</div>
<div style="font-size:1.05rem;opacity:.85">Are orders between midnight and 4 AM making or losing money?</div>
</div>""", unsafe_allow_html=True)

# Filters
cities = st.sidebar.multiselect("City", list(stores.index), default=list(stores.index))
first, last = daily["date"].min().date(), daily["date"].max().date()
dates = st.sidebar.date_input("Dates", (first, last), min_value=first, max_value=last)
if not cities or len(dates) != 2:
    st.info("Pick at least one city and both a start and end date.")
    st.stop()
start, end = pd.Timestamp(dates[0]), pd.Timestamp(dates[1])
data = daily[daily["city"].isin(cities) & daily["date"].between(start, end)]
days = (end - start).days + 1

# Night pays the store cost, including nights with no orders
total = data.groupby("period")[["orders", "gmv", "refund", "margin", "on_time"]].sum()
total = total.reindex(["night", "day"], fill_value=0)
total.loc["night", "margin"] -= stores[cities].sum() * days * STORE_COST
orders = total["orders"].where(total["orders"] > 0)
summary = pd.DataFrame({
    "Margin per order (₹)": total["margin"] / orders,
    "Average order value (₹)": total["gmv"] / orders,
    "On-time %": 100 * total["on_time"] / orders,
    "Refund rate %": 100 * total["refund"] / total["gmv"].where(total["gmv"] > 0),
}).round(2)

def style(fig):
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10),
                      legend_title_text="", xaxis_title=None)
    return fig

night_m = summary.loc["night", "Margin per order (₹)"]
day_m = summary.loc["day", "Margin per order (₹)"]
if pd.isna(night_m):
    st.info("There are no night orders in this selection.")
elif night_m < 0:
    st.error(f"**Night is losing money:** ₹{-night_m:.2f} lost on every night order in this selection.")
else:
    st.success(f"**Night is making money:** ₹{night_m:.2f} earned on every night order in this selection.")

share = 100 * orders.fillna(0)["night"] / total["orders"].sum()
a, b, c, d = st.columns(4)
def money(v, digits=2):
    return f"{'-' if v < 0 else ''}₹{abs(v):,.{digits}f}"

a.metric("Night margin per order", money(night_m), border=True)
b.metric("Day margin per order", money(day_m), border=True)
c.metric("Night share of orders", f"{share:.2f}%", border=True)
d.metric("Total night margin", money(total.loc["night", "margin"] / 1e5) + " lakh", border=True)

tab1, tab2, tab3, tab4 = st.tabs(["🏙️ Cities", "🌗 Night vs day", "🧪 Free delivery test", "✅ What to do"])

with tab1:
    night = data[data["period"] == "night"].groupby("city")[["orders", "margin"]].sum()
    night = night.reindex(cities, fill_value=0)
    night["per_order"] = ((night["margin"] - stores[cities] * days * STORE_COST)
                          / night["orders"].where(night["orders"] > 0))
    night = night.reset_index().sort_values("per_order")
    night["result"] = night["per_order"].apply(lambda v: "Profit" if v >= 0 else "Loss")
    net = data.assign(net=data["gmv"] - data["refund"]).groupby("city", as_index=False)["net"].sum()
    net["crore"] = net["net"] / 1e7
    left, right = st.columns(2)
    with left:
        st.subheader("Night margin per order")
        fig = px.bar(night, x="city", y="per_order", color="result", text_auto=".2f",
                     color_discrete_map={"Loss": "#D64550", "Profit": "#2E9E6B"},
                     labels={"per_order": "₹ per order"})
        fig.update_xaxes(categoryorder="array", categoryarray=night["city"])
        st.plotly_chart(style(fig))
    with right:
        st.subheader("Net GMV (all orders, after refunds)")
        fig = px.bar(net.sort_values("crore", ascending=False), x="city", y="crore",
                     text_auto=".2f", labels={"crore": "₹ crore"},
                     color_discrete_sequence=[COLORS["night"]])
        st.plotly_chart(style(fig))

with tab2:
    st.dataframe(summary.rename(index={"night": "Night", "day": "Day"}))
    st.subheader("Orders per day")
    trend = data.groupby(["date", "period"], as_index=False)["orders"].sum()
    fig = px.area(trend, x="date", y="orders", color="period", color_discrete_map=COLORS)
    st.plotly_chart(style(fig))

with tab3:
    st.caption("All assigned users, all cities, since launch. Filters don't apply. "
               "Margin is before night store cost.")
    left, right = st.columns(2)
    for col, field, title in [(left, "night_orders_per_user", "Night orders per user"),
                              (right, "margin_per_user", "Margin per user (₹)")]:
        with col:
            st.subheader(title)
            fig = px.bar(exp, x="experiment_group", y=field, text_auto=".3f",
                         labels={field: ""}, color_discrete_sequence=[COLORS["night"]])
            st.plotly_chart(style(fig), key=field)
    st.warning("Free delivery raised night orders per user by 14.85% "
               "but cut margin per user by 30.96%.")

with tab4:
    st.caption("Based on all data since launch.")
    for col, title, text in zip(
            st.columns(3),
            ["1. Stop free delivery", "2. Improve close cities", "3. Set a deadline"],
            ["It brings more night orders but less money per user.",
             "Bengaluru and Mumbai are closest to break-even.",
             "Give Hyderabad and Gurugram a break-even target and a date to meet it."]):
        with col.container(border=True):
            st.subheader(title)
            st.write(text)

    st.info("Habit check: 85.72% of night customers since launch ordered at night "
            "2 or more times. This shows repeat use, but does not prove night "
            "delivery caused it. The free delivery test's differences in orders and "
            "margin are unlikely to be chance (95% ranges exclude zero).")