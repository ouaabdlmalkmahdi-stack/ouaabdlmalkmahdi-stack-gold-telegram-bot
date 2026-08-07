import os
import time
import json
import traceback
from threading import Thread
from datetime import datetime, date, timedelta, timezone
from flask import Flask, request, jsonify

from config import (
    SYMBOLS,
    SYMBOL_CONFIG,
    SLEEP_TIME,
    SEND_START_MESSAGE,
    MAX_TRADE_MINUTES,
    SIGNAL_COOLDOWN_MINUTES,
    CONFIRM_TIMEFRAME,
    SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS,
    LOT_START, PROFIT_TO_UPGRADE,
    DAILY_TARGET_USD,
    ACCOUNT_BALANCE,
    USE_NEWS_FILTER,
    CLOSE_ALERT_ENABLED,
    CLOSE_TIME,
    ALERT_MINUTES_BEFORE,
    LOSS_ALERT_ENABLED,
    LOSS_ALERT_PERCENT,
    LOSS_ALERT_URGENT,
)
from market import get_data
from strategy import analyze, check_exit, format_close_signal
from telegram_bot import send_signal
from memory import is_new_signal, reset_memory
from risk import trade_info, get_tier_info
from logger import save_trade, total_trades
from news import is_safe_to_trade, get_upcoming_news, format_news_alert, format_trade_blocked

app = Flask(__name__)

# =====================================================
# STATE
# =====================================================

import os, json

TRADE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "active_trade.json")

def save_active_trade(trade):
    try:
        with open(TRADE_FILE, "w") as f:
            json.dump(trade, f, default=str)
    except Exception as e:
        print(f"Save trade error: {e}")

def load_active_trade():
    try:
        if os.path.exists(TRADE_FILE):
            with open(TRADE_FILE, "r") as f:
                return json.load(f)
    except Exception as e:
        print(f"Load trade error: {e}")
    return None

def clear_active_trade():
    try:
        if os.path.exists(TRADE_FILE):
            os.remove(TRADE_FILE)
    except Exception as e:
        print(f"Clear trade error: {e}")

active_trade = load_active_trade()
last_signal_time = None
time_warning_sent = False
loss_alert_sent = False
loss_urgent_sent = False
total_profit = 0.0
daily_profit = 0.0
current_day = None
last_news_alert_time = None
last_close_alert_key = None
bot_errors = 0
last_error_time = None


# =====================================================
# API HELPER FUNCTIONS
# =====================================================

def get_active_trade():
    return active_trade

def set_active_trade(trade):
    global active_trade
    active_trade = trade

def reset_trade_flags():
    global time_warning_sent, loss_alert_sent, loss_urgent_sent
    time_warning_sent = False
    loss_alert_sent = False
    loss_urgent_sent = False

# Register API endpoints
@app.route("/api/status", methods=["GET"])
def api_status():
    try:
        return jsonify({
            "status": "online",
            "bot": "MEHDI GOLD AI PRO V5",
            "symbol": SYMBOLS[0] if SYMBOLS else "XAU/USD",
            "active_trade": get_active_trade(),
            "daily_profit": round(daily_profit, 2),
            "total_profit": round(total_profit, 2),
            "bot_errors": bot_errors,
            "last_error_time": last_error_time,
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/api/trade", methods=["GET"])
def api_trade():
    try:
        trade = get_active_trade()
        return jsonify({"active": trade is not None, "trade": trade}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/trade/reset", methods=["POST"])
def api_trade_reset():
    try:
        set_active_trade(None)
        clear_active_trade()
        reset_trade_flags()
        return jsonify({"success": True, "message": "Active trade reset"}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500



@app.route("/")
def home():
    return "MEHDI GOLD AI PRO V5 ONLINE"


# =====================================================
# P&L CONVERTER
# =====================================================

def pnl_to_money(pnl_points, lot):
    return pnl_points * lot * 100


def money_to_mad(usd):
    return usd * 10


# =====================================================
# SEND NEWS ALERT
# =====================================================

def check_and_send_news_alert():
    global last_news_alert_time

    try:
        upcoming = get_upcoming_news(hours=3)

        for news in upcoming:
            if news["impact"] != "High":
                continue

            if 55 <= news["minutes_until"] <= 65:
                alert_key = f"{news['title']}_{news['date'].strftime('%Y%m%d%H%M')}"
                if last_news_alert_time != alert_key:
                    last_news_alert_time = alert_key
                    msg = format_news_alert([news])
                    if msg:
                        send_signal(msg)
                        print(f"News alert sent: {news['title']}")
    except Exception as e:
        print(f"News alert error: {e}")


# =====================================================
# CLOSE TIME ALERT - ØªÙØ¨ÙÙ ÙÙØª Ø§ÙØ¥ØºÙØ§Ù
# =====================================================

def check_close_time_alert():
    global last_close_alert_key

    if not CLOSE_ALERT_ENABLED:
        return

    try:
        now = datetime.now(timezone.utc) + timedelta(hours=1)

        close_h, close_m = map(int, CLOSE_TIME.split(":"))
        close_dt = now.replace(hour=close_h, minute=close_m, second=0, microsecond=0)

        diff_minutes = (close_dt - now).total_seconds() / 60

        if diff_minutes < 0:
            return

        for alert_min in ALERT_MINUTES_BEFORE:
            if alert_min - 1 <= diff_minutes <= alert_min + 0.5:
                alert_key = f"close_alert_{now.strftime('%Y%m%d')}_{alert_min}"
                if last_close_alert_key != alert_key:
                    last_close_alert_key = alert_key

                    pnl_text = ""
                    if active_trade:
                        df5 = get_data(SYMBOLS[0], "5min")
                        if df5 is not None:
                            current_price = float(df5["close"].iloc[-1])
                            entry = active_trade["entry_price"]
                            lot = active_trade.get("lot", LOT_START)

                            if active_trade["signal"] == "BUY":
                                pnl_pts = current_price - entry
                            else:
                                pnl_pts = entry - current_price

                            pnl_usd = pnl_to_money(pnl_pts, lot)
                            pnl_mad = money_to_mad(pnl_usd)
                            sign = "+" if pnl_usd >= 0 else ""

                            direction = "Ø´Ø±Ø§Ø¡" if active_trade["signal"] == "BUY" else "Ø¨ÙØ¹"

                            pnl_text = f"""
ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ© Ø§ÙØ­Ø§ÙÙØ©:</b>

ð {direction} @ {entry:.2f}$

ðµ Ø§ÙØ³Ø¹Ø±: {current_price:.2f}$

ð° Ø§ÙØ±Ø¨Ø­/Ø§ÙØ®Ø³Ø§Ø±Ø©: {sign}{pnl_usd:.2f}$ / {sign}{pnl_mad:.0f} Ø¯Ø±ÙÙ

"""
                    
                    if alert_min >= 60:
                        emoji = "â°"
                        urgency = "Ø¨Ø§ÙÙ ÙÙØªØ Ø­Ø¶Ø± Ø±Ø§Ø³Ù"
                    elif alert_min >= 30:
                        emoji = "â°"
                        urgency = "ÙØ±Ø¨ Ø§ÙÙÙØªØ ØªØ³Ø¯Ø§"
                    elif alert_min >= 15:
                        emoji = "â ï¸"
                        urgency = "ÙØ±Ø§Ø¨Øª Ø¨Ø²Ø§ÙØ Ø³Ø¯ Ø¯Ø§Ø¨Ø§"
                    else:
                        emoji = "ð¨"
                        urgency = "Ø³Ø¯ ÙÙØ±Ø§Ù! Ø¢Ø®Ø± ÙØ±ØµØ©"

                    msg = f"""{emoji} <b>ØªÙØ¨ÙÙ ÙÙØª Ø§ÙØ¥ØºÙØ§Ù</b>

ââââââââââââââââââââ

ð <b>ÙÙØª Ø§ÙØ¥ØºÙØ§Ù:</b> {CLOSE_TIME} (ÙØ§Ø²Ø§Ø¨ÙØ§ÙÙØ§)

â³ <b>ÙØªØ¨ÙÙ:</b> {alert_min} Ø¯ÙÙÙØ©

ð¢ <b>{urgency}</b>
{pnl_text}
ââââââââââââââââââââ

ð Ø³Ø¯ ØµÙÙØ§ØªÙ ÙØ¨Ù {CLOSE_TIME}
ð Ø¥ÙØ§ Ø§ÙØ³ÙÙ ÙÙØ¯Ø¯Ø Ø³Ø¯ Ø­ØªÙ Ø¨Ù Ø®Ø³Ø§Ø±Ø© ØµØºÙØ±Ø©
ð Ø¥ÙØ§ Ø§ÙØµÙÙØ© Ø±Ø§Ø¨Ø­Ø©Ø Ø³Ø¯ ÙØ¶ÙÙ Ø§ÙØ£Ø±Ø¨Ø§Ø­

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
                    send_signal(msg)
                    print(f"â° Close alert sent: {alert_min} min before {CLOSE_TIME}")
                    break
    except Exception as e:
        print(f"Close time alert error: {e}")


# =====================================================
# LOSS ALERT - ØªÙØ¨ÙÙ Ø§ÙØ®Ø³Ø§Ø±Ø©
# =====================================================

def check_loss_alert(df5):
    global loss_alert_sent, loss_urgent_sent

    if not LOSS_ALERT_ENABLED or active_trade is None or df5 is None:
        return

    try:
        current_price = float(df5["close"].iloc[-1])
        entry = active_trade["entry_price"]
        lot = active_trade.get("lot", LOT_START)
        direction = active_trade["signal"]

        if direction == "BUY":
            loss_pts = entry - current_price
        else:
            loss_pts = current_price - entry

        if loss_pts <= 0:
            if loss_alert_sent or loss_urgent_sent:
                print(f"Loss alert reset - trade positive again")
            loss_alert_sent = False
            loss_urgent_sent = False
            return

        loss_percent = (loss_pts / SL_POINTS) * 100

        direction_ar = "Ø´Ø±Ø§Ø¡" if direction == "BUY" else "Ø¨ÙØ¹"
        pnl_pts = -loss_pts
        pnl_usd = pnl_to_money(pnl_pts, lot)
        pnl_mad = money_to_mad(pnl_usd)

        if loss_percent >= LOSS_ALERT_PERCENT and not loss_alert_sent:
            loss_alert_sent = True
            remaining_sl = SL_POINTS - loss_pts
            remaining_usd = remaining_sl * lot * 100

            msg = f"""â ï¸ <b>ØªÙØ¨ÙÙ Ø®Ø³Ø§Ø±Ø© - {LOSS_ALERT_PERCENT}% ÙÙ SL</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$

ðµ <b>Ø§ÙØ³Ø¹Ø± Ø§ÙØ­Ø§ÙÙ:</b> {current_price:.2f}$

ð <b>Ø§ÙØ®Ø³Ø§Ø±Ø©:</b> {loss_pts:.2f} ÙÙØ·Ø© / {pnl_usd:.2f}$ / {pnl_mad:.0f} Ø¯Ø±ÙÙ

ð <b>SL ÙØªØ¨ÙÙ:</b> {remaining_sl:.2f} ÙÙØ·Ø© / {remaining_usd:.2f}$

ââââââââââââââââââââ

â ï¸ <b>Ø§ÙØµÙÙØ© Ø¶Ø¹ÙÙØ©!</b>
ð ÙÙØ± ØªØ³Ø¯ ÙØ¯ÙÙØ§Ù ÙØ¨Ù ÙØ§ ØªÙØµÙ ÙÙ SL ÙØ§ÙÙ
ð Ø¥ÙØ§ Ø¨Ø§Ù ÙÙÙ Ø§ÙØ³ÙÙ ÙØ§Ø´Ù ÙØ²ÙØ§ÙØ Ø³Ø¯ Ø¯Ø§Ø¨Ø§
ð Ø§ÙØ®Ø³Ø§Ø±Ø© Ø¯Ø§Ø¨Ø§ Ø£ÙÙ ÙÙ SL ÙØ§ÙÙ

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)
            print(f"â ï¸ Loss alert sent: -{loss_percent:.0f}% of SL")

        if loss_percent >= LOSS_ALERT_URGENT and not loss_urgent_sent:
            loss_urgent_sent = True
            remaining_sl = SL_POINTS - loss_pts
            remaining_usd = remaining_sl * lot * 100

            msg = f"""ð¨ <b>ØªÙØ¨ÙÙ Ø­Ø±Ø¬ - {LOSS_ALERT_URGENT}% ÙÙ SL</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$

ðµ <b>Ø§ÙØ³Ø¹Ø± Ø§ÙØ­Ø§ÙÙ:</b> {current_price:.2f}$

ð <b>Ø§ÙØ®Ø³Ø§Ø±Ø©:</b> {loss_pts:.2f} ÙÙØ·Ø© / {pnl_usd:.2f}$ / {pnl_mad:.0f} Ø¯Ø±ÙÙ

ð <b>SL ÙØªØ¨ÙÙ:</b> {remaining_sl:.2f} ÙÙØ·Ø© / {remaining_usd:.2f}$

ââââââââââââââââââââ

ð¨ <b>Ø§ÙÙØ¶Ø¹ Ø­Ø±Ø¬!</b>
ð SL ÙØ±ÙØ¨ Ø¨Ø²Ø§Ù!
ð Ø³Ø¯ Ø¯Ø§Ø¨Ø§ ÙØ¶ÙÙ Ø§ÙÙÙ Ø¨ÙØ§ ÙØ¨Ù ÙØ§ ØªØ®Ø³Ø± SL ÙØ§ÙÙ
ð ÙÙ ÙÙØ·Ø© ÙØªÙØ²Ù = ÙØ«ÙØ± ÙÙ Ø§ÙÙÙÙØ³

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)
            print(f"ð¨ Urgent loss alert sent: -{loss_percent:.0f}% of SL")

    except Exception as e:
        print(f"Loss alert error: {e}")


# =====================================================
# CHECK ACTIVE TRADE
# =====================================================

def check_active_trade():
    global active_trade, last_signal_time, time_warning_sent, total_profit, daily_profit
    global loss_alert_sent, loss_urgent_sent

    if active_trade is None:
        return

    symbol = SYMBOLS[0]
    df5 = get_data(symbol, "5min")
    df15 = get_data(symbol, CONFIRM_TIMEFRAME)

    if df5 is None:
        return

    elapsed = (datetime.now() - datetime.fromisoformat(active_trade["entry_time"])).total_seconds() / 60
    remaining = MAX_TRADE_MINUTES - elapsed

    # â ï¸ ØªÙØ¨ÙÙ Ø§ÙØ®Ø³Ø§Ø±Ø©
    check_loss_alert(df5)

    if remaining <= 5 and remaining > 0 and not time_warning_sent:
        time_warning_sent = True

        current_pnl = 0
        try:
            current_price = float(df5["close"].iloc[-1])
            if active_trade["signal"] == "BUY":
                current_pnl = current_price - active_trade["entry_price"]
            else:
                current_pnl = active_trade["entry_price"] - current_price
        except:
            pass

        lot = active_trade.get("lot", LOT_START)
        current_usd = pnl_to_money(current_pnl, lot)
        current_mad = money_to_mad(current_usd)
        sign = "+" if current_usd >= 0 else ""

        direction_ar = "Ø´Ø±Ø§Ø¡" if active_trade["signal"] == "BUY" else "Ø¨ÙØ¹"

        msg = f"""â° <b>ØªÙØ¨ÙÙ ÙÙØª - Ø§ÙØµÙÙØ© ÙØ±Ø¨ Ø§ÙØ¥ØºÙØ§Ù</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {active_trade['entry_price']:.2f}$

â³ <b>ÙØªØ¨ÙÙ:</b> {remaining:.0f} Ø¯ÙÙÙØ©

ð° <b>P&L:</b> {sign}{current_usd:.2f}$ / {sign}{current_mad:.0f} Ø¯Ø±ÙÙ

ââââââââââââââââââââ

ð Ø§ÙØ¨ÙØª ØºØ§Ø¯Ù ÙØ³Ø¯ Ø§ÙØµÙÙØ© ØªÙÙØ§Ø¦ÙØ§Ù
ð Ø¥ÙØ§ Ø§ÙØµÙÙØ© Ø±Ø§Ø¨Ø­Ø©Ø ÙÙØ± ØªØ³Ø¯ ÙØ¯ÙÙØ§Ù
ð Ø¥ÙØ§ Ø®Ø§Ø³Ø±Ø©Ø Ø³Ø¯ ÙØ¨Ù ÙØ§ ØªÙØµÙ ÙÙ SL

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
        send_signal(msg)

    # Check TP/SL
    current_price = float(df5["close"].iloc[-1])
    entry = active_trade["entry_price"]
    sl = active_trade["sl"]
    tp1 = active_trade["tp1"]
    tp2 = active_trade["tp2"]
    tp3 = active_trade["tp3"]

    lot = active_trade.get("lot", LOT_START)
    direction = active_trade["signal"]
    direction_ar = "Ø´Ø±Ø§Ø¡" if direction == "BUY" else "Ø¨ÙØ¹"

    # SL Hit
    sl_hit = False
    if direction == "BUY" and current_price <= sl:
        sl_hit = True
    elif direction == "SELL" and current_price >= sl:
        sl_hit = True

    if sl_hit:
        pnl_pts = sl - entry if direction == "BUY" else entry - sl
        pnl_usd = pnl_to_money(pnl_pts, lot)
        pnl_mad = money_to_mad(pnl_usd)

        msg = f"""ð <b>ØªÙÙØ³ SL - ØµÙÙØ© ØªØ³Ø¯Ø§Øª</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$
ðµ <b>Ø³Ø¹Ø± Ø§ÙØ¥ØºÙØ§Ù:</b> {sl:.2f}$

ð <b>Ø§ÙØ®Ø³Ø§Ø±Ø©:</b> {pnl_usd:.2f}$ / {pnl_mad:.0f} Ø¯Ø±ÙÙ

ââââââââââââââââââââ

â Ø§ÙØµÙÙØ© Ø®Ø³Ø±Øª
ðª ØªØ¹Ø§ÙÙ ÙØ§ÙØªØ¸Ø± ÙØ±ØµØ© Ø¬Ø¯ÙØ¯Ø©

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
        send_signal(msg)

        daily_profit += pnl_usd
        total_profit += pnl_usd
        active_trade = None
        clear_active_trade()
        time_warning_sent = False
        loss_alert_sent = False
        loss_urgent_sent = False
        last_signal_time = datetime.now()
        return

    # TP checks
    tp1_hit = active_trade.get("tp1_hit", False)
    tp2_hit = active_trade.get("tp2_hit", False)
    tp3_hit = active_trade.get("tp3_hit", False)

    if not tp1_hit:
        tp1_reached = False
        if direction == "BUY" and current_price >= tp1:
            tp1_reached = True
        elif direction == "SELL" and current_price <= tp1:
            tp1_reached = True

        if tp1_reached:
            active_trade["tp1_hit"] = True
            tp1_hit = True

            pnl_pts = tp1 - entry if direction == "BUY" else entry - tp1
            pnl_usd = pnl_to_money(pnl_pts, lot)
            pnl_mad = money_to_mad(pnl_usd)

            msg = f"""â <b>Ø§ÙÙØ¯Ù 1 - TP1</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$
ðµ <b>Ø§ÙØ³Ø¹Ø±:</b> {current_price:.2f}$

ð¯ <b>Ø§ÙÙØ¯Ù 1:</b> {tp1:.2f}$

ð° <b>Ø§ÙØ±Ø¨Ø­:</b> +{pnl_usd:.2f}$ / +{pnl_mad:.0f} Ø¯Ø±ÙÙ

ââââââââââââââââââââ

ð SL ÙÙÙ ÙØ³Ø¹Ø± Ø§ÙØ¯Ø®ÙÙ (Break Even)
ð Ø§ÙØ¨ÙØª ÙÙØªÙ ÙØªØ§Ø¨Ø¹Ø© Ø§ÙÙØ¯Ù 2 Ù 3

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)

            # Move SL to break even
            if direction == "BUY":
                active_trade["sl"] = entry
            else:
                active_trade["sl"] = entry

    if not tp2_hit and tp1_hit:
        tp2_reached = False
        if direction == "BUY" and current_price >= tp2:
            tp2_reached = True
        elif direction == "SELL" and current_price <= tp2:
            tp2_reached = True

        if tp2_reached:
            active_trade["tp2_hit"] = True
            tp2_hit = True

            pnl_pts = tp2 - entry if direction == "BUY" else entry - tp2
            pnl_usd = pnl_to_money(pnl_pts, lot)
            pnl_mad = money_to_mad(pnl_usd)

            daily_profit += pnl_usd
            total_profit += pnl_usd

            msg = f"""ð¯ <b>Ø§ÙÙØ¯Ù 2 - TP2</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$
ðµ <b>Ø§ÙØ³Ø¹Ø±:</b> {current_price:.2f}$

ð¯ <b>Ø§ÙÙØ¯Ù 2:</b> {tp2:.2f}$

ð° <b>Ø§ÙØ±Ø¨Ø­:</b> +{pnl_usd:.2f}$ / +{pnl_mad:.0f} Ø¯Ø±ÙÙ

ð <b>Ø¥Ø¬ÙØ§ÙÙ Ø§ÙÙÙÙ:</b> {daily_profit:.2f}$

ââââââââââââââââââââ

â Ø±Ø¨Ø­ ÙÙØªØ§Ø²!
ð Ø§ÙØ¨ÙØª ÙÙØªÙ ÙØªØ§Ø¨Ø¹Ø© Ø§ÙÙØ¯Ù 3

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)

    if not tp3_hit and tp2_hit:
        tp3_reached = False
        if direction == "BUY" and current_price >= tp3:
            tp3_reached = True
        elif direction == "SELL" and current_price <= tp3:
            tp3_reached = True

        if tp3_reached:
            active_trade["tp3_hit"] = True
            tp3_hit = True

            pnl_pts = tp3 - entry if direction == "BUY" else entry - tp3
            pnl_usd = pnl_to_money(pnl_pts, lot)
            pnl_mad = money_to_mad(pnl_usd)

            daily_profit += pnl_usd
            total_profit += pnl_usd

            msg = f"""ð <b>Ø§ÙÙØ¯Ù 3 - TP3 - Ø±Ø¨Ø­ ÙØ§ÙÙ!</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$
ðµ <b>Ø§ÙØ³Ø¹Ø±:</b> {current_price:.2f}$

ð <b>Ø§ÙÙØ¯Ù 3:</b> {tp3:.2f}$

ð° <b>Ø§ÙØ±Ø¨Ø­:</b> +{pnl_usd:.2f}$ / +{pnl_mad:.0f} Ø¯Ø±ÙÙ

ð <b>Ø¥Ø¬ÙØ§ÙÙ Ø§ÙÙÙÙ:</b> {daily_profit:.2f}$

ââââââââââââââââââââ

ð Ø±Ø¨Ø­ ÙØ§ÙÙ! ØµÙÙØ© ÙØ«Ø§ÙÙØ©
â Ø§ÙØµÙÙØ© ØªØ³Ø¯Ø§Øª ØªÙÙØ§Ø¦ÙØ§Ù

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)

            active_trade = None
            clear_active_trade()
            time_warning_sent = False
            loss_alert_sent = False
            loss_urgent_sent = False
            last_signal_time = datetime.now()
            return

    # Max time - close trade
    if remaining <= 0:
        pnl_pts = 0
        if direction == "BUY":
            pnl_pts = current_price - entry
        else:
            pnl_pts = entry - current_price

        pnl_usd = pnl_to_money(pnl_pts, lot)
        pnl_mad = money_to_mad(pnl_usd)
        sign = "+" if pnl_usd >= 0 else ""

        if tp1_hit and not tp2_hit:
            close_reason = "Ø§ÙØªÙÙ Ø§ÙÙÙØª - TP1 ØªØ­ÙÙ"
        elif tp2_hit and not tp3_hit:
            close_reason = "Ø§ÙØªÙÙ Ø§ÙÙÙØª - TP2 ØªØ­ÙÙ"
        elif tp3_hit:
            close_reason = "Ø§ÙØªÙÙ Ø§ÙÙÙØª - TP3 ØªØ­ÙÙ"
        else:
            close_reason = "Ø§ÙØªÙÙ Ø§ÙÙÙØª"

        msg = f"""â° <b>Ø¥ØºÙØ§Ù Ø§ÙØµÙÙØ© - {close_reason}</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØµÙÙØ©:</b> {direction_ar} @ {entry:.2f}$
ðµ <b>Ø³Ø¹Ø± Ø§ÙØ¥ØºÙØ§Ù:</b> {current_price:.2f}$

ð° <b>P&L:</b> {sign}{pnl_usd:.2f}$ / {sign}{pnl_mad:.0f} Ø¯Ø±ÙÙ

ð <b>Ø¥Ø¬ÙØ§ÙÙ Ø§ÙÙÙÙ:</b> {daily_profit + pnl_usd:.2f}$

ââââââââââââââââââââ

ð Ø§ÙØµÙÙØ© ØªØ³Ø¯Ø§Øª Ø¨Ø¹Ø¯ {MAX_TRADE_MINUTES} Ø¯ÙÙÙØ©

ð¤ <b>MEHDI GOLD AI PRO</b>
"""
        send_signal(msg)

        daily_profit += pnl_usd
        total_profit += pnl_usd
        active_trade = None
        clear_active_trade()
        time_warning_sent = False
        loss_alert_sent = False
        loss_urgent_sent = False
        last_signal_time = datetime.now()
        return

    # Check trend reversal exit
    if df15 is not None:
        exit_signal = check_exit(df5, df15, active_trade)
        if exit_signal:
            close_msg = format_close_signal(active_trade, exit_signal, current_price, pnl_to_money, money_to_mad, lot)
            if close_msg:
                send_signal(close_msg)

            pnl_pts = 0
            if direction == "BUY":
                pnl_pts = current_price - entry
            else:
                pnl_pts = entry - current_price

            pnl_usd = pnl_to_money(pnl_pts, lot)
            daily_profit += pnl_usd
            total_profit += pnl_usd

            active_trade = None
            clear_active_trade()
            time_warning_sent = False
            loss_alert_sent = False
            loss_urgent_sent = False
            last_signal_time = datetime.now()


# =====================================================
# BOT LOOP - ÙØ¹ Ø­ÙØ§ÙØ© Ø¶Ø¯ Ø§ÙØ§ÙÙÙØ§Ø±
# =====================================================

def bot_loop():
    global active_trade, last_signal_time, time_warning_sent
    global total_profit, daily_profit, current_day, bot_errors, last_error_time

    print("ð Bot loop started")

    while True:
        try:
            for symbol in SYMBOLS:
                try:
                    today = date.today()
                    if current_day is None:
                        current_day = today
                    elif today != current_day:
                        current_day = today
                        daily_profit = 0.0
                        print(f"New day - daily profit reset")

                    check_and_send_news_alert()
                    check_close_time_alert()

                    if active_trade is not None:
                        check_active_trade()
                        if active_trade is None:
                            time.sleep(SLEEP_TIME)
                            continue
                        time.sleep(SLEEP_TIME)
                        continue

                    if daily_profit >= DAILY_TARGET_USD:
                        print(f"Daily target reached (${daily_profit:.2f}/${DAILY_TARGET_USD})")
                        time.sleep(300)
                        continue

                    print(f"Scanning {symbol}...")

                    df5 = get_data(symbol, "5min")
                    df15 = get_data(symbol, CONFIRM_TIMEFRAME)

                    if df5 is None or df15 is None:
                        print(f"{symbol}: No Data")
                        continue

                    signal = analyze(df5, df15, symbol)

                    if signal is None:
                        print(f"{symbol}: No Signal")
                        continue

                    if USE_NEWS_FILTER:
                        safe, news_reason, blocking = is_safe_to_trade()

                        if not safe:
                            print(f"{symbol}: Trade BLOCKED by news filter")
                            block_msg = format_trade_blocked(news_reason)
                            send_signal(block_msg)
                            last_signal_time = datetime.now()
                            time.sleep(300)
                            continue

                    if last_signal_time is not None:
                        elapsed = (datetime.now() - last_signal_time).total_seconds() / 60
                        if elapsed < SIGNAL_COOLDOWN_MINUTES:
                            remaining = SIGNAL_COOLDOWN_MINUTES - elapsed
                            print(f"{symbol}: Cooldown ({remaining:.0f}min)")
                            continue

                    if not is_new_signal(symbol, signal["signal"], signal["price"]):
                        print(f"{symbol}: Duplicate")
                        continue

                    if total_trades() >= 6:
                        print(f"{symbol}: Daily limit reached")
                        continue

                    # ==============================
                    # OPEN TRADE
                    # ==============================

                    print(f"ð SIGNAL: {signal['signal']} {symbol} @ {signal['price']:.2f} | Confidence: {signal['confidence']}%")

                    tier = get_tier_info(total_profit)
                    lot = tier["current_lot"]

                    trade = trade_info(signal, total_profit)
                    save_trade(symbol, signal, trade)

                    direction_ar = "Ø´Ø±Ø§Ø¡" if signal["signal"] == "BUY" else "Ø¨ÙØ¹"

                    # ØªØ­Ø¯ÙØ¯ Ø¹Ø¯Ø¯ Ø§ÙØ®Ø§ÙØ§Øª Ø¨Ø¹Ø¯ Ø§ÙÙØ§ØµÙØ© Ø­Ø³Ø¨ Ø§ÙØ²ÙØ¬
                    is_forex = symbol in SYMBOL_CONFIG and SYMBOL_CONFIG[symbol].get("pip_value", 1) < 1
                    dec = 5 if is_forex else 2
                    sym_cfg = SYMBOL_CONFIG.get(symbol, {})
                    sl_pts_disp = sym_cfg.get("sl_points", SL_POINTS)
                    tp1_pts_disp = sym_cfg.get("tp1_points", TP1_POINTS)
                    tp2_pts_disp = sym_cfg.get("tp2_points", TP2_POINTS)
                    tp3_pts_disp = sym_cfg.get("tp3_points", TP3_POINTS)

                    # Ø­Ø³Ø§Ø¨ Ø§ÙÙÙÙØ© Ø¨Ø§ÙØ¯ÙÙØ§Ø± Ø­Ø³Ø¨ ÙÙØ¹ Ø§ÙØ²ÙØ¬
                    if is_forex:
                        # Forex: 1 pip = 0.0001, 0.01 lot = $0.10/pip
                        sl_usd = sl_pts_disp / 0.0001 * 0.10 * lot / 0.01
                        tp1_usd = tp1_pts_disp / 0.0001 * 0.10 * lot / 0.01
                        tp2_usd = tp2_pts_disp / 0.0001 * 0.10 * lot / 0.01
                        tp3_usd = tp3_pts_disp / 0.0001 * 0.10 * lot / 0.01
                        pts_unit = "pip"
                    else:
                        # Gold: 1 point = $1 with 0.01 lot
                        sl_usd = sl_pts_disp * lot * 100
                        tp1_usd = tp1_pts_disp * lot * 100
                        tp2_usd = tp2_pts_disp * lot * 100
                        tp3_usd = tp3_pts_disp * lot * 100
                        pts_unit = "ÙÙØ·Ø©"

                    sym_emoji = "ð¥" if "XAU" in symbol else "ð¬ð§"

                    msg = f"""ð¯ <b>ØµÙÙØ© Ø¬Ø¯ÙØ¯Ø© - MEHDI GOLD AI PRO</b>

ââââââââââââââââââââ

{sym_emoji} <b>Ø§ÙØ²ÙØ¬:</b> {symbol} | â± 5 Ø¯ÙØ§Ø¦Ù
ð <b>Ø§ÙØ¥Ø´Ø§Ø±Ø©:</b> {direction_ar} {"âï¸" if signal["signal"] == "BUY" else "âï¸"}
ðµ <b>Ø³Ø¹Ø± Ø§ÙØ¯Ø®ÙÙ:</b> {signal['price']:.{dec}f}
ð <b>ÙÙÙ Ø§ÙØ®Ø³Ø§Ø±Ø©:</b> {signal['sl']:.{dec}f} (-{sl_pts_disp} {pts_unit} / -{sl_usd:.2f}$)

ð¯ <b>Ø£ÙØ¯Ø§Ù Ø§ÙØ±Ø¨Ø­:</b>
â¢ Ø§ÙÙØ¯Ù 1: {signal['tp1']:.{dec}f} (+{tp1_pts_disp} {pts_unit} / +{tp1_usd:.2f}$)
â¢ Ø§ÙÙØ¯Ù 2: {signal['tp2']:.{dec}f} (+{tp2_pts_disp} {pts_unit} / +{tp2_usd:.2f}$)
â¢ Ø§ÙÙØ¯Ù 3: {signal['tp3']:.{dec}f} (+{tp3_pts_disp} {pts_unit} / +{tp3_usd:.2f}$)

ð <b>ÙØ³Ø¨Ø© Ø§ÙØ«ÙØ©:</b> {signal['confidence']}%
ð¦ <b>Ø­Ø¬Ù Ø§ÙÙÙØª:</b> {lot} | Ø§ÙÙØ³ØªÙÙ: {tier['tier']}

ââââââââââââââââââââ

ð <b>Ø®Ø·Ø© Ø§ÙØ¥ØºÙØ§Ù:</b>
Ø§ÙÙØ¯Ù 1 â ÙÙÙ SL ÙØ³Ø¹Ø± Ø§ÙØ¯Ø®ÙÙ
Ø§ÙÙØ¯Ù 2 â Ø¥ØºÙØ§Ù 70%
Ø§ÙÙØ¯Ù 3 â Ø¥ØºÙØ§Ù 100%
â±ï¸ â Ø¥ØºÙØ§Ù ØªÙÙØ§Ø¦Ù Ø¨Ø¹Ø¯ {MAX_TRADE_MINUTES} Ø¯ÙÙÙØ©
â ï¸ â ØªÙØ¨ÙÙ Ø®Ø³Ø§Ø±Ø© Ø¹ÙØ¯ -{LOSS_ALERT_PERCENT}% Ù -{LOSS_ALERT_URGENT}% ÙÙ SL

ââââââââââââââââââââ

ð¤ <b>MEHDI GOLD AI PRO</b>
â ï¸ <i>Ø§Ø³ØªØ¹ÙÙ Ø¯Ø§Ø¦ÙØ§Ù ÙÙÙ Ø§ÙØ®Ø³Ø§Ø±Ø©</i>"""

                    send_signal(msg)

                    active_trade = {
                        "signal": signal["signal"],
                        "entry_price": signal["price"],
                        "sl": signal["sl"],
                        "tp1": signal["tp1"],
                        "tp2": signal["tp2"],
                        "tp3": signal["tp3"],
                        "entry_time": datetime.now().isoformat(),
                        "tp1_hit": False,
                        "tp2_hit": False,
                        "tp3_hit": False,
                        "confidence": signal["confidence"],
                        "lot": lot,
                        "source": "auto",
                    }

                    last_signal_time = datetime.now()
                    time_warning_sent = False
                    save_active_trade(active_trade)
                    loss_alert_sent = False
                    loss_urgent_sent = False

                except Exception as e:
                    bot_errors += 1
                    last_error_time = datetime.now().isoformat()
                    print(f"â Loop error: {e}")
                    traceback.print_exc()
                    time.sleep(30)

            time.sleep(SLEEP_TIME)

        except Exception as e:
            bot_errors += 1
            last_error_time = datetime.now().isoformat()
            print(f"â Bot loop crash: {e}")
            traceback.print_exc()
            time.sleep(60)  # Ø§ÙØªØ¸Ø± Ø¯ÙÙÙØ© ÙØ¨Ù ÙØ§ ÙØ¹Ø§ÙØ¯


# =====================================================
# MAIN - ÙØ¹ Ø­ÙØ§ÙØ© ÙØ§ÙÙØ© Ø¶Ø¯ Ø§ÙØ§ÙÙÙØ§Ø±
# =====================================================

if __name__ == "__main__":
    print("=" * 50)
    print("MEHDI GOLD AI PRO V5 STARTING...")
    print("=" * 50)

    # Check environment variables
    from config import BOT_TOKEN, CHAT_ID, API_KEY
    
    print(f"BOT_TOKEN: {'â Set' if BOT_TOKEN else 'â MISSING'}")
    print(f"CHAT_ID: {'â Set' if CHAT_ID else 'â MISSING'}")
    print(f"API_KEY: {'â Set' if API_KEY else 'â MISSING'}")
    
    if not BOT_TOKEN:
        print("â ï¸ WARNING: BOT_TOKEN not set - Telegram will not work!")
    if not CHAT_ID:
        print("â ï¸ WARNING: CHAT_ID not set - Telegram will not work!")
    if not API_KEY:
        print("â ï¸ WARNING: API_KEY not set - Market data will not work!")

    try:
        reset_memory()
        print("â Memory reset")
    except Exception as e:
        print(f"â ï¸ Memory reset error: {e}")

    # Start message - wrapped in try/except
    if SEND_START_MESSAGE:
        try:
            tier = get_tier_info(0)
            send_signal(f"""
â <b>MEHDI GOLD AI PRO V5 - Ø§ÙØ·ÙÙ</b>

ââââââââââââââââââââ

ð <b>Ø§ÙØ²ÙØ¬:</b> XAU/USD
â±ï¸ <b>Ø§ÙØ¥Ø·Ø§Ø± Ø§ÙØ²ÙÙÙ:</b> 5 Ø¯ÙØ§Ø¦Ù Ø¯Ø®ÙÙ / 15 Ø¯ÙÙÙØ© Ø§ØªØ¬Ø§Ù
ð§  <b>Ø§ÙØ§Ø³ØªØ±Ø§ØªÙØ¬ÙØ©:</b> SMC + ÙØ¤Ø´Ø±Ø§Øª ÙØªØ¹Ø¯Ø¯Ø©
ð° <b>ÙÙØªØ± Ø§ÙØ£Ø®Ø¨Ø§Ø±:</b> {"â ÙÙØ¹Ù" if USE_NEWS_FILTER else "â ÙØ¹Ø·Ù"}
â° <b>ØªÙØ¨ÙÙ Ø§ÙØ¥ØºÙØ§Ù:</b> {CLOSE_TIME} (ÙØ§Ø²Ø§Ø¨ÙØ§ÙÙØ§) {"â ÙÙØ¹Ù" if CLOSE_ALERT_ENABLED else "â ÙØ¹Ø·Ù"}
â ï¸ <b>ØªÙØ¨ÙÙ Ø§ÙØ®Ø³Ø§Ø±Ø©:</b> -{LOSS_ALERT_PERCENT}% Ù -{LOSS_ALERT_URGENT}% ÙÙ SL {"â ÙÙØ¹Ù" if LOSS_ALERT_ENABLED else "â ÙØ¹Ø·Ù"}

âï¸ <b>Ø§ÙØ¥Ø¹Ø¯Ø§Ø¯Ø§Øª:</b>
â¢ ÙÙÙ Ø§ÙØ®Ø³Ø§Ø±Ø©: {SL_POINTS} ÙÙØ·Ø© (Ø«Ø§Ø¨Øª)
â¢ Ø§ÙÙØ¯Ù 1: {TP1_POINTS} ÙÙØ·Ø© â ${TP1_POINTS} / {TP1_POINTS * 10} Ø¯Ø±ÙÙ
â¢ Ø§ÙÙØ¯Ù 2: {TP2_POINTS} ÙÙØ·Ø© â ${TP2_POINTS} / {TP2_POINTS * 10} Ø¯Ø±ÙÙ
â¢ Ø§ÙÙØ¯Ù 3: {TP3_POINTS} ÙÙØ·Ø© â ${TP3_POINTS} / {TP3_POINTS * 10} Ø¯Ø±ÙÙ
â¢ Ø£ÙØµÙ 6 ØµÙÙØ§Øª/ÙÙÙ | Ø£ÙØµÙ {MAX_TRADE_MINUTES} Ø¯ÙÙÙØ©

ââââââââââââââââââââ

ð¼ <b>ÙØ¸Ø§Ù Ø±Ø£Ø³ Ø§ÙÙØ§Ù:</b>
â¢ Ø§ÙØ¨Ø¯Ø§ÙØ©: ${ACCOUNT_BALANCE} â {LOT_START} ÙÙØª
â¢ ÙÙ +${PROFIT_TO_UPGRADE} Ø±Ø¨Ø­ â +0.01 ÙÙØª
â¢ Ø§ÙÙØ³ØªÙÙ Ø§ÙØ­Ø§ÙÙ: {tier['tier']} | Ø§ÙÙÙØª: {tier['current_lot']}

ð¯ <b>ÙØ¯Ù Ø§ÙÙÙÙ:</b> ${DAILY_TARGET_USD} (â{DAILY_TARGET_USD * 10} Ø¯Ø±ÙÙ)

ââââââââââââââââââââ

â° <b>ØªÙØ¨ÙÙØ§Øª ÙÙØª Ø§ÙØ¥ØºÙØ§Ù:</b>
â¢ ÙÙØª Ø§ÙØ¥ØºÙØ§Ù: {CLOSE_TIME} (ÙØ§Ø²Ø§Ø¨ÙØ§ÙÙØ§)
â¢ Ø§ÙØªÙØ¨ÙÙØ§Øª: {', '.join(str(m) + ' Ø¯ÙÙÙØ©' for m in ALERT_MINUTES_BEFORE)} ÙØ¨Ù
â¢ ÙÙÙØ±Ù P&L Ø¯ÙØ§Ù Ø§ÙØµÙÙØ© Ø§ÙØ­Ø§ÙÙØ© ÙÙ ÙÙ ØªÙØ¨ÙÙ

ââââââââââââââââââââ

â ï¸ <b>ØªÙØ¨ÙÙØ§Øª Ø§ÙØ®Ø³Ø§Ø±Ø©:</b>
â¢ ØªÙØ¨ÙÙ Ø£ÙÙ Ø¹ÙØ¯ -{LOSS_ALERT_PERCENT}% ÙÙ SL â "Ø§ÙØµÙÙØ© Ø¶Ø¹ÙÙØ©Ø ÙÙØ± ØªØ³Ø¯"
â¢ ØªÙØ¨ÙÙ Ø­Ø±Ø¬ Ø¹ÙØ¯ -{LOSS_ALERT_URGENT}% ÙÙ SL â "SL ÙØ±ÙØ¨Ø Ø³Ø¯ Ø¯Ø§Ø¨Ø§!"
â¢ ÙÙØ¹Ø§ÙØ¯ Ø§ÙØªÙØ¨ÙÙ Ø¥ÙØ§ Ø±Ø¬Ø¹ Ø§ÙØ³ÙÙ ÙÙØ±Ø¨Ø­ ÙÙÙ Ø¨Ø¹Ø¯ ÙÙØ®Ø³Ø§Ø±Ø©

ââââââââââââââââââââ

ð° <b>ÙÙØªØ± Ø§ÙØ£Ø®Ø¨Ø§Ø±:</b>
â¢ Ø§ÙÙØµØ¯Ø±: Forex Factory - Ø§ÙØªÙÙÙÙ Ø§ÙØ§ÙØªØµØ§Ø¯Ù
â¢ ÙØ­Ø¸Ø± Ø§ÙØµÙÙØ§Øª 30 Ø¯ÙÙÙØ© ÙØ¨Ù ÙØ¨Ø¹Ø¯ Ø§ÙØ£Ø®Ø¨Ø§Ø± Ø¹Ø§ÙÙØ© Ø§ÙØªØ£Ø«ÙØ±
â¢ ÙØ­Ø¸Ø± 15 Ø¯ÙÙÙØ© ÙÙØ£Ø®Ø¨Ø§Ø± Ø§ÙÙØªÙØ³Ø·Ø© Ø§ÙÙØªØ¹ÙÙØ© Ø¨Ø§ÙØ°ÙØ¨
â¢ ÙØµÙÙØ· ØªÙØ¨ÙÙ ÙØ¨Ù Ø³Ø§Ø¹Ø© ÙÙ Ø§ÙØ£Ø®Ø¨Ø§Ø± Ø§ÙØ¹Ø§ÙÙØ©
â¢ ØªØ®Ø²ÙÙ ÙØ¤ÙØª: 30 Ø¯ÙÙÙØ©

ââââââââââââââââââââ

ð¤ <b>MEHDI GOLD AI PRO</b>
""")
            print("â Start message sent")
        except Exception as e:
            print(f"â ï¸ Start message error: {e}")
            traceback.print_exc()

    # Start bot loop - wrapped in try/except
    try:
        Thread(target=bot_loop, daemon=True).start()
        print("â Bot loop thread started")
    except Exception as e:
        print(f"â Bot loop thread error: {e}")
        traceback.print_exc()

    # Start Flask - ALWAYS start even if everything else fails
    port = int(os.environ.get("PORT", 8080))
    print(f"â Starting Flask on port {port}")
    try:
        app.run(host="0.0.0.0", port=port)
    except Exception as e:
        print(f"â Flask error: {e}")
        traceback.print_exc()
        # Keep alive
        while True:
            time.sleep(60)
