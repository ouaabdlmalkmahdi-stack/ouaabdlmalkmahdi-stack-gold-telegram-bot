import os
import time
import json
from threading import Thread
from datetime import datetime, date, timedelta, timezone
from flask import Flask

from config import (
    SYMBOLS,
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

active_trade = None
last_signal_time = None
time_warning_sent = False
loss_alert_sent = False        # تنبيه -50% من SL
loss_urgent_sent = False       # تنبيه -75% من SL
total_profit = 0.0
daily_profit = 0.0
current_day = None
last_news_alert_time = None
last_close_alert_key = None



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
    """
    كيصيفط تنبيه منين توصل الخسارة لـ 50% و 75% من SL
    """
    global loss_alert_sent, loss_urgent_sent

    if not LOSS_ALERT_ENABLED or active_trade is None or df5 is None:
        return

    try:
        current_price = float(df5["close"].iloc[-1])
        entry = active_trade["entry_price"]
        lot = active_trade.get("lot", LOT_START)
        direction = active_trade["signal"]

        # حساب الخسارة بالنقاط
        if direction == "BUY":
            loss_pts = entry - current_price
        else:
            loss_pts = current_price - entry

        # إلا الصفقة رابحة، نعادي التنبيهات (باش نصيفطو من جديد إلا رجع السوق للخسارة)
        if loss_pts <= 0:
            if loss_alert_sent or loss_urgent_sent:
                print(f"Loss alert reset - trade positive again")
            loss_alert_sent = False
            loss_urgent_sent = False
            return

        # نسبة الخسارة من SL
        loss_percent = (loss_pts / SL_POINTS) * 100

        direction_ar = "شراء" if direction == "BUY" else "بيع"
        pnl_pts = -loss_pts
        pnl_usd = pnl_to_money(pnl_pts, lot)
        pnl_mad = money_to_mad(pnl_usd)

        # تنبيه -50% من SL (تحذير)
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

        # تنبيه -75% من SL (حرج)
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

    # ⚠️ تنبيه الخسارة - قبل كل شي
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

        pnl_sign = "+" if current_pnl >= 0 else ""
        usd_sign = "+" if current_usd >= 0 else ""
        mad_sign = "+" if current_mad >= 0 else ""

        direction = "شراء" if active_trade["signal"] == "BUY" else "بيع"

        warning_msg = f"""
⚠️ <b>تنبيه قبل الإغلاق - 5 دقائق</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>الصفقة:</b> {direction}

💵 <b>سعر الدخول:</b> {active_trade['entry_price']}

⏱️ <b>المدة:</b> {elapsed:.0f} دقيقة

⏳ <b>المتبقي:</b> {remaining:.0f} دقيقة

━━━━━━━━━━━━━━━━━━━━

📊 <b>الربح/الخسارة:</b>

💵 {pnl_sign}{current_pnl:.2f} نقطة

💰 {usd_sign}{current_usd:.2f} دولار

🇲🇦 {mad_sign}{current_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

📌 إغلاق تلقائي بعد {remaining:.0f} دقيقة

🤖 <b>MEHDI GOLD AI PRO</b>
"""
        send_signal(warning_msg)
        print(f"Pre-close warning sent ({remaining:.0f} min)")

    close_data = check_exit(active_trade, df5, df15)

    if close_data is None:
        print(f"Active: {active_trade['signal']} | {elapsed:.1f}min | {remaining:.0f}min left")
        return

    close_msg = format_close_signal(close_data)
    if close_msg:
        send_signal(close_msg)
        print(f"Close sent: {close_data['exit_type']} ({close_data['result']})")

    if close_data["exit_type"] == "TP1_HIT":
        print("TP1 hit - BreakEven, trade continues")
        active_trade["sl"] = active_trade["entry_price"]
        active_trade["tp1_hit"] = True
        return
    elif close_data["exit_type"] == "TP2_HIT":
        print("TP2 hit - 70% closed, trailing 30%")
        active_trade["sl"] = active_trade["entry_price"]
        active_trade["tp2_hit"] = True
        return

    pnl = close_data["pnl_points"]
    lot_used = active_trade.get("lot", LOT_START)
    pnl_usd = pnl_to_money(pnl, lot_used)
    pnl_mad = money_to_mad(pnl_usd)

    total_profit += pnl_usd
    daily_profit += pnl_usd

    print(f"P&L: {pnl:+.2f} pts = ${pnl_usd:+.2f} | {pnl_mad:+.0f} MAD")
    print(f"Total: ${total_profit:+.2f} | Daily: ${daily_profit:+.2f}")

    old_tier = get_tier_info(total_profit - pnl_usd)
    new_tier = get_tier_info(total_profit)
    if new_tier["current_lot"] > old_tier["current_lot"]:
        send_signal(f"""
🎉 <b>ترقية اللوت!</b>

━━━━━━━━━━━━━━━━━━━━

📦 <b>اللوت القديم:</b> {old_tier['current_lot']}

📦 <b>اللوت الجديد:</b> {new_tier['current_lot']}

💰 <b>إجمالي الربح:</b> ${total_profit:+.2f}

🇲🇦 <b>الربح بالدرهم:</b> {money_to_mad(total_profit):+.0f}

━━━━━━━━━━━━━━━━━━━━

🚀 ترقيت! اللوت التالي: {new_tier['next_lot']}

🤖 <b>MEHDI GOLD AI PRO</b>
""")
        print(f"🎉 LOT UPGRADED: {old_tier['current_lot']} → {new_tier['current_lot']}")

    if daily_profit >= DAILY_TARGET_USD and close_data["result"] in ("WIN", "PARTIAL_WIN"):
        send_signal(f"""
🎯 <b>تم تحقيق هدف اليوم!</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>ربح اليوم:</b> ${daily_profit:+.2f}

🇲🇦 <b>بالدرهم:</b> {money_to_mad(daily_profit):+.0f}

🎯 <b>الهدف كان:</b> ${DAILY_TARGET_USD}

━━━━━━━━━━━━━━━━━━━━

✅ <b>تحقق هدف اليوم!</b>

🤖 <b>MEHDI GOLD AI PRO</b>
""")
        print(f"🎯 DAILY TARGET HIT: ${daily_profit:.2f}")

    # إعادة تهيئة التنبيهات
    active_trade = None
    last_signal_time = datetime.now()
    time_warning_sent = False
    loss_alert_sent = False
    loss_urgent_sent = False


# =====================================================
# BOT LOOP
# =====================================================

def bot_loop():
    global active_trade, last_signal_time, time_warning_sent
    global total_profit, daily_profit, current_day

    while True:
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

                signal = analyze(df5, df15)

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
                # EXECUTE TRADE
                # ==============================
                trade = trade_info(total_profit)
                lot = trade["current_lot"]

                direction = "شراء BUY ↗️" if signal["signal"] == "BUY" else "بيع SELL ↘️"

                message = f"""
🎯 <b>صفقة جديدة - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

📊 <b>الزوج:</b> {symbol} | ⏱ 5 دقائق دخول / 15 دقيقة اتجاه
🕐 <b>الوقت:</b> {datetime.now().strftime("%H:%M")}
🔔 <b>الإشارة:</b> {direction}
💵 <b>سعر الدخول:</b> {signal["price"]}
🛑 <b>وقف الخسارة:</b> {signal["sl"]} <b>(-{SL_POINTS} نقطة / -${SL_POINTS} / -{SL_POINTS * 10} درهم)</b>

🎯 <b>أهداف الربح:</b>
• الهدف 1: {signal["tp1"]} (+{TP1_POINTS} نقطة / +${TP1_POINTS})
• الهدف 2: {signal["tp2"]} (+{TP2_POINTS} نقطة / +${TP2_POINTS})
• الهدف 3: {signal["tp3"]} (+{TP3_POINTS} نقطة / +${TP3_POINTS})

📊 <b>نسبة الثقة:</b> {signal["confidence"]}
📦 <b>حجم اللوت:</b> {lot} | المستوى: {trade["tier"]}

━━━━━━━━━━━━━━━━━━━━

📋 <b>خطة الإغلاق:</b>
الهدف 1 (+{TP1_POINTS} نقطة) → نقل SL لسعر الدخول
الهدف 2 (+{TP2_POINTS} نقطة) → إغلاق 70%
الهدف 3 (+{TP3_POINTS} نقطة) → إغلاق 100%
⏱️ → إغلاق تلقائي بعد {MAX_TRADE_MINUTES} دقيقة
📰 → فلتر الأخبار: مفعل ✅
⏰ → تنبيه الإغلاق: {CLOSE_TIME} (كازابلانكا) ✅
⚠️ → تنبيه الخسارة: -{LOSS_ALERT_PERCENT}% و -{LOSS_ALERT_URGENT}% من SL ✅

━━━━━━━━━━━━━━━━━━━━

📈 <b>تقدم الأرباح:</b>
الإجمالي: ${total_profit:+.2f} ({money_to_mad(total_profit):+.0f} درهم)
اليوم: ${daily_profit:+.2f} / ${DAILY_TARGET_USD} الهدف

━━━━━━━━━━━━━━━━━━━━

🤖 البوت يتابع هاد الصفقة

⚠️ <i>هاد الإشارة للتوضيح فقط - استعمل دائماً وقف الخسارة</i>

🤖 <b>MEHDI GOLD AI PRO</b>
"""
                send_signal(message)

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
                }

                last_signal_time = datetime.now()
                time_warning_sent = False
                loss_alert_sent = False
                loss_urgent_sent = False

                save_trade(symbol, signal, trade)
                print(f"{symbol}: Signal Sent | Lot: {lot} | Tier: {trade['tier']}")

            except Exception as e:
                print(f"{symbol}: ERROR -> {e}")

        time.sleep(SLEEP_TIME)


if __name__ == "__main__":
    print("MEHDI GOLD AI PRO V4 STARTED")
    reset_memory()

    if SEND_START_MESSAGE:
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

    Thread(target=bot_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
