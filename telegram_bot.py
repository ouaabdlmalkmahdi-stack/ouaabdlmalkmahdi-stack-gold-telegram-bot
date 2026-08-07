# -*- coding: utf-8 -*-
import requests

from config import BOT_TOKEN, CHAT_ID

# ==========================================
# TELEGRAM API
# ==========================================

URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

# ==========================================
# SEND SIGNAL
# ==========================================

def send_signal(message):
    """
    Send a Telegram message using an explicit UTF-8 JSON body.
    This prevents Arabic/emoji mojibake such as Ø§Ù... or â...
    """
    try:
        import json

        payload = {
            "chat_id": CHAT_ID,
            "text": str(message),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        # Explicit UTF-8 encoding instead of relying on an implicit codec.
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        response = requests.post(
            URL,
            data=body,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
            },
            timeout=10,
        )

        if response.status_code == 200:
            print("✅ Signal Sent")
            return True

        print("❌ Telegram Error")
        print(response.text)
        return False

    except Exception as e:
        print(f"Telegram Exception: {e}")
        return False


# ==========================================
# SEND START MESSAGE
# ==========================================

def send_start():

    message = """
🤖 <b>MEHDI GOLD AI PRO V4</b>

━━━━━━━━━━━━━━━━━━

✅ Bot Started Successfully

📊 Pair : XAU/USD

⏱ Timeframe : M5

🟢 Status : ONLINE

━━━━━━━━━━━━━━━━━━

Powered By MEHDI
"""

    return send_signal(message)


# ==========================================
# SEND ERROR
# ==========================================

def send_error(error):

    message = f"""
⚠️ <b>BOT ERROR</b>

━━━━━━━━━━━━━━━━━━

<code>{error}</code>

━━━━━━━━━━━━━━━━━━
"""

    return send_signal(message)
