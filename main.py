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
from api_endpoints import register_api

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
register_api(app, get_active_trade, set_active_trade, reset_trade_flags)


@app.route("/")
def home():
    return "MEHDI GOLD AI PRO V4 ONLINE"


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
# CLOSE TIME ALERT - تنبيه وقت الإغلاق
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

                            direction = "شراء" if active_trade["signal"] == "BUY" else "بيع"

                            pnl_text = f"""
━━━━━━━━━━━━━━━━━━━━

📊 <b>الصفقة الحالية:</b>

📈 {direction} @ {entry:.2f}$

💵 السعر: {current_price:.2f}$

💰 الربح/الخسارة: {sign}{pnl_usd:.2f}$ / {sign}{pnl_mad:.0f} درهم

"""
                    
                    if alert_min >= 60:
                        emoji = "⏰"
                        urgency = "باقي وقت، حضر راسك"
                    elif alert_min >= 30:
                        emoji = "⏰"
                        urgency = "قرب الوقت، تسدا"
                    elif alert_min >= 15:
                        emoji = "⚠️"
                        urgency = "قرابت بزاف، سد دابا"
                    else:
                        emoji = "🚨"
                        urgency = "سد فوراً! آخر فرصة"

                    msg = f"""{emoji} <b>تنبيه وقت الإغلاق</b>

━━━━━━━━━━━━━━━━━━━━

🕐 <b>وقت الإغلاق:</b> {CLOSE_TIME} (كازابلانكا)

⏳ <b>متبقي:</b> {alert_min} دقيقة

📢 <b>{urgency}</b>
{pnl_text}
━━━━━━━━━━━━━━━━━━━━

📌 سد صفقاتك قبل {CLOSE_TIME}
📌 إلا السوق مهدد، سد حتى بـ خسارة صغيرة
📌 إلا الصفقة رابحة، سد وضمن الأرباح

🤖 <b>MEHDI GOLD AI PRO</b>
"""
                    send_signal(msg)
                    print(f"⏰ Close alert sent: {alert_min} min before {CLOSE_TIME}")
                    break
    except Exception as e:
        print(f"Close time alert error: {e}")


# =====================================================
# LOSS ALERT - تنبيه الخسارة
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

        direction_ar = "شراء" if direction == "BUY" else "بيع"
        pnl_pts = -loss_pts
        pnl_usd = pnl_to_money(pnl_pts, lot)
        pnl_mad = money_to_mad(pnl_usd)

        if loss_percent >= LOSS_ALERT_PERCENT and not loss_alert_sent:
            loss_alert_sent = True
            remaining_sl = SL_POINTS - loss_pts
            remaining_usd = remaining_sl * lot * 100

            msg = f"""⚠️ <b>تنبيه خسارة - {LOSS_ALERT_PERCENT}% من SL</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$

💵 <b>السعر الحالي:</b> {current_price:.2f}$

📊 <b>الخسارة:</b> {loss_pts:.2f} نقطة / {pnl_usd:.2f}$ / {pnl_mad:.0f} درهم

🛑 <b>SL متبقي:</b> {remaining_sl:.2f} نقطة / {remaining_usd:.2f}$

━━━━━━━━━━━━━━━━━━━━

⚠️ <b>الصفقة ضعيفة!</b>
📌 فكر تسد يدوياً قبل ما توصل لـ SL كامل
📌 إلا بان ليك السوق ماشي مزيان، سد دابا
📌 الخسارة دابا أقل من SL كامل

🤖 <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)
            print(f"⚠️ Loss alert sent: -{loss_percent:.0f}% of SL")

        if loss_percent >= LOSS_ALERT_URGENT and not loss_urgent_sent:
            loss_urgent_sent = True
            remaining_sl = SL_POINTS - loss_pts
            remaining_usd = remaining_sl * lot * 100

            msg = f"""🚨 <b>تنبيه حرج - {LOSS_ALERT_URGENT}% من SL</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$

💵 <b>السعر الحالي:</b> {current_price:.2f}$

📊 <b>الخسارة:</b> {loss_pts:.2f} نقطة / {pnl_usd:.2f}$ / {pnl_mad:.0f} درهم

🛑 <b>SL متبقي:</b> {remaining_sl:.2f} نقطة / {remaining_usd:.2f}$

━━━━━━━━━━━━━━━━━━━━

🚨 <b>الوضع حرج!</b>
📌 SL قريب بزاف!
📌 سد دابا وضمن اللي بقا قبل ما تخسر SL كامل
📌 كل نقطة كتنزل = كثير من الفلوس

🤖 <b>MEHDI GOLD AI PRO</b>
"""
            send_signal(msg)
            print(f"🚨 Urgent loss alert sent: -{loss_percent:.0f}% of SL")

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

    # ⚠️ تنبيه الخسارة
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

        direction_ar = "شراء" if active_trade["signal"] == "BUY" else "بيع"

        msg = f"""⏰ <b>تنبيه وقت - الصفقة قرب الإغلاق</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {active_trade['entry_price']:.2f}$

⏳ <b>متبقي:</b> {remaining:.0f} دقيقة

💰 <b>P&L:</b> {sign}{current_usd:.2f}$ / {sign}{current_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

📌 البوت غادي يسد الصفقة تلقائياً
📌 إلا الصفقة رابحة، فكر تسد يدوياً
📌 إلا خاسرة، سد قبل ما توصل لـ SL

🤖 <b>MEHDI GOLD AI PRO</b>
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
    direction_ar = "شراء" if direction == "BUY" else "بيع"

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

        msg = f"""🛑 <b>تلمس SL - صفقة تسدات</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$
💵 <b>سعر الإغلاق:</b> {sl:.2f}$

📊 <b>الخسارة:</b> {pnl_usd:.2f}$ / {pnl_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

❌ الصفقة خسرت
💪 تعافى وانتظر فرصة جديدة

🤖 <b>MEHDI GOLD AI PRO</b>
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

            msg = f"""✅ <b>الهدف 1 - TP1</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$
💵 <b>السعر:</b> {current_price:.2f}$

🎯 <b>الهدف 1:</b> {tp1:.2f}$

💰 <b>الربح:</b> +{pnl_usd:.2f}$ / +{pnl_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

📌 SL نقل لسعر الدخول (Break Even)
📌 البوت كيتم متابعة الهدف 2 و 3

🤖 <b>MEHDI GOLD AI PRO</b>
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

            msg = f"""🎯 <b>الهدف 2 - TP2</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$
💵 <b>السعر:</b> {current_price:.2f}$

🎯 <b>الهدف 2:</b> {tp2:.2f}$

💰 <b>الربح:</b> +{pnl_usd:.2f}$ / +{pnl_mad:.0f} درهم

📊 <b>إجمالي اليوم:</b> {daily_profit:.2f}$

━━━━━━━━━━━━━━━━━━━━

✅ ربح ممتاز!
📌 البوت كيتم متابعة الهدف 3

🤖 <b>MEHDI GOLD AI PRO</b>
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

            msg = f"""🏆 <b>الهدف 3 - TP3 - ربح كامل!</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$
💵 <b>السعر:</b> {current_price:.2f}$

🏆 <b>الهدف 3:</b> {tp3:.2f}$

💰 <b>الربح:</b> +{pnl_usd:.2f}$ / +{pnl_mad:.0f} درهم

📊 <b>إجمالي اليوم:</b> {daily_profit:.2f}$

━━━━━━━━━━━━━━━━━━━━

🎉 ربح كامل! صفقة مثالية
✅ الصفقة تسدات تلقائياً

🤖 <b>MEHDI GOLD AI PRO</b>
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
            close_reason = "انتهى الوقت - TP1 تحقق"
        elif tp2_hit and not tp3_hit:
            close_reason = "انتهى الوقت - TP2 تحقق"
        elif tp3_hit:
            close_reason = "انتهى الوقت - TP3 تحقق"
        else:
            close_reason = "انتهى الوقت"

        msg = f"""⏰ <b>إغلاق الصفقة - {close_reason}</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction_ar} @ {entry:.2f}$
💵 <b>سعر الإغلاق:</b> {current_price:.2f}$

💰 <b>P&L:</b> {sign}{pnl_usd:.2f}$ / {sign}{pnl_mad:.0f} درهم

📊 <b>إجمالي اليوم:</b> {daily_profit + pnl_usd:.2f}$

━━━━━━━━━━━━━━━━━━━━

📌 الصفقة تسدات بعد {MAX_TRADE_MINUTES} دقيقة

🤖 <b>MEHDI GOLD AI PRO</b>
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
# BOT LOOP - مع حماية ضد الانهيار
# =====================================================

def bot_loop():
    global active_trade, last_signal_time, time_warning_sent
    global total_profit, daily_profit, current_day, bot_errors, last_error_time

    print("🔄 Bot loop started")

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

                    print(f"🔔 SIGNAL: {signal['signal']} {symbol} @ {signal['price']:.2f} | Confidence: {signal['confidence']}%")

                    tier = get_tier_info(total_profit)
                    lot = tier["current_lot"]

                    trade = trade_info(signal, total_profit)
                    save_trade(symbol, signal, trade)

                    direction_ar = "شراء" if signal["signal"] == "BUY" else "بيع"

                    # تحديد عدد الخانات بعد الفاصلة حسب الزوج
                    is_forex = symbol in SYMBOL_CONFIG and SYMBOL_CONFIG[symbol].get("pip_value", 1) < 1
                    dec = 5 if is_forex else 2
                    sym_cfg = SYMBOL_CONFIG.get(symbol, {})
                    sl_pts_disp = sym_cfg.get("sl_points", SL_POINTS)
                    tp1_pts_disp = sym_cfg.get("tp1_points", TP1_POINTS)
                    tp2_pts_disp = sym_cfg.get("tp2_points", TP2_POINTS)
                    tp3_pts_disp = sym_cfg.get("tp3_points", TP3_POINTS)

                    # حساب القيمة بالدولار حسب نوع الزوج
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
                        pts_unit = "نقطة"

                    sym_emoji = "🥇" if "XAU" in symbol else "🇬🇧"

                    msg = f"""🎯 <b>صفقة جديدة - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

{sym_emoji} <b>الزوج:</b> {symbol} | ⏱ 5 دقائق
🔔 <b>الإشارة:</b> {direction_ar} {"↗️" if signal["signal"] == "BUY" else "↘️"}
💵 <b>سعر الدخول:</b> {signal['price']:.{dec}f}
🛑 <b>وقف الخسارة:</b> {signal['sl']:.{dec}f} (-{sl_pts_disp} {pts_unit} / -{sl_usd:.2f}$)

🎯 <b>أهداف الربح:</b>
• الهدف 1: {signal['tp1']:.{dec}f} (+{tp1_pts_disp} {pts_unit} / +{tp1_usd:.2f}$)
• الهدف 2: {signal['tp2']:.{dec}f} (+{tp2_pts_disp} {pts_unit} / +{tp2_usd:.2f}$)
• الهدف 3: {signal['tp3']:.{dec}f} (+{tp3_pts_disp} {pts_unit} / +{tp3_usd:.2f}$)

📊 <b>نسبة الثقة:</b> {signal['confidence']}%
📦 <b>حجم اللوت:</b> {lot} | المستوى: {tier['tier']}

━━━━━━━━━━━━━━━━━━━━

📋 <b>خطة الإغلاق:</b>
الهدف 1 → نقل SL لسعر الدخول
الهدف 2 → إغلاق 70%
الهدف 3 → إغلاق 100%
⏱️ → إغلاق تلقائي بعد {MAX_TRADE_MINUTES} دقيقة
⚠️ → تنبيه خسارة عند -{LOSS_ALERT_PERCENT}% و -{LOSS_ALERT_URGENT}% من SL

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO</b>
⚠️ <i>استعمل دائماً وقف الخسارة</i>"""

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
                    print(f"❌ Loop error: {e}")
                    traceback.print_exc()
                    time.sleep(30)

            time.sleep(SLEEP_TIME)

        except Exception as e:
            bot_errors += 1
            last_error_time = datetime.now().isoformat()
            print(f"❌ Bot loop crash: {e}")
            traceback.print_exc()
            time.sleep(60)  # انتظر دقيقة قبل ما نعاود


# =====================================================
# MAIN - مع حماية كاملة ضد الانهيار
# =====================================================

if __name__ == "__main__":
    print("=" * 50)
    print("MEHDI GOLD AI PRO V4 STARTING...")
    print("=" * 50)

    # Check environment variables
    from config import BOT_TOKEN, CHAT_ID, API_KEY
    
    print(f"BOT_TOKEN: {'✅ Set' if BOT_TOKEN else '❌ MISSING'}")
    print(f"CHAT_ID: {'✅ Set' if CHAT_ID else '❌ MISSING'}")
    print(f"API_KEY: {'✅ Set' if API_KEY else '❌ MISSING'}")
    
    if not BOT_TOKEN:
        print("⚠️ WARNING: BOT_TOKEN not set - Telegram will not work!")
    if not CHAT_ID:
        print("⚠️ WARNING: CHAT_ID not set - Telegram will not work!")
    if not API_KEY:
        print("⚠️ WARNING: API_KEY not set - Market data will not work!")

    try:
        reset_memory()
        print("✅ Memory reset")
    except Exception as e:
        print(f"⚠️ Memory reset error: {e}")

    # Start message - wrapped in try/except
    if SEND_START_MESSAGE:
        try:
            tier = get_tier_info(0)
            send_signal(f"""
✅ <b>MEHDI GOLD AI PRO V4 - انطلق</b>

━━━━━━━━━━━━━━━━━━━━

📊 <b>الزوج:</b> XAU/USD
⏱️ <b>الإطار الزمني:</b> 5 دقائق دخول / 15 دقيقة اتجاه
🧠 <b>الاستراتيجية:</b> SMC + مؤشرات متعددة
📰 <b>فلتر الأخبار:</b> {"✅ مفعل" if USE_NEWS_FILTER else "❌ معطل"}
⏰ <b>تنبيه الإغلاق:</b> {CLOSE_TIME} (كازابلانكا) {"✅ مفعل" if CLOSE_ALERT_ENABLED else "❌ معطل"}
⚠️ <b>تنبيه الخسارة:</b> -{LOSS_ALERT_PERCENT}% و -{LOSS_ALERT_URGENT}% من SL {"✅ مفعل" if LOSS_ALERT_ENABLED else "❌ معطل"}

⚙️ <b>الإعدادات:</b>
• وقف الخسارة: {SL_POINTS} نقطة (ثابت)
• الهدف 1: {TP1_POINTS} نقطة → ${TP1_POINTS} / {TP1_POINTS * 10} درهم
• الهدف 2: {TP2_POINTS} نقطة → ${TP2_POINTS} / {TP2_POINTS * 10} درهم
• الهدف 3: {TP3_POINTS} نقطة → ${TP3_POINTS} / {TP3_POINTS * 10} درهم
• أقصى 6 صفقات/يوم | أقصى {MAX_TRADE_MINUTES} دقيقة

━━━━━━━━━━━━━━━━━━━━

💼 <b>نظام رأس المال:</b>
• البداية: ${ACCOUNT_BALANCE} → {LOT_START} لوت
• كل +${PROFIT_TO_UPGRADE} ربح → +0.01 لوت
• المستوى الحالي: {tier['tier']} | اللوت: {tier['current_lot']}

🎯 <b>هدف اليوم:</b> ${DAILY_TARGET_USD} (≈{DAILY_TARGET_USD * 10} درهم)

━━━━━━━━━━━━━━━━━━━━

⏰ <b>تنبيهات وقت الإغلاق:</b>
• وقت الإغلاق: {CLOSE_TIME} (كازابلانكا)
• التنبيهات: {', '.join(str(m) + ' دقيقة' for m in ALERT_MINUTES_BEFORE)} قبل
• كيوري P&L ديال الصفقة الحالية فـ كل تنبيه

━━━━━━━━━━━━━━━━━━━━

⚠️ <b>تنبيهات الخسارة:</b>
• تنبيه أول عند -{LOSS_ALERT_PERCENT}% من SL → "الصفقة ضعيفة، فكر تسد"
• تنبيه حرج عند -{LOSS_ALERT_URGENT}% من SL → "SL قريب، سد دابا!"
• كيعاود التنبيه إلا رجع السوق للربح ومن بعد للخسارة

━━━━━━━━━━━━━━━━━━━━

📰 <b>فلتر الأخبار:</b>
• المصدر: Forex Factory - التقويم الاقتصادي
• يحظر الصفقات 30 دقيقة قبل وبعد الأخبار عالية التأثير
• يحظر 15 دقيقة للأخبار المتوسطة المتعلقة بالذهب
• يصيفط تنبيه قبل ساعة من الأخبار العالية
• تخزين مؤقت: 30 دقيقة

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO</b>
""")
            print("✅ Start message sent")
        except Exception as e:
            print(f"⚠️ Start message error: {e}")
            traceback.print_exc()

    # Start bot loop - wrapped in try/except
    try:
        Thread(target=bot_loop, daemon=True).start()
        print("✅ Bot loop thread started")
    except Exception as e:
        print(f"❌ Bot loop thread error: {e}")
        traceback.print_exc()

    # Start Flask - ALWAYS start even if everything else fails
    port = int(os.environ.get("PORT", 8080))
    print(f"✅ Starting Flask on port {port}")
    try:
        app.run(host="0.0.0.0", port=port)
    except Exception as e:
        print(f"❌ Flask error: {e}")
        traceback.print_exc()
        # Keep alive
        while True:
            time.sleep(60)
