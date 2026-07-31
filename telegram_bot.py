import requests
from config import BOT_TOKEN, CHAT_ID


BASE_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"


def send_signal(message):

    try:

        requests.post(
            BASE_URL,
            data={
                "chat_id": CHAT_ID,
                "text": message,
                "parse_mode": "HTML"
            },
            timeout=15
        )

    except Exception as e:
        print("Telegram Error:", e)
