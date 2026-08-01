import requests
from config import TELEGRAM_TOKEN, CHAT_ID

# ==========================================
# TELEGRAM API
# ==========================================

URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

# ==========================================
# SEND SIGNAL
# ==========================================

def send_signal(message):

    try:

        payload = {
            "chat_id": CHAT_ID,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }

        response = requests.post(
            URL,
            json=payload,
            timeout=10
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
