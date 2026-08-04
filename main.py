import os
import time
import json
from threading import Thread
from datetime import datetime, date, timedelta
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

active_trade = None
last_signal_time = None
time_warning_sent = False
total_profit = 0.0
daily_profit = 0.0
current_day = None
last_news_alert_time = None
last_close_alert_key = None  # لتفادي تكرار تنبيه الإغلاق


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
# SEND NEWS ALERT (once per high-impact event)
# =====================================================

def check_and_send_news_alert():
    """Send news alert 1 hour before high impact events"""
    global last_news_alert_time

    try:
        upcoming = get_upcoming_news(hours=3)

        for news in upcoming:
            if news["impact"] != "High":
                continue

            # Alert 60 min before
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
    """
    يصيفط تنبيهات قبل وقت الإغلاق المحدد فـ config.py
    ALERT_MINUTES_BEFORE = [60, 30, 15, 5] → تنبيه قبل 60, 30, 15, 5 دقيقة
    """
    global last_close_alert_key

    if not CLOSE_ALERT_ENABLED:
        return

    try:
        # الوقت الحالي (كازابلانكا = UTC+1)
        now = datetime.now(timezone.utc) + timedelta(hours=1)
        now_str = now.strftime("%H:%M")

        # حساب وقت الإغلاق كـ datetime
        close_h, close_m = map(int, CLOSE_TIME.split(":"))
        close_dt = now.replace(hour=close_h, minute=close_m, second=0, microsecond=0)

        # الفرق بالدقائق
        diff_minutes = (close_dt - now).total_seconds() / 60

        # إلا كنا قبل وقت الإغلاق
        if diff_minutes < 0:
            return

        # نشوفو واش خاصنا نصيفطو تنبيه
        for alert_min in ALERT_MINUTES_BEFORE:
            # تنبيه إلا كنا بين alert_min و alert_min-1 دقيقة من الإغلاق
            if alert_min - 1 <= diff_minutes <= alert_min + 0.5:
                alert_key = f"close_alert_{now.strftime('%Y%m%d')}_{alert_min}"
                if last_close_alert_key != alert_key:
                    last_close_alert_key = alert_key

                    # حساب P&L إلا كاينة صفقة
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

                            pnl_text = f"""
━━━━━━━━━━━━━━━━━━━━

📊 <b>الصفقة الحالية:</b>

📈 {active_trade['signal']} @ {entry:.2f}$

💵 السعر: {current_price:.2f}$

💰 P&L: {sign}{pnl_usd:.2f}$ / {sign}{pnl_mad:.0f} درهم

"""
                    
                    # رسالة التنبيه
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
# CHECK ACTIVE TRADE
# =====================================================

def check_active_trade():
    global active_trade, last_signal_time, time_warning_sent, total_profit, daily_profit

    if active_trade is None:
        return

    symbol = SYMBOLS[0]
    df5 = get_data(symbol, "5min")
    df15 = get_data(symbol, CONFIRM_TIMEFRAME)

    if df5 is None:
        return

    elapsed = (datetime.now() - datetime.fromisoformat(active_trade["entry_time"])).total_seconds() / 60
    remaining = MAX_TRADE_MINUTES - elapsed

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

        warning_msg = f"""
⚠️ <b>PRE-CLOSE WARNING - 5 MIN</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>Trade</b> : {active_trade['signal']}

💵 <b>Entry</b> : {active_trade['entry_price']}

⏱️ <b>Elapsed</b> : {elapsed:.0f} min

⏳ <b>Remaining</b> : {remaining:.0f} min

━━━━━━━━━━━━━━━━━━━━

📊 <b>Current P&L</b> :

💵 {pnl_sign}{current_pnl:.2f} pts

💰 {usd_sign}{current_usd:.2f} USD

🇲🇦 {mad_sign}{current_mad:.0f} MAD

━━━━━━━━━━━━━━━━━━━━

📌 Auto-close in {remaining:.0f} min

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
🎉 <b>LOT UPGRADE!</b>

━━━━━━━━━━━━━━━━━━━━

📦 <b>Old Lot</b> : {old_tier['current_lot']}

📦 <b>New Lot</b> : {new_tier['current_lot']}

💰 <b>Total Profit</b> : ${total_profit:+.2f}

🇲🇦 <b>Profit MAD</b> : {money_to_mad(total_profit):+.0f}

━━━━━━━━━━━━━━━━━━━━

🚀 You leveled up! Next lot: {new_tier['next_lot']}

🤖 <b>MEHDI GOLD AI PRO</b>
""")
        print(f"🎉 LOT UPGRADED: {old_tier['current_lot']} → {new_tier['current_lot']}")

    if daily_profit >= DAILY_TARGET_USD and close_data["result"] in ("WIN", "PARTIAL_WIN"):
        send_signal(f"""
🎯 <b>DAILY TARGET REACHED!</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>Today's Profit</b> : ${daily_profit:+.2f}

🇲🇦 <b>Today MAD</b> : {money_to_mad(daily_profit):+.0f}

🎯 <b>Target was</b> : ${DAILY_TARGET_USD}

━━━━━━━━━━━━━━━━━━━━

✅ <b>Goal achieved for today!</b>

🤖 <b>MEHDI GOLD AI PRO</b>
""")
        print(f"🎯 DAILY TARGET HIT: ${daily_profit:.2f}")

    active_trade = None
    last_signal_time = datetime.now()
    time_warning_sent = False


# =====================================================
# BOT LOOP
# =====================================================

def bot_loop():
    global active_trade, last_signal_time, time_warning_sent
    global total_profit, daily_profit, current_day

    while True:
        for symbol in SYMBOLS:
            try:
                # New day reset
                today = date.today()
                if current_day is None:
                    current_day = today
                elif today != current_day:
                    current_day = today
                    daily_profit = 0.0
                    print(f"New day - daily profit reset")

                # Send news alerts for upcoming high-impact events
                check_and_send_news_alert()

                # ⏰ تنبيه وقت الإغلاق
                check_close_time_alert()

                # CHECK ACTIVE TRADE
                if active_trade is not None:
                    check_active_trade()
                    if active_trade is None:
                        time.sleep(SLEEP_TIME)
                        continue
                    time.sleep(SLEEP_TIME)
                    continue

                # CHECK DAILY TARGET
                if daily_profit >= DAILY_TARGET_USD:
                    print(f"Daily target reached (${daily_profit:.2f}/${DAILY_TARGET_USD})")
                    time.sleep(300)
                    continue

                # LOOK FOR NEW SIGNAL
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

                # ==============================
                # NEWS FILTER - Check before entering
                # ==============================
                if USE_NEWS_FILTER:
                    safe, news_reason, blocking = is_safe_to_trade()

                    if not safe:
                        print(f"{symbol}: Trade BLOCKED by news filter")
                        print(f"  → {news_reason}")

                        # Send blocked alert (don't spam - only once per blocking event)
                        block_msg = format_trade_blocked(news_reason)
                        send_signal(block_msg)

                        # Set cooldown to avoid repeated alerts
                        last_signal_time = datetime.now()
                        time.sleep(300)  # Wait 5 min before checking again
                        continue

                # Cooldown
                if last_signal_time is not None:
                    elapsed = (datetime.now() - last_signal_time).total_seconds() / 60
                    if elapsed < SIGNAL_COOLDOWN_MINUTES:
                        remaining = SIGNAL_COOLDOWN_MINUTES - elapsed
                        print(f"{symbol}: Cooldown ({remaining:.0f}min)")
                        continue

                # Duplicate check
                if not is_new_signal(symbol, signal["signal"], signal["price"]):
                    print(f"{symbol}: Duplicate")
                    continue

                # Daily limit
                if total_trades() >= 6:
                    print(f"{symbol}: Daily limit reached")
                    continue

                # ==============================
                # EXECUTE TRADE
                # ==============================
                trade = trade_info(total_profit)
                lot = trade["current_lot"]

                message = f"""
🎯 <b>NEW SIGNAL - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

📊 <b>{symbol}</b> | M5 Entry / M15 Trend
🕐 <b>Time:</b> {datetime.now().strftime("%H:%M")}
🔔 <b>Signal:</b> {signal["signal"]}
💵 <b>Price:</b> {signal["price"]}
🛑 <b>SL:</b> {signal["sl"]} <b>(-{SL_POINTS}pts / -${SL_POINTS} / -{SL_POINTS * 10} MAD)</b>

🎯 <b>Take Profits:</b>
• TP1: {signal["tp1"]} (+{TP1_POINTS}pts / +${TP1_POINTS})
• TP2: {signal["tp2"]} (+{TP2_POINTS}pts / +${TP2_POINTS})
• TP3: {signal["tp3"]} (+{TP3_POINTS}pts / +${TP3_POINTS})

📊 <b>Confidence:</b> {signal["confidence"]}
📦 <b>Lot:</b> {lot} | Tier: {trade["tier"]}

━━━━━━━━━━━━━━━━━━━━

📋 <b>Exit Plan</b> :
TP1 (+{TP1_POINTS}pts) → BreakEven
TP2 (+{TP2_POINTS}pts) → Close 70%
TP3 (+{TP3_POINTS}pts) → Close 100%
⏱️ → Auto close at {MAX_TRADE_MINUTES}min
📰 → News filter: Active ✅
⏰ → Close alert: {CLOSE_TIME} (Casa) ✅

━━━━━━━━━━━━━━━━━━━━

📈 <b>Profit Progress</b> :
Total: ${total_profit:+.2f} ({money_to_mad(total_profit):+.0f} MAD)
Today: ${daily_profit:+.2f} / ${DAILY_TARGET_USD} target

━━━━━━━━━━━━━━━━━━━━

🤖 Bot tracking this trade

⚠️ <i>Not financial advice - Always use SL</i>

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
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
✅ <b>MEHDI GOLD AI PRO V4 - STARTED</b>

━━━━━━━━━━━━━━━━━━━━

📊 Pair : XAU/USD
⏱️ Timeframe : M5 Entry / M15 Trend
🧠 Strategy : SMC + Multi-Indicator
📰 News Filter : {"✅ Active" if USE_NEWS_FILTER else "❌ Disabled"}
⏰ Close Alert : {CLOSE_TIME} (Casa) {"✅ Active" if CLOSE_ALERT_ENABLED else "❌ Disabled"}

⚙️ <b>Settings</b> :
• SL: {SL_POINTS} points (fixed)
• TP1: {TP1_POINTS} pts → ${TP1_POINTS} / {TP1_POINTS * 10} MAD
• TP2: {TP2_POINTS} pts → ${TP2_POINTS} / {TP2_POINTS * 10} MAD
• TP3: {TP3_POINTS} pts → ${TP3_POINTS} / {TP3_POINTS * 10} MAD
• Max 6 trades/day | Max {MAX_TRADE_MINUTES}min

━━━━━━━━━━━━━━━━━━━━

💼 <b>Capital System</b> :
• Start: ${ACCOUNT_BALANCE} → {LOT_START} lot
• Each +${PROFIT_TO_UPGRADE} profit → +0.01 lot
• Current Tier: {tier['tier']} | Lot: {tier['current_lot']}

🎯 <b>Daily Target</b> : ${DAILY_TARGET_USD} (≈{DAILY_TARGET_USD * 10} MAD)

━━━━━━━━━━━━━━━━━━━━

⏰ <b>Close Time Alerts</b> :
• Close time: {CLOSE_TIME} (Casablanca)
• Alerts: {', '.join(str(m) + 'min' for m in ALERT_MINUTES_BEFORE)} before
• Shows current trade P&L in alert

━━━━━━━━━━━━━━━━━━━━

📰 <b>News Filter</b> :
• Source: Forex Factory Economic Calendar
• Blocks trades 30min before/after High impact
• Blocks 15min for gold-related Medium impact
• Sends alerts 1h before high-impact news
• Caching: 30 min (avoids rate limits)

━━━━━━━━━━━━━━━━━━━━

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
""")

    Thread(target=bot_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
