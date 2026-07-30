import os
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")


@app.route("/")
def home():
    return "Gold Telegram Bot is Online ✅"


@app.route("/signal", methods=["POST"])
def signal():

    data = request.get_json()

    symbol = data.get("symbol", "Unknown")
    side = data.get("side", "BUY")
    entry = data.get("entry", "Market")
    sl = data.get("sl", "-")
    tp = data.get("tp", "-")
    timeframe = data.get("timeframe", "15M")

    message = f"""
🚨 NEW SIGNAL

📊 Pair : {symbol}

📈 Type : {side}

💰 Entry : {entry}

🎯 Take Profit : {tp}

🛑 Stop Loss : {sl}

⏰ TimeFrame : {timeframe}
"""

    requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "text": message
        }
    )

    return jsonify({"status": "success"})


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
