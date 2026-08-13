import requests

from config import BOT_TOKEN, CHAT_ID


TELEGRAM_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"


def _compact_message(message):
    """
    Keep the Telegram notifications short.
    The long startup message created by main.py is replaced with
    a compact online notification. Other messages are left unchanged.
    """
    if not message:
        return message

    text = str(message)

    # main.py currently sends a long startup message beginning with this text.
    if "MEHDI GOLD AI PRO V5 - انطلق" in text:
        return "🤖 <b>MEHDI GOLD AI PRO</b>\n🟢 البوت خدام | XAU/USD"

    return text


def send_signal(message):
    """Send a compact Telegram message without changing trading logic."""

    if not BOT_TOKEN or not CHAT_ID:
        print("❌ Telegram: BOT_TOKEN or CHAT_ID missing")
        return False

    try:
        payload = {
            "chat_id": CHAT_ID,
            "text": _compact_message(message),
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

        print(f"❌ Telegram Error {response.status_code}: {response.text}")
        return False

    except requests.RequestException as e:
        print(f"❌ Telegram connection error: {e}")
        return False

    except Exception as e:
        print(f"❌ Telegram error: {e}")
        return False
