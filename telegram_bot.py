import requests

from config import BOT_TOKEN, CHAT_ID


TELEGRAM_URL = (
    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
)


def send_signal(message):
    """Send a message to Telegram."""

    if not BOT_TOKEN or not CHAT_ID:
        print("❌ Telegram: BOT_TOKEN or CHAT_ID missing")
        return False

    try:
        payload = {
            "chat_id": CHAT_ID,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        response = requests.post(
            TELEGRAM_URL,
            json=payload,
            timeout=15,
        )

        if response.status_code == 200:
            print("✅ Telegram message sent")
            return True

        print(
            f"❌ Telegram Error "
            f"{response.status_code}: {response.text}"
        )

        return False

    except requests.RequestException as e:
        print(f"❌ Telegram connection error: {e}")
        return False

    except Exception as e:
        print(f"❌ Telegram error: {e}")
        return False
