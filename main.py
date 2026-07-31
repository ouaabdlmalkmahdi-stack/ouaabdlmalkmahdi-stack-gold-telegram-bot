import os
import time
from flask import Flask
from threading import Thread

from market import get_data
from strategy import analyze
from telegram_bot import send_signal

app = Flask(__name__)

@app.route("/")
def home():
    return "Gold Telegram Bot is Running!"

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

                signal = analyze(data)

                if signal:
                    message = f"""
🚀 GOLD SIGNAL

💰 Symbol: {symbol}

📊 Signal: {signal['signal']}

💵 Entry: {signal['price']}

🎯 TP1: {signal['tp1']}

🎯 TP2: {signal['tp2']}

🛑 SL: {signal['sl']}

🔥 Confidence: {signal['confidence']}

🤖 AI Trading Bot
"""

                    send_signal(message)

            except Exception as e:
                print(e)

        time.sleep(300)

if __name__ == "__main__":
    
    send_signal("✅ Bot Started Successfully")

    Thread(target=bot_loop).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
