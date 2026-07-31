import csv
import os
from datetime import datetime

LOG_FILE = "signals_log.csv"


def log_signal(symbol, signal, price, tp1, tp2, tp3, sl, confidence):

    file_exists = os.path.exists(LOG_FILE)

    with open(LOG_FILE, "a", newline="") as file:

        writer = csv.writer(file)

        if not file_exists:

            writer.writerow([
                "Date",
                "Symbol",
                "Signal",
                "Entry",
                "TP1",
                "TP2",
                "TP3",
                "SL",
                "Confidence"
            ])

        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            symbol,
            signal,
            price,
            tp1,
            tp2,
            tp3,
            sl,
            confidence
        ])
