import requests

from config import BOT_TOKEN, CHAT_ID


def send_signal(message):

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    payload = {

        "chat_id": CHAT_ID,

        "text": message,

        "parse_mode": "HTML",

        "disable_web_page_preview": True

    }

    try:

        r = requests.post(
            url,
            json=payload,
            timeout=10
        )

        print("Telegram:", r.status_code)

        return True

    except Exception as e:

        print("Telegram Error:", e)

        return False
