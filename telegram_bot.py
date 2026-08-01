import requests
import time

from config import (
    BOT_TOKEN,
    CHAT_ID
)

# =====================================================
# TELEGRAM URL
# =====================================================

URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"


# =====================================================
# SEND MESSAGE
# =====================================================

def send_signal(message):

    payload = {

        "chat_id": CHAT_ID,

        "text": message,

        "parse_mode": "HTML",

        "disable_web_page_preview": True

    }

    for attempt in range(3):

        try:

            response = requests.post(
                URL,
                json=payload,
                timeout=15
            )

            if response.status_code == 200:

                print("Telegram : Message Sent")

                return True

            print("Telegram Error :", response.text)

            time.sleep(2)

        except Exception as e:

            print("Telegram Exception :", e)

            time.sleep(2)

    return False


# =====================================================
# START MESSAGE
# =====================================================

def send_start_message():

    message = """
🤖 <b>MEHDI GOLD AI PRO V4</b>

━━━━━━━━━━━━━━━━━━━━━━

✅ Bot Started Successfully

🥇 Symbol : XAU/USD

⏰ TimeFrame : M5

📊 Confirmation : M15

⚠️ Risk : 1%

🎯 RR : 1 : 3

━━━━━━━━━━━━━━━━━━━━━━

🚀 Ready For Trading...
"""

    return send_signal(message)
