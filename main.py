import os
import time
import json
from threading import Thread
from datetime import datetime, date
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
)
from market import get_data
from strategy import analyze, check_exit, format_close_signal
from telegram_bot import send_signal
from memory import is_new_signal, reset_memory
from risk import trade_info, get_tier_info
from logger import save_trade, total_trades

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


@app.route("/")
def home():
    return "MEHDI GOLD AI PRO V4 ONLINE"


# =====================================================
# P&L CONVERTER
# =====================================================

def pnl_to_money(pnl_points, lot):
    """نقاط → فلوس: 0.01 lot = $1/point"""
    return pnl_points * lot * 100


def money_to_mad(usd):
    """دولار → درهم (1 USD ≈ 10 MAD)"""
    return usd * 10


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

    # PRE-CLOSE WARNING (5 min before)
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

    # CHECK EXIT
    close_data = check_exit(active_trade, df5, df15)

    if close_data is None:
        print(f"Active: {active_trade['signal']} | {elapsed:.1f}min | {remaining:.0f}min left")
        return

    close_msg = format_close_signal(close_data)
    if close_msg:
        send_signal(close_msg)
        print(f"Close sent: {close_data['exit_type']} ({close_data['result']})")

    # TP1/TP2 = partial, trade continues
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

    # FULL CLOSE - update profits
    pnl = close_data["pnl_points"]
    lot_used = active_trade.get("lot", LOT_START)
    pnl_usd = pnl_to_money(pnl, lot_used)
    pnl_mad = money_to_mad(pnl_usd)

    total_profit += pnl_usd
    daily_profit += pnl_usd

    print(f"P&L: {pnl:+.2f} pts = ${pnl_usd:+.2f} | {pnl_mad:+.0f} MAD")
    print(f"Total: ${total_profit:+.2f} | Daily: ${daily_profit:+.2f}")

    # Check tier upgrade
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

    # Check daily target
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
                # Reset daily profit at new day
                today = date.today()
                if current_day is None:
                    current_day = today
                elif today != current_day:
                    current_day = today
                    daily_profit = 0.0
                    print(f"New day - daily profit reset")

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
                    print(f"Daily target reached (${daily_profit:.2f}/${DAILY_TARGET_USD}) - waiting for new day")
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
                    print(f"{symbol}: Daily limit (6/6)")
                    continue

                # TRADE INFO
                trade = trade_info(signal, total_profit)
                lot = trade["lot"]

                # SEND ENTRY SIGNAL
                message = f"""
🚨 <b>MEHDI GOLD AI PRO V4</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>PAIR</b> : {symbol}

📈 <b>SIGNAL</b> : {signal["signal"]}

💵 <b>ENTRY</b> : {signal["price"]}

━━━━━━━━━━━━━━━━━━━━

🎯 <b>Take Profit</b> :

TP1 : {signal["tp1"]} (+{TP1_POINTS}pts = ${trade["tp1_money"]} / {trade["tp1_mad"]:.0f} MAD)

TP2 : {signal["tp2"]} (+{TP2_POINTS}pts = ${trade["tp2_money"]} / {trade["tp2_mad"]:.0f} MAD)

TP3 : {signal["tp3"]} (+{TP3_POINTS}pts = ${trade["tp3_money"]} / {trade["tp3_mad"]:.0f} MAD)

🛑 <b>Stop Loss</b> : {signal["sl"]} (-{SL_POINTS}pts = -${trade["sl_money"]} / -{trade["sl_mad"]:.0f} MAD)

📊 <b>Confidence</b> : {signal["confidence"]}

━━━━━━━━━━━━━━━━━━━━

💼 <b>Capital</b> : ${ACCOUNT_BALANCE + total_profit:.2f}

📦 <b>Lot Size</b> : {lot} (${trade["dollar_per_point"]:.0f}/point)

📊 <b>Tier</b> : {trade["tier"]} → Next: {trade["next_lot"]} lot (+${trade["profit_to_next"]:.0f})

━━━━━━━━━━━━━━━━━━━━

📋 <b>Exit Plan</b> :
TP1 (+{TP1_POINTS}pts) → BreakEven
TP2 (+{TP2_POINTS}pts) → Close 70%
TP3 (+{TP3_POINTS}pts) → Close 100%
⏱️ → Auto close at {MAX_TRADE_MINUTES}min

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

                # SAVE ACTIVE TRADE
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

📊 <b>Pair</b> : XAU/USD
⏱️ <b>Timeframe</b> : M5 Entry / M15 Trend
🧠 <b>Strategy</b> : SMC + Multi-Indicator

⚙️ <b>Settings</b> :
• SL: {SL_POINTS} points (fixed)
• TP1: {TP1_POINTS} pts → ${TP1_POINTS * 1} / {TP1_POINTS * 10} MAD
• TP2: {TP2_POINTS} pts → ${TP2_POINTS * 1} / {TP2_POINTS * 10} MAD
• TP3: {TP3_POINTS} pts → ${TP3_POINTS * 1} / {TP3_POINTS * 10} MAD
• Max 6 trades/day | Max {MAX_TRADE_MINUTES}min duration

━━━━━━━━━━━━━━━━━━━━

💼 <b>Capital System</b> :
• Start: ${ACCOUNT_BALANCE} → {LOT_START} lot
• Each +${PROFIT_TO_UPGRADE} profit → +0.01 lot
• Current Tier: {tier['tier']} | Lot: {tier['current_lot']}

🎯 <b>Daily Target</b> : ${DAILY_TARGET_USD} (≈{DAILY_TARGET_USD * 10} MAD)

━━━━━━━━━━━━━━━━━━━━

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
""")

    Thread(target=bot_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
