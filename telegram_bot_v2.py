import re
import threading
import time
import requests

from config import BOT_TOKEN, CHAT_ID

TELEGRAM_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
GET_UPDATES_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
DELETE_WEBHOOK_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/deleteWebhook"

_listener_started = False
_listener_lock = threading.Lock()


def _send_text(chat_id, text):
    if not BOT_TOKEN or not chat_id:
        return False
    try:
        r = requests.post(
            TELEGRAM_URL,
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                  "disable_web_page_preview": True},
            timeout=15,
        )
        return r.status_code == 200
    except requests.RequestException as e:
        print(f"❌ Telegram send error: {e}")
        return False


def _clean(text):
    return re.sub(r"<[^>]+>", "", str(text or "")).replace("**", "")


def _compact_signal(message):
    text = _clean(message)
    if re.search(r"\bBUY\b|شراء", text, re.I):
        side, emoji = "BUY", "🟢"
    elif re.search(r"\bSELL\b|بيع", text, re.I):
        side, emoji = "SELL", "🔴"
    else:
        return None
    if not re.search(r"XAU\s*/?\s*USD", text, re.I):
        return None

    def val(label):
        m = re.search(rf"{label}\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)", text, re.I)
        return m.group(1) if m else None

    entry = val(r"(?:سعر\s+الدخول|Entry)")
    sl = val(r"(?:وقف\s+الخسارة|SL)")
    tp1 = val(r"(?:الهدف\s*1|TP1)")
    tp2 = val(r"(?:الهدف\s*2|TP2)")
    tp3 = val(r"(?:الهدف\s*3|TP3)")
    if not all([entry, sl, tp1, tp2, tp3]):
        return None

    confidence = val(r"(?:نسبة\s+الثقة|Confidence|Quality)")
    lot = val(r"(?:حجم\s+اللوت|Lot)")
    lines = [
        f"{emoji} <b>{side} XAU/USD</b>", "",
        f"Entry  {entry}", f"SL     {sl}",
        f"TP1    {tp1}", f"TP2    {tp2}", f"TP3    {tp3}",
    ]
    meta = []
    if confidence:
        meta.append(f"Quality {confidence}%")
    if lot:
        meta.append(f"{lot} Lot")
    if meta:
        lines += ["", "⭐ " + " • ".join(meta)]
    return "\n".join(lines)


def _compact_message(message):
    text = _clean(message)
    if "MEHDI GOLD AI PRO V5 - انطلق" in text:
        return "🤖 <b>MEHDI GOLD AI PRO</b>\n🟢 البوت خدام | XAU/USD"
    compact = _compact_signal(message)
    return compact if compact else message


def send_signal(message):
    if not BOT_TOKEN or not CHAT_ID:
        print("❌ Telegram: BOT_TOKEN or CHAT_ID missing")
        return False
    try:
        r = requests.post(
            TELEGRAM_URL,
            json={"chat_id": CHAT_ID, "text": _compact_message(message),
                  "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
        if r.status_code == 200:
            print("✅ Telegram message sent")
            return True
        print(f"❌ Telegram Error {r.status_code}: {r.text}")
        return False
    except requests.RequestException as e:
        print(f"❌ Telegram connection error: {e}")
        return False
    except Exception as e:
        print(f"❌ Telegram error: {e}")
        return False


def _authorized(chat_id):
    return str(chat_id) == str(CHAT_ID)


def _get_active_trade():
    try:
        import main
        return getattr(main, "active_trade", None)
    except Exception as e:
        print(f"❌ Active trade read error: {e}")
        return None


def _get_current_price():
    try:
        import main
        symbols = getattr(main, "SYMBOLS", ["XAU/USD"])
        symbol = symbols[0] if symbols else "XAU/USD"
        get_data = getattr(main, "get_data", None)
        if not get_data:
            return None
        df5 = get_data(symbol, "5min")
        if df5 is None or len(df5) == 0:
            return None
        return float(df5["close"].iloc[-1])
    except Exception as e:
        print(f"❌ Price read error: {e}")
        return None


def _n(value):
    try:
        return f"{float(value):.2f}"
    except Exception:
        return str(value)


def _trade_status_text():
    trade = _get_active_trade()
    if not trade:
        return "⚪ <b>NO ACTIVE TRADE</b>\n🤖 Bot: 🟢 ONLINE\nXAU/USD"

    direction = str(trade.get("signal", trade.get("direction", ""))).upper()
    emoji = "🟢" if direction == "BUY" else "🔴"
    entry = float(trade.get("entry_price", trade.get("entry", 0)))
    sl = float(trade.get("sl", 0))
    tp1 = float(trade.get("tp1", 0))
    tp2 = float(trade.get("tp2", 0))
    tp3 = float(trade.get("tp3", 0))
    current = _get_current_price()

    if current is not None:
        pnl_points = current - entry if direction == "BUY" else entry - current
        lot = float(trade.get("lot", 0.01))
        pnl_usd = pnl_points * lot * 100
        pnl_line = f"{'📈' if pnl_points >= 0 else '📉'} {pnl_points:+.2f} pts • {pnl_usd:+.2f}$"
        now_line = f"Now    {_n(current)}"
    else:
        pnl_line, now_line = "⏳ Price unavailable", "Now    --"

    if trade.get("tp3_hit"):
        stage = "TP3 ✅"
    elif trade.get("tp2_hit"):
        stage = "TP2 ✅ • 30% remaining"
    elif trade.get("tp1_hit"):
        stage = "TP1 ✅ • SL → BE"
    else:
        stage = "TP1 ⏳"

    return (
        f"{emoji} <b>{direction} XAU/USD</b>\n"
        f"Entry  {_n(entry)}\n{now_line}\n"
        f"SL     {_n(sl)}\nTP1    {_n(tp1)}\n"
        f"TP2    {_n(tp2)}\nTP3    {_n(tp3)}\n\n"
        f"🎯 {stage}\n{pnl_line}"
    )


def _handle_command(chat_id, text):
    command = text.strip().split()[0].lower()
    if command.startswith("/status") or command.startswith("/trade"):
        _send_text(chat_id, _trade_status_text())
    elif command.startswith("/price"):
        price = _get_current_price()
        _send_text(chat_id, f"💵 <b>XAU/USD</b>\n{price:.2f}" if price is not None
                   else "⏳ XAU/USD price unavailable")
    elif command.startswith("/help") or command.startswith("/start"):
        _send_text(
            chat_id,
            "🤖 <b>MEHDI GOLD AI PRO</b>\n\n"
            "/status — حالة الصفقة\n"
            "/trade — حالة الصفقة\n"
            "/price — السعر الحالي",
        )


def _prepare_polling():
    try:
        r = requests.post(
            DELETE_WEBHOOK_URL,
            json={"drop_pending_updates": False},
            timeout=15,
        )
        if r.status_code == 200:
            print("✅ Telegram polling mode ready")
            return True
        print(f"⚠️ Telegram deleteWebhook: {r.status_code}: {r.text}")
        return False
    except requests.RequestException as e:
        print(f"⚠️ Telegram webhook cleanup error: {e}")
        return False


def _telegram_listener():
    offset = None
    _prepare_polling()
    print("📡 Telegram command listener started")

    while True:
        try:
            params = {"timeout": 25, "allowed_updates": ["message"]}
            if offset is not None:
                params["offset"] = offset

            r = requests.get(GET_UPDATES_URL, params=params, timeout=35)

            if r.status_code == 409:
                print("⚠️ Telegram 409: another polling instance is using this bot token.")
                print("⚠️ Keep only ONE running Railway service/deployment with this BOT_TOKEN.")
                time.sleep(10)
                continue

            if r.status_code != 200:
                print(f"❌ Telegram getUpdates: {r.status_code}: {r.text}")
                time.sleep(5)
                continue

            for update in r.json().get("result", []):
                offset = update["update_id"] + 1
                message = update.get("message", {})
                chat_id = message.get("chat", {}).get("id")
                text = message.get("text", "")
                if chat_id and text and _authorized(chat_id) and text.startswith("/"):
                    _handle_command(chat_id, text)

        except requests.RequestException as e:
            print(f"❌ Telegram listener connection error: {e}")
            time.sleep(5)
        except Exception as e:
            print(f"❌ Telegram listener error: {e}")
            time.sleep(5)


def start_command_listener():
    global _listener_started
    with _listener_lock:
        if _listener_started:
            return
        if not BOT_TOKEN or not CHAT_ID:
            print("⚠️ Telegram command listener not started: BOT_TOKEN or CHAT_ID missing")
            return
        _listener_started = True
        threading.Thread(
            target=_telegram_listener,
            name="telegram-command-listener",
            daemon=True,
        ).start()
