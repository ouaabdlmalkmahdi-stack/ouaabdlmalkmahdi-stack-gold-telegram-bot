import requests

from config import BOT_TOKEN, CHAT_ID


URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"


def send_signal(message):

    try:

        data = {

            "chat_id": CHAT_ID,

            "text": message,

            "parse_mode": "HTML",

            "disable_web_page_preview": True

        }

        response = requests.post(
            URL,
            json=data,
            timeout=20
        )

        if response.status_code != 200:

            print("Telegram Error:", response.text)

        return response.json()

    except Exception as e:

        print("Telegram Exception:", e)

        return None
