import re
import requests

from config import BOT_TOKEN, CHAT_ID


TELEGRAM_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"


def _clean(text):
    """Remove Markdown/HTML formatting markers from incoming messages."""
    text = str(text or "")
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("**", "")
    return text


def _compact_signal(message):
    """
    Convert the existing long trade notification into a short Telegram format.
    Trading logic is NOT changed; only the displayed message is changed.
    """
    text = _clean(message)

    # BUY / SELL
    side = None
    if re.search(r"\bBUY\b|شراء", text, re.IGNORECASE):
        side = "BUY"
        emoji = "🟢"
    elif re.search(r"\bSELL\b|بيع", text, re.IGNORECASE):
        side = "SELL"
        emoji = "🔴"

    # Only compact actual trade messages.
    if not side or not re.search(r"XAU\s*/?\s*USD", text, re.IGNORECASE):
        return None

    def price(label):
        patterns = [
            rf"{label}\s*[:：]\s*([0-9]+(?:\.[0-9]+)?)",
        ]
        for pattern in patterns:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                return m.group(1)
        return None

    entry = price(r"(?:سعر\s+الدخول|Entry)")
    sl = price(r"(?:وقف\s+الخسارة|SL)")
    tp1 = price(r"(?:الهدف\s*1|TP1)")
    tp2 = price(r"(?:الهدف\s*2|TP2)")
    tp3 = price(r"(?:الهدف\s*3|TP3)")

    confidence = None
    m = re.search(r"(?:نسبة\s+الثقة|Confidence|Quality)\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)\s*%?", text, re.IGNORECASE)
    if m:
        confidence = m.group(1)

    lot = None
    m = re.search(r"(?:حجم\s+اللوت|Lot)\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)", text, re.IGNORECASE)
    if m:
        lot = m.group(1)

    # If the expected trade fields are missing, don't destroy the original message.
    if not all([entry, sl, tp1, tp2, tp3]):
        return None

    lines = [
        f"{emoji} {side} XAU/USD",
        "",
        f"Entry  {entry}",
        f"SL     {sl}",
        f"TP1    {tp1}",
        f"TP2    {tp2}",
        f"TP3    {tp3}",
        "",
    ]

    quality_parts = []
    if confidence:
        quality_parts.append(f"Quality {confidence}%")
    if lot:
        quality_parts.append(f"{lot} Lot")

    if quality_parts:
        lines.append("⭐ " + " • ".join(quality_parts))

    return "\n".join(lines)


def _compact_message(message):
    """Return a compact Telegram notification where applicable."""
    text = _clean(message)

    # Short startup message.
    if "MEHDI GOLD AI PRO V5 - انطلق" in text:
        return "🤖 <b>MEHDI GOLD AI PRO</b>\n🟢 البوت خدام | XAU/USD"

    # Short trade message.
    compact = _compact_signal(message)
    if compact:
        return compact

    # Leave other notifications unchanged.
    return message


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
