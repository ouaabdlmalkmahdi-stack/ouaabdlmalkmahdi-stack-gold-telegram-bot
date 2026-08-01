import os
import time
import json
from threading import Thread
from datetime import datetime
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
)

from market import get_data
from strategy import analyze, check_exit, format_close_signal
from telegram_bot import send_signal
from memory import is_new_signal, reset_memory
from risk import trade_info, get_tier_info
from logger import save_trade, total_trades

app = Flask(__name__)

# =====================================================
# ACTIVE TRADE TRACKER
# =====================================================

active_trade = None
last_signal_time = None
time_warning_sent = False

# تتبع الربح الإجمالي
total_profit = 0.0

@app.route("/")
def home():
    return "MEHDI GOLD AI PRO V4 ONLINE"


# =====================================================
# CHECK AND CLOSE ACTIVE TRADE
# =====================================================

def check_active_trade():
    global active_trade, last_signal_time, time_warning_sent, total_profit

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
        warning_msg = f"""
⚠️ <b>PRE-CLOSE WARNING</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>Active Trade</b> : {active_trade['signal']}

💵 <b>Entry</b> : {active_trade['entry_price']}

⏱️ <b>Elapsed</b> : {elapsed:.0f} minutes

⏳ <b>Remaining</b> : {remaining:.0f} minutes

━━━━━━━━━━━━━━━━━━━━

📌 Trade will auto-close in {remaining:.0f} minutes

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO</b>
"""
        send_signal(warning_msg)
        print(f"Pre-close warning sent ({remaining:.0f} min remaining)")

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
        return
    elif close_data["exit_type"] == "TP2_HIT":
        print("TP2 hit - 70% closed, trailing 30%")
        active_trade["sl"] = active_trade["entry_price"]
        return

    # Full close - update profit
    pnl = close_data["pnl_points"]
    lot_used = active_trade.get("lot", LOT_START)
    # XAUUSD: 0.01 lot = $1 per $1 move = $1 per point
    pnl_money = pnl * lot_used * 100 / 100  # simplified: pnl_points * lot * pip_value/100
    # Actually: pnl_points (in $) × lot × 100 (oz) = $ ... but points here are $1 moves
    # 0.01 lot × $1 move = $1, so pnl_money = pnl_points × lot × 100
    pnl_money = pnl_points_to_money(pnl, lot_used)

    total_profit += pnl_money
    print(f"P&L: {pnl:+.2f} pts = ${pnl_money:+.2f} | Total profit: ${total_profit:+.2f}")

    active_trade = None
    last_signal_time = datetime.now()
    time_warning_sent = False

    # Check if lot tier upgraded
    tier = get_tier_info(total_profit)
    print(f"Current Tier: {tier['tier']} | Lot: {tier['current_lot']} | Next at ${tier['profit_to_next_tier']:.2f} more")


def pnl_points_to_money(pnl_points, lot):
    """حول النقاط لفلوس"""
    # XAUUSD: 1 lot = 100 oz, $1 move = $100 per lot
    # 0.01 lot: $1 move = $1
    return pnl_points * lot * 100


# =====================================================
# BOT LOOP
# =====================================================

def bot_loop():
    global active_trade, last_signal_time, time_warning_sent, total_profit

    while True:
        for symbol in SYMBOLS:
            try:
                # CHECK ACTIVE TRADE
                if active_trade is not None:
                    check_active_trade()
                    if active_trade is None:
                        time.sleep(SLEEP_TIME)
                        continue
                    time.sleep(SLEEP_TIME)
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

                # TRADE INFO with lot progression
                trade = trade_info(signal, total_profit)
                lot = trade["lot"]

                # SEND ENTRY SIGNAL
                message = f"""
🚨 <b>MEHDI GOLD AI PRO V4</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>PAIR</b> : {symbol}

📈 <b>SIGNAL</b> : {signal["signal"]}

💵 <b>ENTRY</b> : {signal["price"]}

🎯 <b>TP1</b> : {signal["tp1"]} ({TP1_POINTS} pts)

🎯 <b>TP2</b> : {signal["tp2"]} ({TP2_POINTS} pts)

🎯 <b>TP3</b> : {signal["tp3"]} ({TP3_POINTS} pts)

🛑 <b>STOP LOSS</b> : {signal["sl"]} ({SL_POINTS} pts)

📊 <b>CONFIDENCE</b> : {signal["confidence"]}

━━━━━━━━━━━━━━━━━━━━

💼 <b>Capital</b> : ${trade["capital"]}

📦 <b>Lot Size</b> : {lot}

📊 <b>Tier</b> : {trade["tier"]}

🎯 <b>Next Lot</b> : {trade["next_lot"]} (at +${trade["profit_to_next"]:.0f})

💵 <b>Risk</b> : ${trade["sl_money"]} ({trade["risk"]}%)

💰 <b>TP3 Profit</b> : ${trade["tp3_money"]}

━━━━━━━━━━━━━━━━━━━━

📋 <b>Exit Plan</b> :
TP1 ({TP1_POINTS}pts) → BreakEven
TP2 ({TP2_POINTS}pts) → Close 70%
TP3 ({TP3_POINTS}pts) → Close 100%
⏱️ → Auto close at {MAX_TRADE_MINUTES}min
⚠️ → Warning 5min before

━━━━━━━━━━━━━━━━━━━━

📈 <b>Profit Progress</b> :
Total: ${total_profit:+.2f}
Next tier at: +${trade["profit_to_next"]:.0f}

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
✅ <b>MEHDI GOLD AI PRO V4 STARTED</b>

━━━━━━━━━━━━━━━━━━━━

📊 Pair : XAU/USD
⏱ Timeframe : M5 Entry / M15 Trend
🧠 Strategy : SMC + Multi-Indicator

⚙️ <b>Settings</b> :
• SL: {SL_POINTS} points (fixed)
• TP1: {TP1_POINTS} pts → BreakEven
• TP2: {TP2_POINTS} pts → Close 70%
• TP3: {TP3_POINTS} pts → Close 100%
• Max 6 trades/day
• Max duration: {MAX_TRADE_MINUTES}min
• ⚠️ Warning 5min before close

💼 <b>Capital System</b> :
• Start: ${200} → {LOT_START} lot
• Every +${PROFIT_TO_UPGRADE} profit → +0.01 lot
• Current Tier: {tier['tier']} | Lot: {tier['current_lot']}

━━━━━━━━━━━━━━━━━━━━

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
""")

    Thread(target=bot_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
