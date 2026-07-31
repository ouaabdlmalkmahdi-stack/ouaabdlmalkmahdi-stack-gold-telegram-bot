import os
import time
from threading import Thread
from flask import Flask

from market import get_data
from strategy import analyze
from telegram_bot import send_signal
from memory import is_new_signal

app = Flask(__name__)


@app.route("/")
def home():
    return "MEHDI GOLD AI BOT IS RUNNING"


def bot_loop():

    symbols = [
        "XAU/USD",
        "BTC/USD",
        "ETH/USD",
        "EUR/USD"
    ]

    while True:

        for symbol in symbols:

            try:

                data = get_data(symbol)

                if data is None:
                    continue

                signal = analyze(data)

                if signal is None:
                    continue

                if not is_new_signal(symbol, signal["signal"]):
                    continue

                message = f"""
🚨 <b>MEHDI GOLD SIGNALS PRO</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>PAIR:</b> {symbol}

📈 <b>SIGNAL:</b> {signal['signal']}

💵 <b>ENTRY:</b> {signal['price']}

🎯 <b>TP1:</b> {signal['tp1']}

🎯 <b>TP2:</b> {signal['tp2']}

🎯 <b>TP3:</b> {signal['tp3']}

🛑 <b>STOP LOSS:</b> {signal['sl']}

📊 <b>CONFIDENCE:</b> {signal['confidence']}

⚠️ <b>Risk:</b> 1% Per Trade

🤖 <b>MEHDI GOLD AI</b>
"""

                send_signal(message)

            except Exception as e:
                print("ERROR:", e)

        time.sleep(300)


if __name__ == "__main__":

    if not os.path.exists("started.txt"):
        send_signal("✅ Bot Started Successfully")
        open("started.txt", "w").close()

    Thread(target=bot_loop, daemon=True).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
