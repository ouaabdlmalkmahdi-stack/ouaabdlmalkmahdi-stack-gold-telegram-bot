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
