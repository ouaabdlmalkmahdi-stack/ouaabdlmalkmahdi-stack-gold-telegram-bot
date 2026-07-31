import os
import time
from threading import Thread
from flask import Flask

from config import (
    SYMBOLS,
    SLEEP_TIME,
    SEND_START_MESSAGE
)

from market import get_data
from strategy import analyze
from telegram_bot import send_signal
from memory import is_new_signal
from risk import trade_info

app = Flask(__name__)


@app.route("/")
def home():
    return "MEHDI GOLD AI PRO V3 ONLINE"


def bot_loop():

    while True:

        for symbol in SYMBOLS:

            try:

                print(f"Checking {symbol}...")

                data = get_data(symbol)

                if data is None:
                    print(f"{symbol}: No Data")
                    continue

                signal = analyze(data)

                if signal is None:
                    print(f"{symbol}: No Signal")
                    continue

                if not is_new_signal(
                    symbol,
                    signal["signal"],
                    signal["price"]
                ):
                    print(f"{symbol}: Duplicate Signal")
                    continue

                trade = trade_info(signal)

                message = f"""
🚨 <b>MEHDI GOLD AI PRO V3</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>PAIR</b> : {symbol}

📈 <b>SIGNAL</b> : {signal["signal"]}

💵 <b>ENTRY</b> : {signal["price"]}

🎯 <b>TP1</b> : {signal["tp1"]}

🎯 <b>TP2</b> : {signal["tp2"]}

🎯 <b>TP3</b> : {signal["tp3"]}

🛑 <b>STOP LOSS</b> : {signal["sl"]}

📊 <b>CONFIDENCE</b> : {signal["confidence"]}

━━━━━━━━━━━━━━━━━━━━

💼 <b>Capital</b> : {trade["capital"]}$

📦 <b>Lot Size</b> : {trade["lot"]}

⚖️ <b>Risk Reward</b> : 1:{trade["rr"]}

⚠️ <b>Risk</b> : {trade["risk"]}%

━━━━━━━━━━━━━━━━━━━━

🤖 <b>Powered By</b>

MEHDI GOLD AI PRO
"""

                send_signal(message)

                print(f"{symbol}: Signal Sent")

            except Exception as e:

                print(f"{symbol}: ERROR -> {e}")

        time.sleep(SLEEP_TIME)


if __name__ == "__main__":

    print("MEHDI GOLD AI PRO STARTED")

    if SEND_START_MESSAGE:
        send_signal("✅ <b>MEHDI GOLD AI PRO V3 STARTED</b>")

    Thread(
        target=bot_loop,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
