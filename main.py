# -*- coding: utf-8 -*-

import os
import time
import json
import traceback
from threading import Thread
from datetime import datetime, date, timedelta, timezone

from flask import Flask, jsonify

from config import (
    SYMBOLS,
    SYMBOL_CONFIG,
    SLEEP_TIME,
    SEND_START_MESSAGE,
    MAX_TRADE_MINUTES,
    SIGNAL_COOLDOWN_MINUTES,
    CONFIRM_TIMEFRAME,
    SL_POINTS,
    TP1_POINTS,
    TP2_POINTS,
    TP3_POINTS,
    LOT_START,
    PROFIT_TO_UPGRADE,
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
from telegram_bot import send_signal, start_command_listener
from memory import is_new_signal, reset_memory
from risk import trade_info, get_tier_info
from logger import save_trade, total_trades
from news import (
    is_safe_to_trade,
    get_upcoming_news,
    format_news_alert,
    format_trade_blocked,
)

app = Flask(__name__)

# =====================================================
# STATE
# =====================================================

TRADE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "active_trade.json",
)


def save_active_trade(trade):
    try:
        with open(TRADE_FILE, "w", encoding="utf-8") as f:
            json.dump(
                trade,
                f,
                ensure_ascii=False,
                default=str,
            )
    except Exception as e:
        print(f"Save trade error: {e}")


def load_active_trade():
    try:
        if os.path.exists(TRADE_FILE):
            with open(TRADE_FILE, "r", encoding="utf-8") as f:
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
    global time_warning_sent
    global loss_alert_sent
    global loss_urgent_sent

    time_warning_sent = False
    loss_alert_sent = False
    loss_urgent_sent = False


# =====================================================
# API ENDPOINTS
# =====================================================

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
        return jsonify({
            "status": "error",
            "error": str(e),
        }), 500


@app.route("/api/trade", methods=["GET"])
def api_trade():
    try:
        trade = get_active_trade()

        return jsonify({
            "active": trade is not None,
            "trade": trade,
        }), 200

    except Exception as e:
        return jsonify({
            "error": str(e),
        }), 500


@app.route("/api/trade/reset", methods=["POST"])
def api_trade_reset():
    try:
        set_active_trade(None)
        clear_active_trade()
        reset_trade_flags()

        return jsonify({
            "success": True,
            "message": "Active trade reset",
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 500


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

                alert_key = (
                    f"{news['title']}_"
                    f"{news['date'].strftime('%Y%m%d%H%M')}"
                )

                if last_news_alert_time != alert_key:

                    last_news_alert_time = alert_key

                    msg = format_news_alert([news])

                    if msg:
                        send_signal(msg)
                        print(
                            f"News alert sent: {news['title']}"
                        )

    except Exception as e:
        print(f"News alert error: {e}")


# =====================================================
# CLOSE TIME ALERT
# =====================================================

def check_close_time_alert():
    global last_close_alert_key

    if not CLOSE_ALERT_ENABLED:
        return

    try:
        # Casablanca is UTC+1 for the bot's configured schedule.
        now = datetime.now(timezone.utc) + timedelta(hours=1)

        close_h, close_m = map(
            int,
            CLOSE_TIME.split(":"),
        )

        close_dt = now.replace(
            hour=close_h,
            minute=close_m,
            second=0,
            microsecond=0,
        )

        diff_minutes = (
            close_dt - now
        ).total_seconds() / 60

        if diff_minutes < 0:
            return

        for alert_min in ALERT_MINUTES_BEFORE:

            if alert_min - 1 <= diff_minutes <= alert_min + 0.5:

                alert_key = (
                    f"close_alert_"
                    f"{now.strftime('%Y%m%d')}_"
                    f"{alert_min}"
                )

                if last_close_alert_key != alert_key:

                    last_close_alert_key = alert_key

                    pnl_text = ""

                    if active_trade:

                        df5 = get_data(
                            SYMBOLS[0],
                            "5min",
                        )

                        if df5 is not None:

                            current_price = float(
                                df5["close"].iloc[-1]
                            )

                            entry = active_trade["entry_price"]

                            lot = active_trade.get(
                                "lot",
                                LOT_START,
                            )

                            if active_trade["signal"] == "BUY":
                                pnl_pts = current_price - entry
                            else:
                                pnl_pts = entry - current_price

                            pnl_usd = pnl_to_money(
                                pnl_pts,
                                lot,
                            )

                            pnl_mad = money_to_mad(
                                pnl_usd
                            )

                            sign = (
                                "+"
                                if pnl_usd >= 0
                                else ""
                            )

                            direction = (
                                "شراء"
                                if active_trade["signal"] == "BUY"
                                else "بيع"
                            )

                            pnl_text = f"""
━━━━━━━━━━━━━━━━━━━━

📊 الصفقة الحالية:

📈 {direction} @ {entry:.2f}$

💵 السعر: {current_price:.2f}$

💰 الربح/الخسارة:
{sign}{pnl_usd:.2f}$ /
{sign}{pnl_mad:.0f} درهم
"""

                    if alert_min >= 60:
                        emoji = "⏰"
                        urgency = "باقي وقت، حضر راسك"

                    elif alert_min >= 30:
                        emoji = "⏰"
                        urgency = "قرب الوقت، تسدّها"

                    elif alert_min >= 15:
                        emoji = "⚠️"
                        urgency = "قربات بزاف، سد دابا"

                    else:
                        emoji = "🚨"
                        urgency = "سد فوراً! آخر فرصة"

                    msg = f"""{emoji} <b>تنبيه وقت الإغلاق</b>

━━━━━━━━━━━━━━━━━━━━

🕐 وقت الإغلاق:
{CLOSE_TIME} (كازابلانكا)

⏳ متبقي:
{alert_min} دقيقة

📢 {urgency}

{pnl_text}

━━━━━━━━━━━━━━━━━━━━

📌 سد صفقاتك قبل {CLOSE_TIME}
📌 إلا السوق مهدد، سد حتى بـ خسارة صغيرة
📌 إلا الصفقة رابحة، سد وضمن الأرباح

🤖 MEHDI GOLD AI PRO
"""

                    send_signal(msg)

                    print(
                        f"⏰ Close alert sent: "
                        f"{alert_min} min before {CLOSE_TIME}"
                    )

                    break

    except Exception as e:
        print(f"Close time alert error: {e}")


# =====================================================
# LOSS ALERT
# =====================================================

def check_loss_alert(df5):
    global loss_alert_sent
    global loss_urgent_sent

    if (
        not LOSS_ALERT_ENABLED
        or active_trade is None
        or df5 is None
    ):
        return

    try:
        current_price = float(
            df5["close"].iloc[-1]
        )

        entry = active_trade["entry_price"]

        lot = active_trade.get(
            "lot",
            LOT_START,
        )

        direction = active_trade["signal"]

        if direction == "BUY":
            loss_pts = entry - current_price
        else:
            loss_pts = current_price - entry

        if loss_pts <= 0:

            if loss_alert_sent or loss_urgent_sent:
                print(
                    "Loss alert reset - trade positive again"
                )

            loss_alert_sent = False
            loss_urgent_sent = False

            return

        loss_percent = (
            loss_pts / SL_POINTS
        ) * 100

        direction_ar = (
            "شراء"
            if direction == "BUY"
            else "بيع"
        )

        pnl_pts = -loss_pts

        pnl_usd = pnl_to_money(
            pnl_pts,
            lot,
        )

        pnl_mad = money_to_mad(
            pnl_usd
        )

        # ---------------------------------------------
        # FIRST LOSS ALERT
        # ---------------------------------------------

        if (
            loss_percent >= LOSS_ALERT_PERCENT
            and not loss_alert_sent
        ):

            loss_alert_sent = True

            remaining_sl = max(
                0,
                SL_POINTS - loss_pts,
            )

            remaining_usd = (
                remaining_sl
                * lot
                * 100
            )

            msg = f"""⚠️ <b>تنبيه خسارة - {LOSS_ALERT_PERCENT}% من SL</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 السعر الحالي:
{current_price:.2f}$

📊 الخسارة:
{loss_pts:.2f} نقطة /
{pnl_usd:.2f}$ /
{pnl_mad:.0f} درهم

🛑 SL متبقي:
{remaining_sl:.2f} نقطة /
{remaining_usd:.2f}$

━━━━━━━━━━━━━━━━━━━━

⚠️ الصفقة ضعيفة!

📌 فكر تسد يدوياً قبل ما توصل لـ SL كامل
📌 إلا بان ليك السوق ماشي مزيان، سد دابا
📌 الخسارة دابا أقل من SL كامل

🤖 MEHDI GOLD AI PRO
"""

            send_signal(msg)

            print(
                f"⚠️ Loss alert sent: "
                f"-{loss_percent:.0f}% of SL"
            )

        # ---------------------------------------------
        # URGENT LOSS ALERT
        # ---------------------------------------------

        if (
            loss_percent >= LOSS_ALERT_URGENT
            and not loss_urgent_sent
        ):

            loss_urgent_sent = True

            remaining_sl = max(
                0,
                SL_POINTS - loss_pts,
            )

            remaining_usd = (
                remaining_sl
                * lot
                * 100
            )

            msg = f"""🚨 <b>تنبيه حرج - {LOSS_ALERT_URGENT}% من SL</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 السعر الحالي:
{current_price:.2f}$

📊 الخسارة:
{loss_pts:.2f} نقطة /
{pnl_usd:.2f}$ /
{pnl_mad:.0f} درهم

🛑 SL متبقي:
{remaining_sl:.2f} نقطة /
{remaining_usd:.2f}$

━━━━━━━━━━━━━━━━━━━━

🚨 الوضع حرج!

📌 SL قريب بزاف!
📌 سد دابا وضمن اللي بقا قبل ما تخسر SL كامل
📌 كل نقطة كتنزل = خسارة إضافية

🤖 MEHDI GOLD AI PRO
"""

            send_signal(msg)

            print(
                f"🚨 Urgent loss alert sent: "
                f"-{loss_percent:.0f}% of SL"
            )

    except Exception as e:
        print(f"Loss alert error: {e}")


# =====================================================
# CHECK ACTIVE TRADE
# =====================================================

def check_active_trade():

    global active_trade
    global last_signal_time
    global time_warning_sent
    global total_profit
    global daily_profit
    global loss_alert_sent
    global loss_urgent_sent

    if active_trade is None:
        return

    symbol = active_trade.get(
        "symbol",
        SYMBOLS[0],
    )

    df5 = get_data(
        symbol,
        "5min",
    )

    df15 = get_data(
        symbol,
        CONFIRM_TIMEFRAME,
    )

    if df5 is None:
        return

    try:
        entry_time = datetime.fromisoformat(
            active_trade["entry_time"]
        )
    except Exception:
        entry_time = datetime.now()

    elapsed = (
        datetime.now() - entry_time
    ).total_seconds() / 60

    remaining = (
        MAX_TRADE_MINUTES - elapsed
    )

    # =================================================
    # LOSS ALERT
    # =================================================

    check_loss_alert(df5)

    # =================================================
    # TIME WARNING
    # =================================================

    if (
        remaining <= 5
        and remaining > 0
        and not time_warning_sent
    ):

        time_warning_sent = True

        current_pnl = 0

        try:
            current_price = float(
                df5["close"].iloc[-1]
            )

            if active_trade["signal"] == "BUY":
                current_pnl = (
                    current_price
                    - active_trade["entry_price"]
                )
            else:
                current_pnl = (
                    active_trade["entry_price"]
                    - current_price
                )

        except Exception:
            pass

        lot = active_trade.get(
            "lot",
            LOT_START,
        )

        current_usd = pnl_to_money(
            current_pnl,
            lot,
        )

        current_mad = money_to_mad(
            current_usd
        )

        sign = (
            "+"
            if current_usd >= 0
            else ""
        )

        direction_ar = (
            "شراء"
            if active_trade["signal"] == "BUY"
            else "بيع"
        )

        msg = f"""⏰ <b>تنبيه وقت - الصفقة قرب الإغلاق</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {active_trade['entry_price']:.2f}$

⏳ متبقي:
{remaining:.0f} دقيقة

💰 P&L:
{sign}{current_usd:.2f}$ /
{sign}{current_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

📌 البوت غادي يسد الصفقة تلقائياً
📌 إلا الصفقة رابحة، فكر تسد يدوياً
📌 إلا خاسرة، سد قبل ما توصل لـ SL

🤖 MEHDI GOLD AI PRO
"""

        send_signal(msg)

    # =================================================
    # CURRENT MARKET VALUES
    # =================================================

    current_price = float(
        df5["close"].iloc[-1]
    )

    entry = active_trade["entry_price"]

    sl = active_trade["sl"]

    tp1 = active_trade["tp1"]
    tp2 = active_trade["tp2"]
    tp3 = active_trade["tp3"]

    lot = active_trade.get(
        "lot",
        LOT_START,
    )

    direction = active_trade["signal"]

    direction_ar = (
        "شراء"
        if direction == "BUY"
        else "بيع"
    )

    # =================================================
    # SL HIT
    # =================================================

    sl_hit = False

    if (
        direction == "BUY"
        and current_price <= sl
    ):
        sl_hit = True

    elif (
        direction == "SELL"
        and current_price >= sl
    ):
        sl_hit = True

    if sl_hit:

        pnl_pts = (
            sl - entry
            if direction == "BUY"
            else entry - sl
        )

        pnl_usd = pnl_to_money(
            pnl_pts,
            lot,
        )

        pnl_mad = money_to_mad(
            pnl_usd
        )

        sign = "+" if pnl_usd >= 0 else ""

        msg = f"""🛑 <b>تم لمس SL - الصفقة تسدات</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 سعر الإغلاق:
{sl:.2f}$

📊 P&L:
{sign}{pnl_usd:.2f}$ /
{sign}{pnl_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

❌ الصفقة تسدات

💪 تعافى وانتظر فرصة جديدة

🤖 MEHDI GOLD AI PRO
"""

        send_signal(msg)

        daily_profit += pnl_usd
        total_profit += pnl_usd

        active_trade = None

        clear_active_trade()
        reset_trade_flags()

        last_signal_time = datetime.now()

        return

    # =================================================
    # TP FLAGS
    # =================================================

    tp1_hit = active_trade.get(
        "tp1_hit",
        False,
    )

    tp2_hit = active_trade.get(
        "tp2_hit",
        False,
    )

    tp3_hit = active_trade.get(
        "tp3_hit",
        False,
    )

    # =================================================
    # TP1
    # =================================================

    if not tp1_hit:

        tp1_reached = False

        if (
            direction == "BUY"
            and current_price >= tp1
        ):
            tp1_reached = True

        elif (
            direction == "SELL"
            and current_price <= tp1
        ):
            tp1_reached = True

        if tp1_reached:

            active_trade["tp1_hit"] = True
            tp1_hit = True

            pnl_pts = (
                tp1 - entry
                if direction == "BUY"
                else entry - tp1
            )

            pnl_usd = pnl_to_money(
                pnl_pts,
                lot,
            )

            pnl_mad = money_to_mad(
                pnl_usd
            )

            msg = f"""✅ <b>الهدف 1 - TP1</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 السعر:
{current_price:.2f}$

🎯 الهدف 1:
{tp1:.2f}$

💰 الربح النظري:
+{pnl_usd:.2f}$ /
+{pnl_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

📌 SL نقل لسعر الدخول (Break Even)
📌 البوت كيتابع الهدف 2 و 3

🤖 MEHDI GOLD AI PRO
"""

            send_signal(msg)

            # Move SL to break even.
            active_trade["sl"] = entry

            save_active_trade(active_trade)

    # =================================================
    # TP2
    # =================================================

    if (
        not tp2_hit
        and tp1_hit
    ):

        tp2_reached = False

        if (
            direction == "BUY"
            and current_price >= tp2
        ):
            tp2_reached = True

        elif (
            direction == "SELL"
            and current_price <= tp2
        ):
            tp2_reached = True

        if tp2_reached:

            active_trade["tp2_hit"] = True
            tp2_hit = True

            # TP2 is a 70% partial realization.
            tp2_lot = lot * 0.70

            pnl_pts = (
                tp2 - entry
                if direction == "BUY"
                else entry - tp2
            )

            pnl_usd = pnl_to_money(
                pnl_pts,
                tp2_lot,
            )

            pnl_mad = money_to_mad(
                pnl_usd
            )

            daily_profit += pnl_usd
            total_profit += pnl_usd

            msg = f"""🎯 <b>الهدف 2 - TP2</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 السعر:
{current_price:.2f}$

🎯 الهدف 2:
{tp2:.2f}$

💰 ربح 70%:
+{pnl_usd:.2f}$ /
+{pnl_mad:.0f} درهم

📊 إجمالي اليوم:
{daily_profit:.2f}$

━━━━━━━━━━━━━━━━━━━━

✅ تم احتساب 70% من الصفقة
📌 البوت كيتابع 30% نحو الهدف 3

🤖 MEHDI GOLD AI PRO
"""

            send_signal(msg)

            active_trade["remaining_lot"] = round(
                lot * 0.30,
                8,
            )

            save_active_trade(active_trade)

    # =================================================
    # TP3
    # =================================================

    if (
        not tp3_hit
        and tp2_hit
    ):

        tp3_reached = False

        if (
            direction == "BUY"
            and current_price >= tp3
        ):
            tp3_reached = True

        elif (
            direction == "SELL"
            and current_price <= tp3
        ):
            tp3_reached = True

        if tp3_reached:

            active_trade["tp3_hit"] = True
            tp3_hit = True

            remaining_lot = active_trade.get(
                "remaining_lot",
                lot * 0.30,
            )

            pnl_pts = (
                tp3 - entry
                if direction == "BUY"
                else entry - tp3
            )

            pnl_usd = pnl_to_money(
                pnl_pts,
                remaining_lot,
            )

            pnl_mad = money_to_mad(
                pnl_usd
            )

            daily_profit += pnl_usd
            total_profit += pnl_usd

            msg = f"""🏆 <b>الهدف 3 - TP3 - ربح كامل!</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 السعر:
{current_price:.2f}$

🏆 الهدف 3:
{tp3:.2f}$

💰 ربح 30%:
+{pnl_usd:.2f}$ /
+{pnl_mad:.0f} درهم

📊 إجمالي اليوم:
{daily_profit:.2f}$

━━━━━━━━━━━━━━━━━━━━

🎉 ربح كامل! صفقة مثالية
✅ الصفقة تسدات تلقائياً

🤖 MEHDI GOLD AI PRO
"""

            send_signal(msg)

            active_trade = None

            clear_active_trade()
            reset_trade_flags()

            last_signal_time = datetime.now()

            return

    # =================================================
    # MAX TIME - CLOSE TRADE
    # =================================================

    if remaining <= 0:

        if tp2_hit:
            # After TP2, only 30% remains.
            remaining_lot = active_trade.get(
                "remaining_lot",
                lot * 0.30,
            )
        else:
            remaining_lot = lot

        pnl_pts = 0

        if direction == "BUY":
            pnl_pts = current_price - entry
        else:
            pnl_pts = entry - current_price

        pnl_usd = pnl_to_money(
            pnl_pts,
            remaining_lot,
        )

        pnl_mad = money_to_mad(
            pnl_usd
        )

        sign = (
            "+"
            if pnl_usd >= 0
            else ""
        )

        if tp2_hit and not tp3_hit:
            close_reason = (
                "انتهى الوقت - TP2 تحقق، باقي 30%"
            )
        elif tp1_hit and not tp2_hit:
            close_reason = (
                "انتهى الوقت - TP1 تحقق"
            )
        elif tp3_hit:
            close_reason = (
                "انتهى الوقت - TP3 تحقق"
            )
        else:
            close_reason = (
                "انتهى الوقت"
            )

        msg = f"""⏰ <b>إغلاق الصفقة - {close_reason}</b>

━━━━━━━━━━━━━━━━━━━━

📈 الصفقة:
{direction_ar} @ {entry:.2f}$

💵 سعر الإغلاق:
{current_price:.2f}$

💰 P&L للجزء المتبقي:
{sign}{pnl_usd:.2f}$ /
{sign}{pnl_mad:.0f} درهم

📊 إجمالي اليوم:
{daily_profit + pnl_usd:.2f}$

━━━━━━━━━━━━━━━━━━━━

📌 الصفقة تسدات بعد
{MAX_TRADE_MINUTES} دقيقة

🤖 MEHDI GOLD AI PRO
"""

        send_signal(msg)

        daily_profit += pnl_usd
        total_profit += pnl_usd

        active_trade = None

        clear_active_trade()
        reset_trade_flags()

        last_signal_time = datetime.now()

        return

    # =================================================
    # TREND REVERSAL EXIT
    # =================================================

    if df15 is not None:

        exit_signal = check_exit(
            df5,
            df15,
            active_trade,
        )

        if exit_signal:

            close_msg = format_close_signal(
                active_trade,
                exit_signal,
                current_price,
                pnl_to_money,
                money_to_mad,
                lot,
            )

            if close_msg:
                send_signal(close_msg)

            # If TP2 was reached, only 30% remains.
            close_lot = (
                active_trade.get(
                    "remaining_lot",
                    lot * 0.30,
                )
                if tp2_hit
                else lot
            )

            if direction == "BUY":
                pnl_pts = current_price - entry
            else:
                pnl_pts = entry - current_price

            pnl_usd = pnl_to_money(
                pnl_pts,
                close_lot,
            )

            daily_profit += pnl_usd
            total_profit += pnl_usd

            active_trade = None

            clear_active_trade()
            reset_trade_flags()

            last_signal_time = datetime.now()

            return


# =====================================================
# BOT LOOP
# =====================================================

def bot_loop():

    global active_trade
    global last_signal_time
    global time_warning_sent
    global total_profit
    global daily_profit
    global current_day
    global bot_errors
    global last_error_time

    print("🔄 Bot loop started")

    while True:

        try:

            for symbol in ["XAU/USD"]:

                try:

                    today = date.today()

                    if current_day is None:
                        current_day = today

                    elif today != current_day:

                        current_day = today
                        daily_profit = 0.0

                        print(
                            "New day - daily profit reset"
                        )

                    # ---------------------------------
                    # NEWS ALERT
                    # ---------------------------------

                    check_and_send_news_alert()

                    # ---------------------------------
                    # CLOSE TIME ALERT
                    # ---------------------------------

                    check_close_time_alert()

                    # ---------------------------------
                    # ACTIVE TRADE
                    # ---------------------------------

                    if active_trade is not None:

                        check_active_trade()

                        if active_trade is None:

                            time.sleep(SLEEP_TIME)
                            continue

                        time.sleep(SLEEP_TIME)
                        continue

                    # ---------------------------------
                    # DAILY TARGET
                    # ---------------------------------

                    if daily_profit >= DAILY_TARGET_USD:

                        print(
                            f"Daily target reached "
                            f"(${daily_profit:.2f}/"
                            f"${DAILY_TARGET_USD})"
                        )

                        time.sleep(300)
                        continue

                    print(
                        f"Scanning {symbol}..."
                    )

                    # ---------------------------------
                    # MARKET DATA
                    # ---------------------------------

                    df5 = get_data(
                        symbol,
                        "5min",
                    )

                    df15 = get_data(
                        symbol,
                        CONFIRM_TIMEFRAME,
                    )

                    if (
                        df5 is None
                        or df15 is None
                    ):

                        print(
                            f"{symbol}: No Data"
                        )

                        continue

                    # ---------------------------------
                    # STRATEGY
                    # ---------------------------------

                    signal = analyze(
                        df5,
                        df15,
                        symbol,
                    )

                    if signal is None:

                        print(
                            f"{symbol}: No Signal"
                        )

                        continue

                    # ---------------------------------
                    # NEWS FILTER
                    # ---------------------------------

                    if USE_NEWS_FILTER:

                        (
                            safe,
                            news_reason,
                            blocking,
                        ) = is_safe_to_trade()

                        if not safe:

                            print(
                                f"{symbol}: "
                                f"Trade BLOCKED by news filter"
                            )

                            block_msg = (
                                format_trade_blocked(
                                    news_reason
                                )
                            )

                            send_signal(block_msg)

                            last_signal_time = (
                                datetime.now()
                            )

                            time.sleep(300)
                            continue

                    # ---------------------------------
                    # SIGNAL COOLDOWN
                    # ---------------------------------

                    if last_signal_time is not None:

                        elapsed = (
                            datetime.now()
                            - last_signal_time
                        ).total_seconds() / 60

                        if (
                            elapsed
                            < SIGNAL_COOLDOWN_MINUTES
                        ):

                            remaining_cooldown = (
                                SIGNAL_COOLDOWN_MINUTES
                                - elapsed
                            )

                            print(
                                f"{symbol}: "
                                f"Cooldown "
                                f"({remaining_cooldown:.0f}min)"
                            )

                            continue

                    # ---------------------------------
                    # DUPLICATE SIGNAL
                    # ---------------------------------

                    if not is_new_signal(
                        symbol,
                        signal["signal"],
                        signal["price"],
                    ):

                        print(
                            f"{symbol}: Duplicate"
                        )

                        continue

                    # ---------------------------------
                    # DAILY TRADE LIMIT
                    # ---------------------------------

                    if total_trades() >= 6:

                        print(
                            f"{symbol}: "
                            f"Daily limit reached"
                        )

                        continue

                    # =================================
                    # OPEN TRADE
                    # =================================

                    print(
                        f"🔔 SIGNAL: "
                        f"{signal['signal']} "
                        f"{symbol} @ "
                        f"{signal['price']:.2f} "
                        f"| Confidence: "
                        f"{signal['confidence']}%"
                    )

                    tier = get_tier_info(
                        total_profit
                    )

                    lot = tier["current_lot"]

                    trade = trade_info(
                        signal,
                        total_profit,
                    )

                    save_trade(
                        symbol,
                        signal,
                        trade,
                    )

                    direction_ar = (
                        "شراء"
                        if signal["signal"] == "BUY"
                        else "بيع"
                    )

                    # ---------------------------------
                    # SYMBOL TYPE
                    # ---------------------------------

                    is_forex = (
                        symbol in SYMBOL_CONFIG
                        and SYMBOL_CONFIG[
                            symbol
                        ].get(
                            "pip_value",
                            1,
                        ) < 1
                    )

                    dec = (
                        5
                        if is_forex
                        else 2
                    )

                    sym_cfg = SYMBOL_CONFIG.get(
                        symbol,
                        {},
                    )

                    sl_pts_disp = sym_cfg.get(
                        "sl_points",
                        SL_POINTS,
                    )

                    tp1_pts_disp = sym_cfg.get(
                        "tp1_points",
                        TP1_POINTS,
                    )

                    tp2_pts_disp = sym_cfg.get(
                        "tp2_points",
                        TP2_POINTS,
                    )

                    tp3_pts_disp = sym_cfg.get(
                        "tp3_points",
                        TP3_POINTS,
                    )

                    # ---------------------------------
                    # USD VALUES
                    # ---------------------------------

                    if is_forex:

                        sl_usd = (
                            sl_pts_disp
                            / 0.0001
                            * 0.10
                            * lot
                            / 0.01
                        )

                        tp1_usd = (
                            tp1_pts_disp
                            / 0.0001
                            * 0.10
                            * lot
                            / 0.01
                        )

                        tp2_usd = (
                            tp2_pts_disp
                            / 0.0001
                            * 0.10
                            * lot
                            / 0.01
                        )

                        tp3_usd = (
                            tp3_pts_disp
                            / 0.0001
                            * 0.10
                            * lot
                            / 0.01
                        )

                        pts_unit = "pip"

                    else:

                        sl_usd = (
                            sl_pts_disp
                            * lot
                            * 100
                        )

                        tp1_usd = (
                            tp1_pts_disp
                            * lot
                            * 100
                        )

                        tp2_usd = (
                            tp2_pts_disp
                            * lot
                            * 100
                        )

                        tp3_usd = (
                            tp3_pts_disp
                            * lot
                            * 100
                        )

                        pts_unit = "نقطة"

                    sym_emoji = (
                        "🥇"
                        if "XAU" in symbol
                        else "🇬🇧"
                    )

                    # =================================
                    # TELEGRAM SIGNAL
                    # =================================

                    msg = f"""🎯 <b>صفقة جديدة - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

{sym_emoji} الزوج:
{symbol} | ⏱ 5 دقائق

🔔 الإشارة:
{direction_ar}
{"↗️" if signal["signal"] == "BUY" else "↘️"}

💵 سعر الدخول:
{signal['price']:.{dec}f}

🛑 وقف الخسارة:
{signal['sl']:.{dec}f}
(-{sl_pts_disp} {pts_unit} / -{sl_usd:.2f}$)

🎯 أهداف الربح:

• الهدف 1:
{signal['tp1']:.{dec}f}
(+{tp1_pts_disp} {pts_unit} / +{tp1_usd:.2f}$)

• الهدف 2:
{signal['tp2']:.{dec}f}
(+{tp2_pts_disp} {pts_unit} / +{tp2_usd:.2f}$)

• الهدف 3:
{signal['tp3']:.{dec}f}
(+{tp3_pts_disp} {pts_unit} / +{tp3_usd:.2f}$)

📊 نسبة الثقة:
{signal['confidence']}%

📦 حجم اللوت:
{lot}

🏆 المستوى:
{tier['tier']}

━━━━━━━━━━━━━━━━━━━━

📋 خطة الإغلاق:

الهدف 1 → نقل SL لسعر الدخول

الهدف 2 → إغلاق 70%

الهدف 3 → إغلاق 100%

⏱️ → إغلاق تلقائي بعد
{MAX_TRADE_MINUTES} دقيقة

⚠️ → تنبيه خسارة عند
-{LOSS_ALERT_PERCENT}% و
-{LOSS_ALERT_URGENT}% من SL

━━━━━━━━━━━━━━━━━━━━

🤖 MEHDI GOLD AI PRO

⚠️ استعمل دائماً وقف الخسارة
"""

                    send_signal(msg)

                    # ---------------------------------
                    # SAVE ACTIVE TRADE
                    # ---------------------------------

                    active_trade = {

                        "symbol":
                            symbol,

                        "signal":
                            signal["signal"],

                        "entry_price":
                            signal["price"],

                        "sl":
                            signal["sl"],

                        "tp1":
                            signal["tp1"],

                        "tp2":
                            signal["tp2"],

                        "tp3":
                            signal["tp3"],

                        "entry_time":
                            datetime.now().isoformat(),

                        "tp1_hit":
                            False,

                        "tp2_hit":
                            False,

                        "tp3_hit":
                            False,

                        "confidence":
                            signal["confidence"],

                        "lot":
                            lot,

                        "remaining_lot":
                            lot,

                        "source":
                            "auto",
                    }

                    last_signal_time = datetime.now()

                    time_warning_sent = False
                    loss_alert_sent = False
                    loss_urgent_sent = False

                    save_active_trade(
                        active_trade
                    )

                except Exception as e:

                    bot_errors += 1

                    last_error_time = (
                        datetime.now().isoformat()
                    )

                    print(
                        f"❌ Loop error: {e}"
                    )

                    traceback.print_exc()

                    time.sleep(30)

            time.sleep(SLEEP_TIME)

        except Exception as e:

            bot_errors += 1

            last_error_time = (
                datetime.now().isoformat()
            )

            print(
                f"❌ Bot loop crash: {e}"
            )

            traceback.print_exc()

            time.sleep(60)


# =====================================================
# MAIN
# =====================================================

if __name__ == "__main__":

    print("=" * 50)

    print(
        "MEHDI GOLD AI PRO V5 STARTING..."
    )

    print("=" * 50)

    # ---------------------------------------------
    # ENVIRONMENT VARIABLES
    # ---------------------------------------------

    from config import (
        BOT_TOKEN,
        CHAT_ID,
        API_KEY,
    )

    print(
        f"BOT_TOKEN: "
        f"{'✅ Set' if BOT_TOKEN else '❌ MISSING'}"
    )

    print(
        f"CHAT_ID: "
        f"{'✅ Set' if CHAT_ID else '❌ MISSING'}"
    )

    print(
        f"API_KEY: "
        f"{'✅ Set' if API_KEY else '❌ MISSING'}"
    )

    if not BOT_TOKEN:

        print(
            "⚠️ WARNING: BOT_TOKEN not set - "
            "Telegram will not work!"
        )

    if not CHAT_ID:

        print(
            "⚠️ WARNING: CHAT_ID not set - "
            "Telegram will not work!"
        )

    if not API_KEY:

        print(
            "⚠️ WARNING: API_KEY not set - "
            "Market data will not work!"
        )

    # ---------------------------------------------
    # RESET MEMORY
    # ---------------------------------------------

    try:

        reset_memory()

        print(
            "✅ Memory reset"
        )

    except Exception as e:

        print(
            f"⚠️ Memory reset error: {e}"
        )

    # ---------------------------------------------
    # START MESSAGE
    # ---------------------------------------------

    if SEND_START_MESSAGE:

        try:

            tier = get_tier_info(0)

            start_news_status = (
                "✅ مفعل"
                if USE_NEWS_FILTER
                else "❌ معطل"
            )

            close_status = (
                "✅ مفعل"
                if CLOSE_ALERT_ENABLED
                else "❌ معطل"
            )

            loss_status = (
                "✅ مفعل"
                if LOSS_ALERT_ENABLED
                else "❌ معطل"
            )

            alerts_text = ", ".join(
                str(m) + " دقيقة"
                for m in ALERT_MINUTES_BEFORE
            )

            send_signal(
                f"""
✅ MEHDI GOLD AI PRO V5 - انطلق

━━━━━━━━━━━━━━━━━━━━

📊 الزوج:
XAU/USD

⏱️ الإطار الزمني:
5 دقائق دخول /
15 دقيقة اتجاه

🧠 الاستراتيجية:
SMC + مؤشرات متعددة

📰 فلتر الأخبار:
{start_news_status}

⏰ تنبيه الإغلاق:
{CLOSE_TIME}
(كازابلانكا)

{close_status}

⚠️ تنبيه الخسارة:
-{LOSS_ALERT_PERCENT}%
و
-{LOSS_ALERT_URGENT}%
من SL

{loss_status}

━━━━━━━━━━━━━━━━━━━━

⚙️ الإعدادات:

• وقف الخسارة:
{SL_POINTS} نقطة (ثابت)

• الهدف 1:
{TP1_POINTS} نقطة

• الهدف 2:
{TP2_POINTS} نقطة

• الهدف 3:
{TP3_POINTS} نقطة

• أقصى عدد:
6 صفقات/يوم

• أقصى مدة:
{MAX_TRADE_MINUTES} دقيقة

━━━━━━━━━━━━━━━━━━━━

💼 نظام رأس المال:

• البداية:
${ACCOUNT_BALANCE}
→ {LOT_START} لوت

• كل +${PROFIT_TO_UPGRADE}
ربح → +0.01 لوت

• المستوى الحالي:
{tier['tier']}

• اللوت الحالي:
{tier['current_lot']}

🎯 هدف اليوم:
${DAILY_TARGET_USD}
(≈ {DAILY_TARGET_USD * 10} درهم)

━━━━━━━━━━━━━━━━━━━━

⏰ تنبيهات وقت الإغلاق:

• وقت الإغلاق:
{CLOSE_TIME}
(كازابلانكا)

• التنبيهات:
{alerts_text}
قبل الإغلاق

• كيتحسب P&L ديال الصفقة الحالية
مع كل تنبيه

━━━━━━━━━━━━━━━━━━━━

⚠️ تنبيهات الخسارة:

• التنبيه الأول:
-{LOSS_ALERT_PERCENT}% من SL

→ "الصفقة ضعيفة، فكر تسد"

• التنبيه الحرج:
-{LOSS_ALERT_URGENT}% من SL

→ "SL قريب، سد دابا!"

• كيتعاود التنبيه
إلا رجع السوق للربح ومن بعد رجع للخسارة

━━━━━━━━━━━━━━━━━━━━

📰 فلتر الأخبار:

• المصدر:
Forex Factory - التقويم الاقتصادي

• كيحظر الصفقات:
30 دقيقة قبل وبعد
الأخبار عالية التأثير

• كيحظر:
15 دقيقة للأخبار المتوسطة
المتعلقة بالذهب

• كيرسل تنبيه:
قبل ساعة من الأخبار المهمة

• التخزين المؤقت:
30 دقيقة

━━━━━━━━━━━━━━━━━━━━

🤖 MEHDI GOLD AI PRO
"""
            )

            print(
                "✅ Start message sent"
            )

        except Exception as e:

            print(
                f"⚠️ Start message error: {e}"
            )

            traceback.print_exc()

    # ---------------------------------------------
    # START TELEGRAM COMMAND LISTENER
    # ---------------------------------------------
    try:
        start_command_listener()
        print("✅ Telegram command listener started")
    except Exception as e:
        print(f"⚠️ Telegram command listener error: {e}")
        traceback.print_exc()

    # ---------------------------------------------
    # START BOT LOOP
    # ---------------------------------------------

    try:

        Thread(
            target=bot_loop,
            daemon=True,
        ).start()

        print(
            "✅ Bot loop thread started"
        )

    except Exception as e:

        print(
            f"❌ Bot loop thread error: {e}"
        )

        traceback.print_exc()

    # ---------------------------------------------
    # START FLASK
    # ---------------------------------------------

    port = int(
        os.environ.get(
            "PORT",
            8080,
        )
    )

    print(
        f"✅ Starting Flask on port {port}"
    )

    try:

        app.run(
            host="0.0.0.0",
            port=port,
        )

    except Exception as e:

        print(
            f"❌ Flask error: {e}"
        )

        traceback.print_exc()

        # Keep alive
        while True:

            time.sleep(60)
