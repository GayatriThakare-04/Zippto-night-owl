from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

STORE_COST = 2300  # rupees per night-enabled store per night
BANDS = ["00-04 night", "04-12", "12-18", "18-24"]

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
folder = Path(__file__).parent

@st.cache_data
def load():
    o = pd.read_csv(folder / "orders_small.csv.gz")
    stores = pd.read_csv(folder / "stores.csv").set_index("city")["night_stores"]
    o["night"] = o["hour"] < 4
    o["band"] = pd.cut(o["hour"], [-1, 3, 11, 17, 23], labels=BANDS).astype(str)
    # Each city's weekly store cost is shared by that week's night orders
    per_order = stores * 7 * STORE_COST / o[o.night].groupby(["week", "city"]).size().unstack()
    cost = per_order.stack().rename("store_cost")
    o = o.join(cost, on=["week", "city"])
    o["margin"] -= o["store_cost"].where(o.night, 0)
    return o

orders = load()
experiment = pd.read_csv(folder / "experiment.csv").set_index("experiment_group")
forecast = pd.read_csv(folder / "forecast.csv", parse_dates=["date"])

st.markdown("""<div style="background:linear-gradient(120deg,#17153B,#433D8B);
padding:24px 30px;border-radius:14px;color:#fff;margin-bottom:16px">
<div style="font-size:2rem;font-weight:700">🌙 Zippto Night Owl</div>
<div style="opacity:.85">Are orders between midnight and 4 AM making or losing money?</div>
</div>""", unsafe_allow_html=True)

def pick(label, options):
    return st.sidebar.multiselect(label, options, default=options)

cities = pick("City", sorted(orders.city.unique()))
orders["date"] = pd.to_datetime(orders["date"])
first, last = orders.date.min().date(), orders.date.max().date()
dates = st.sidebar.date_input("Dates", (first, last), min_value=first, max_value=last)
if len(dates) != 2:
    st.info("Choose both a start and an end date.")
    st.stop()
bands = pick("Hour band", BANDS)
weeks = pick("Week since launch", sorted(orders.week.unique().tolist()))
groups = pick("Experiment group", sorted(orders.group.unique()))
data = orders[orders.city.isin(cities) & orders.band.isin(bands)
              & orders.week.isin(weeks) & orders.group.isin(groups)
              & orders.date.between(pd.Timestamp(dates[0]), pd.Timestamp(dates[1]))]
if data.empty:
    st.info("No orders match. Choose at least one option in every filter.")
    st.stop()

def metrics(d):
    buyers = d.groupby("customer_id").size()
    return pd.Series({
        "Orders": len(d), "GMV (₹)": d.gmv.sum(), "AOV (₹)": d.gmv.mean(),
        "Margin per order (₹)": d.margin.mean(),
        "Repeat rate %": 100 * (buyers >= 2).mean(),
        "On-time %": 100 * d.on_time.mean(),
        "Refund rate %": 100 * d.refund.sum() / d.gmv.sum()})

night, day = data[data.night], data[~data.night]
if len(night):
    value = night.margin.mean()
    box = st.error if value < 0 else st.success
    word = "losing" if value < 0 else "making"
    box(f"**Night is {word} money:** ₹{abs(value):.2f} per night order in this selection.")

def rupees(v):
    return "none" if pd.isna(v) else f"{'-' if v < 0 else ''}₹{abs(v):,.2f}"

a, b, c, d = st.columns(4)
a.metric("Night margin per order", rupees(night.margin.mean()), border=True)
b.metric("Day margin per order", rupees(day.margin.mean()), border=True)
c.metric("Night share of orders", f"{100 * len(night) / len(data):.2f}%", border=True)
d.metric("Total night margin", rupees(night.margin.sum() / 1e5) + " lakh", border=True)

m = metrics(data)
for row, names in [(st.columns(3), ["Orders", "GMV (₹)", "AOV (₹)"]),
                   (st.columns(3), ["Margin per order (₹)", "Repeat rate %", "On-time %"])]:
    for col, name in zip(row, names):
        text = f"{m[name]:,.0f}" if name in ("Orders", "GMV (₹)") else f"{m[name]:,.2f}"
        col.metric(name, text, border=True)

t0, t1, t2, t3, t4, t5 = st.tabs(["Cities", "Night vs day", "Drill-down", "Experiment", "Forecast", "What to do"])

with t0:
    left, right = st.columns(2)
    if len(night):
        by_city = night.groupby("city", as_index=False)["margin"].mean().sort_values("margin")
        left.plotly_chart(px.bar(by_city, x="city", y="margin", text_auto=".2f",
                                 title="Night margin per order (₹)",
                                 color_discrete_sequence=["#D64550"]))
    net = data.assign(crore=(data.gmv - data.refund) / 1e7).groupby("city", as_index=False)["crore"].sum()
    right.plotly_chart(px.bar(net.sort_values("crore", ascending=False), x="city", y="crore",
                              text_auto=".2f", title="Net GMV (₹ crore)"))

with t1:
    colors = {"night": "#8B5CF6", "day": "#F59E0B"}
    daily = data.assign(period=data.night.map({True: "night", False: "day"}))
    daily = daily.groupby(["date", "period"], as_index=False).size()
    st.plotly_chart(px.area(daily, x="date", y="size", color="period",
                            title="Orders per day", color_discrete_map=colors))
    parts = {name: metrics(d) for name, d in [("Night", night), ("Day", day)] if len(d)}
    st.dataframe(pd.DataFrame(parts).T.round(2))
    st.caption("Repeat rate: share of customers with 2 or more orders in the selected period.")
    hourly = data.groupby("hour", as_index=False)["margin"].mean()
    hourly["period"] = ["night" if h < 4 else "day" for h in hourly["hour"]]
    st.plotly_chart(px.bar(hourly, x="hour", y="margin", color="period",
                           title="Margin per order by hour (₹)", color_discrete_map=colors))
with t2:
    city = st.selectbox("1. Choose a city", cities)
    one = data[data.city == city]
    if len(one):
        st.dataframe(pd.DataFrame({b: metrics(d) for b, d in one.groupby("band")}).T.round(2))
        band = st.selectbox("2. Choose an hour band", sorted(one.band.unique()))
        weekly = pd.DataFrame({w: metrics(d) for w, d in one[one.band == band].groupby("week")}).T
        st.write("3. Week by week")
        st.dataframe(weekly.rename_axis("Week").round(2))
    else:
        st.info("No orders for this city with the current filters.")

with t3:
    st.caption("All assigned users, all cities. Sidebar filters don't apply here.")
    nights = orders[orders.night & (orders.group != "unassigned")]
    w = nights.groupby(["week", "group"]).size().unstack() / experiment["users"]
    w["lift"] = 100 * (w["free_delivery"] / w["control"] - 1)
    st.plotly_chart(px.line(w.reset_index(), x="week", y="lift", markers=True,
                            title="Novelty check: lift in night orders per user, % by week"))
    st.dataframe(pd.DataFrame(
        [["Conversion %", "21.53", "21.18", "-0.43 to 1.14 points", "0.38"],
         ["Night orders per user", "0.747", "0.650", "0.067 to 0.126", "<0.001"],
         ["Night AOV ₹", "475.54", "474.54", "-4.21 to 6.19", "0.71"],
         ["Night order margin per user ₹", "27.82", "40.30", "-14.16 to -10.80", "<0.001"]],
        columns=["Measure", "Free", "Control", "95% range of difference", "p"]), hide_index=True)
    st.write("Randomisation: past orders, past GMV and city mix are balanced. "
             "Account age differs by about 3 days (p = 0.009).")

with t4:
    st.caption("Night orders per day, next 4 weeks. Error on the last 2 weeks of data: 7.9%.")
    long = forecast.melt("date", var_name="city", value_name="orders")
    st.plotly_chart(px.line(long[long.city.isin(cities)], x="date", y="orders", color="city"))

with t5:
    st.markdown("""Based on all data since launch.

1. **Stop free night delivery.** Order margin per user fell 31%, and the order lift faded to 0% by week 8.
2. **Keep improving Bengaluru and Mumbai**, which are closest to break-even.
3. **Give Gurugram and Hyderabad a break-even target and a deadline.**

**Risk:** repeat ordering does not prove night delivery built the habit.""")