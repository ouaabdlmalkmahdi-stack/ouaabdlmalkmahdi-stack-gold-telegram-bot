import csv
import os
from datetime import datetime

LOG_FILE = "trades.csv"


# =====================================================
# CREATE FILE
# =====================================================

def create_log():

    if os.path.exists(LOG_FILE):
        return

    with open(LOG_FILE, "w", newline="", encoding="utf-8") as file:

        writer = csv.writer(file)

        writer.writerow([
            "Date",
            "Pair",
            "Signal",
            "Entry",
            "TP1",
            "TP2",
            "TP3",
            "SL",
            "Confidence",
            "Capital",
            "Lot",
            "RR"
        ])


# =====================================================
# SAVE TRADE
# =====================================================
# SAVE TRADE
# =====================================================

def save_trade(symbol, signal, trade):

    create_log()

    with open(LOG_FILE, "a", newline="", encoding="utf-8") as file:

        writer = csv.writer(file)

        writer.writerow([

            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),

            symbol,

            signal["signal"],

            signal["price"],

            signal["tp1"],

            signal["tp2"],

            signal["tp3"],

            signal["sl"],

            signal["confidence"],

            trade["capital"],

            trade["lot"],

            trade["rr"]

        ])


# =====================================================
# TOTAL TRADES
# =====================================================

def total_trades():

    create_log()

    with open(LOG_FILE, "r", encoding="utf-8") as file:

        return max(sum(1 for _ in file) - 1, 0)
