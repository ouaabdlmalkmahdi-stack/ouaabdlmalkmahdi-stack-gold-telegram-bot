import csv
import os
from datetime import datetime

LOG_FILE = "trades.csv"


# =====================================================
# LOAD TRADES
# =====================================================

def load_trades():

    if not os.path.exists(LOG_FILE):
        return []

    with open(LOG_FILE, "r", encoding="utf-8") as file:

        reader = csv.DictReader(file)

        return list(reader)


# =====================================================
# TODAY TRADES
# =====================================================

def today_trades():

    trades = load_trades()

    today = datetime.now().strftime("%Y-%m-%d")

    result = []

    for trade in trades:

        if trade["Date"].startswith(today):

            result.append(trade)

    return result


# =====================================================
# BUY COUNT
# =====================================================

def buy_count():

    trades = today_trades()

    return sum(

        1

        for t in trades

        if t["Signal"] == "BUY"

    )


# =====================================================
# SELL COUNT
# =====================================================

def sell_count():

    trades = today_trades()

    return sum(

        1

        for t in trades

        if t["Signal"] == "SELL"

    )


# =====================================================
# TOTAL
# =====================================================

def total_today():

    return len(today_trades())


# =====================================================
# REPORT
# =====================================================

def daily_report():

    report = f"""
📊 MEHDI GOLD AI PRO

━━━━━━━━━━━━━━━━━━━━━━

📅 Date : {datetime.now().strftime("%Y-%m-%d")}

📈 BUY : {buy_count()}

📉 SELL : {sell_count()}

📦 TOTAL : {total_today()}

━━━━━━━━━━━━━━━━━━━━━━
"""

    return report
