import csv
import os
from datetime import datetime


FILE_NAME = "trades.csv"


def save_trade(symbol, signal):

    file_exists = os.path.isfile(FILE_NAME)

    with open(FILE_NAME, "a", newline="", encoding="utf-8") as file:

        writer = csv.writer(file)

        if not file_exists:

            writer.writerow([

                "Date",

                "Pair",

                "Signal",

                "Entry",

                "TP1",

                "TP2",

                "TP3",

                "SL",

                "Confidence"

            ])

        writer.writerow([

            datetime.now(),

            symbol,

            signal["signal"],

            signal["price"],

            signal["tp1"],

            signal["tp2"],

            signal["tp3"],

            signal["sl"],

            signal["confidence"]

        ])
