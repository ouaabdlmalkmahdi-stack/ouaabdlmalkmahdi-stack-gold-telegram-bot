# -*- coding: utf-8 -*-

import json
import time
import requests
import html

from config import BOT_TOKEN, CHAT_ID

# ============================================================

# TELEGRAM CONFIG

# ============================================================

API_URL = (
f"https://api.telegram.org/bot{BOT_TOKEN}"
)

SEND_URL = f"{API_URL}/sendMessage"

# ============================================================

# TELEGRAM HEALTH CHECK

# ============================================================

def check_telegram():
"""Check Telegram token before sending messages."""

```
if not BOT_TOKEN:
    print("❌ Telegram: BOT_TOKEN missing")
    return False

if not CHAT_ID:
    print("❌ Telegram: CHAT_ID missing")
    return False

try:
    response = requests.get(
        f"{API_URL}/getMe",
        timeout=10
    )

    if response.status_code != 200:
        print(
            f"❌ Telegram token error "
            f"HTTP {response.status_code}: "
            f"{response.text}"
        )
        return False

    data = response.json()

    if not data.get("ok"):
        print(
            f"❌ Telegram getMe error: "
            f"{data}"
        )
        return False

    bot = data.get("result", {})

    print(
        f"✅ Telegram connected: "
        f"@{bot.get('username', 'unknown')}"
    )

    return True

except Exception as e:
    print(
        f"❌ Telegram connection error: {e}"
    )
    return False
```

# ============================================================

# SEND MESSAGE

# ============================================================

def send_signal(message):
"""
Send Telegram message.

```
First tries HTML.
If Telegram rejects HTML formatting,
automatically retries as plain text.
"""

if not BOT_TOKEN:
    print("❌ Telegram: BOT_TOKEN missing")
    return False

if not CHAT_ID:
    print("❌ Telegram: CHAT_ID missing")
    return False

if message is None:
    return False

message = str(message).strip()

if not message:
    print("❌ Telegram: empty message")
    return False

# --------------------------------------------------------
# HTML MESSAGE
# --------------------------------------------------------

payload = {
    "chat_id": str(CHAT_ID),
    "text": message,
    "parse_mode": "HTML",
    "disable_web_page_preview": True,
}

try:

    response = requests.post(
        SEND_URL,
        data=json.dumps(
            payload,
            ensure_ascii=False
        ).encode("utf-8"),
        headers={
            "Content-Type":
                "application/json; charset=utf-8",
            "Accept":
                "application/json",
        },
        timeout=15,
    )

    if response.status_code == 200:

        data = response.json()

        if data.get("ok"):
            print("✅ Telegram: message sent")
            return True

    # ----------------------------------------------------
    # HTML ERROR
    # ----------------------------------------------------

    print(
        f"⚠️ Telegram HTML error "
        f"HTTP {response.status_code}: "
        f"{response.text}"
    )

    # ----------------------------------------------------
    # RETRY WITHOUT HTML
    # ----------------------------------------------------

    plain_text = html.unescape(message)

    # Remove common HTML tags
    import re

    plain_text = re.sub(
        r"<[^>]+>",
        "",
        plain_text
    )

    plain_payload = {
        "chat_id": str(CHAT_ID),
        "text": plain_text,
        "disable_web_page_preview": True,
    }

    retry = requests.post(
        SEND_URL,
        data=json.dumps(
            plain_payload,
            ensure_ascii=False
        ).encode("utf-8"),
        headers={
            "Content-Type":
                "application/json; charset=utf-8",
            "Accept":
                "application/json",
        },
        timeout=15,
    )

    if retry.status_code == 200:

        data = retry.json()

        if data.get("ok"):
            print(
                "✅ Telegram: "
                "message sent without HTML"
            )
            return True

    print(
        f"❌ Telegram Error "
        f"HTTP {retry.status_code}: "
        f"{retry.text}"
    )

    return False

except requests.exceptions.Timeout:
    print(
        "❌ Telegram Error: request timeout"
    )
    return False

except requests.exceptions.ConnectionError as e:
    print(
        f"❌ Telegram Connection Error: {e}"
    )
    return False

except Exception as e:
    print(
        f"❌ Telegram Exception: {e}"
    )
    return False
```

# ============================================================

# START MESSAGE

# ============================================================

def send_start():

```
message = """
```

🤖 <b>MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━

✅ <b>BOT ONLINE</b>

🥇 XAU/USD
⏱ M5 Entry
📊 M15 Confirmation

🟢 Telegram: Connected

━━━━━━━━━━━━━━━━━━

🤖 MEHDI GOLD AI PRO
"""

```
return send_signal(message)
```

# ============================================================

# ERROR MESSAGE

# ============================================================

def send_error(error):

```
safe_error = html.escape(
    str(error)
)

message = f"""
```

⚠️ <b>BOT ERROR</b>

━━━━━━━━━━━━━━━━━━

<code>{safe_error}</code>

━━━━━━━━━━━━━━━━━━

🤖 MEHDI GOLD AI PRO
"""

```
return send_signal(message)
```

# ============================================================

# TEST

# ============================================================

if **name** == "**main**":

```
print("=" * 45)
print("TELEGRAM TEST")
print("=" * 45)

if check_telegram():

    time.sleep(1)

    if send_start():
        print("✅ Telegram test successful")
    else:
        print("❌ Telegram test failed")

else:
    print("❌ Telegram configuration failed")
```
