import calendar
import json
import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

# The Excel file sits in the same folder as this program
FILE = Path(__file__).parent / "expenses.xlsx"
CATEGORIES = ["Food", "Travel", "Shopping", "Study", "Bills", "Other"]

st.title("My Expense Tracker")

# Limits: saved in limits.json so you only type them once
LIMITS_FILE = Path(__file__).parent / "limits.json"
saved = json.loads(LIMITS_FILE.read_text()) if LIMITS_FILE.exists() else {}

st.sidebar.header("My limits (₹)")
money = st.sidebar.number_input("Money for the month", min_value=0,
                                value=saved.get("money", 5000), step=500)
goal = st.sidebar.number_input("Savings goal", min_value=0,
                               value=saved.get("goal", 1000), step=500)
limits = {c: st.sidebar.number_input(f"{c} limit", min_value=0,
                                     value=saved.get(c, 1000), step=100)
          for c in CATEGORIES}

if st.sidebar.button("Save limits"):
    LIMITS_FILE.write_text(json.dumps({"money": money, "goal": goal, **limits}))
    st.sidebar.success("Limits saved!")

# Load saved expenses, or start with an empty table
if FILE.exists():
    data = pd.read_excel(FILE)
else:
    data = pd.DataFrame(columns=["date", "description", "category", "amount",
                                 "need_or_avoidable", "warning"])
if "warning" not in data.columns:
    data["warning"] = "No"
data["warning"] = data["warning"].fillna("No")
data["date"] = pd.to_datetime(data["date"])


def find_warnings(row):
    day = row["date"]
    month = data[(data["date"].dt.year == day.year) & (data["date"].dt.month == day.month)]
    messages = []

    # Rule 1: daily safe limit
    spent_before = month[month["date"] < day]["amount"].sum()
    spent_that_day = month[month["date"] == day]["amount"].sum()
    days_left = calendar.monthrange(day.year, day.month)[1] - day.day + 1
    daily_limit = max(money - goal - spent_before, 0) / days_left
    if spent_that_day + row["amount"] > daily_limit:
        messages.append(f"This crosses your daily safe limit of ₹{daily_limit:.0f}.")

    # Rule 2: category limit for the month
    category_spent = month[month["category"] == row["category"]]["amount"].sum()
    if category_spent + row["amount"] > limits[row["category"]]:
        messages.append(f"This crosses your monthly {row['category']} limit.")
    return messages


def save(row):
    new_data = pd.DataFrame([row])
    if not data.empty:
        new_data = pd.concat([data, new_data], ignore_index=True)
    new_data.to_excel(FILE, index=False)


# ----- Today's summary -----
now = pd.Timestamp.today().normalize()
month_rows = data[(data["date"].dt.year == now.year) & (data["date"].dt.month == now.month)]
spent_month = month_rows["amount"].sum()
spent_today = month_rows[month_rows["date"] == now]["amount"].sum()
remaining_days = calendar.monthrange(now.year, now.month)[1] - now.day + 1
today_limit = max(money - goal - (month_rows[month_rows["date"] < now]["amount"].sum()), 0) / remaining_days

col1, col2 = st.columns(2)
col1.metric("Spent this month", f"₹{spent_month:.0f}")
col2.metric("Safe to spend today", f"₹{max(today_limit - spent_today, 0):.0f}")

with st.form("expense_form", clear_on_submit=True):
    date = st.date_input("Date")
    description = st.text_input("Description")
    category = st.selectbox("Category", CATEGORIES)
    amount = st.number_input("Amount (₹)", min_value=0.0, step=10.0)
    choice = st.radio("Need or Avoidable?", ["Need", "Avoidable"])
    submitted = st.form_submit_button("Check and save")

if submitted:
    if amount <= 0:
        st.error("Enter an amount above 0.")
    else:
        row = {"date": pd.Timestamp(date), "description": description,
               "category": category, "amount": amount,
               "need_or_avoidable": choice, "warning": "No"}
        if find_warnings(row):
            st.session_state["pending"] = row  # wait for your decision
        else:
            st.session_state.pop("pending", None)
            save(row)
            st.session_state["message"] = "Saved!"
            st.rerun()

if "pending" in st.session_state:
    row = st.session_state["pending"]
    for text in find_warnings(row):
        st.warning(text + " Can it wait?")
    st.write(f"{row['category']}: ₹{row['amount']:.0f} {row['description']}")
    left, right = st.columns(2)
    if left.button("Save anyway"):
        row["warning"] = "Yes"
        save(row)
        del st.session_state["pending"]
        st.session_state["message"] = "Saved with a warning."
        st.rerun()
    if right.button("Cancel"):
        del st.session_state["pending"]
        st.rerun()

if "message" in st.session_state:
    st.success(st.session_state.pop("message"))

if not data.empty:
    today = pd.Timestamp.today()
    this_month = data[(data["date"].dt.year == today.year) & (data["date"].dt.month == today.month)]
    st.metric("Warnings you overrode this month", int((this_month["warning"] == "Yes").sum()))
    st.subheader("Your expenses")
    st.dataframe(data)

    # ----- Charts -----
    st.header("My spending charts")

    st.subheader("This month by category")
    st.bar_chart(this_month.groupby("category")["amount"].sum())

    st.subheader("Need vs Avoidable this month")
    st.bar_chart(this_month.groupby("need_or_avoidable")["amount"].sum())

    st.subheader("Month by month")
    st.bar_chart(data.groupby(data["date"].dt.strftime("%Y-%m"))["amount"].sum())

    # ----- SQL -----
    st.header("SQL insights")

    # Build a temporary database from the Excel data
    db = sqlite3.connect(":memory:")
    data.to_sql("expenses", db, index=False)

    query = """
        SELECT category, SUM(amount) AS avoidable_total
        FROM expenses
        WHERE need_or_avoidable = 'Avoidable'
        GROUP BY category
        ORDER BY avoidable_total DESC
    """
    result = pd.read_sql(query, db)
    db.close()

    st.write("Avoidable spending by category (all months)")
    st.dataframe(result, hide_index=True)
    st.code(query, language="sql")
