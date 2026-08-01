import os
import time
import json
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from threading import Thread
from flask import Flask

from config import (
    SYMBOLS,
    SLEEP_TIME,
    SEND_START_MESSAGE,
    MAX_TRADE_MINUTES,
    SIGNAL_COOLDOWN_MINUTES,
    CONFIRM_TIMEFRAME,
    MIN_CONFIDENCE
)

from market import get_data
from strategy import analyze, check_exit, format_close_signal
from telegram_bot import send_signal
from memory import is_new_signal, reset_memory
from risk import trade_info
from logger import save_trade, total_trades

app = Flask(__name__)

# =====================================================
# ACTIVE TRADE TRACKER
# =====================================================

active_trade = None
last_signal_time = None
time_warning_sent = False  # باش ما نصيفطوش إشعار الوقت بزاف

@app.route("/")
def home():
    return "MEHDI GOLD AI PRO V4 ONLINE"


# =====================================================
# CHECK AND CLOSE ACTIVE TRADE
# =====================================================

def check_active_trade():
    """Check if the active trade should be closed"""

    global active_trade, last_signal_time, time_warning_sent

    if active_trade is None:
        return

    symbol = SYMBOLS[0]

    # Fetch fresh data
    df5 = get_data(symbol, "5min")
    df15 = get_data(symbol, CONFIRM_TIMEFRAME)

    if df5 is None:
        return

    # ==========================================
    # PRE-CLOSE WARNING (5 minutes before)
    # ==========================================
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

Check your position and decide:
• Close now manually
• Wait for auto-close
• Or TP/SL will trigger first

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO</b>
"""
        send_signal(warning_msg)
        print(f"Pre-close warning sent ({remaining:.0f} min remaining)")

    # ==========================================
    # CHECK EXIT CONDITIONS
    # ==========================================
    close_data = check_exit(active_trade, df5, df15)

    if close_data is None:
        print(f"Active trade: {active_trade['signal']} | {elapsed:.1f}min elapsed | {remaining:.0f}min remaining")
        return

    # Send close signal
    close_msg = format_close_signal(close_data)
    if close_msg:
        send_signal(close_msg)
        print(f"Close signal sent: {close_data['exit_type']} ({close_data['result']})")

    # TP1 = BreakEven only, trade continues
    if close_data["exit_type"] == "TP1_HIT":
        print("TP1 hit - moved to BreakEven, trade continues")
        active_trade["sl"] = active_trade["entry_price"]
        return
    elif close_data["exit_type"] == "TP2_HIT":
        print("TP2 hit - closed 70%, trailing remaining 30%")
        active_trade["sl"] = active_trade["entry_price"]
        return

    # Full close
    active_trade = None
    last_signal_time = datetime.now()
    time_warning_sent = False
    print("Trade fully closed. Bot will look for new signals.")


# =====================================================
# BOT LOOP
# =====================================================

def bot_loop():

    global active_trade, last_signal_time, time_warning_sent

    while True:

        for symbol in SYMBOLS:

            try:

                # ==========================================
                # STEP 1: CHECK ACTIVE TRADE FOR EXIT
                # ==========================================

                if active_trade is not None:
                    check_active_trade()

                    if active_trade is None:
                        time.sleep(SLEEP_TIME)
                        continue

                    time.sleep(SLEEP_TIME)
                    continue

                # ==========================================
                # STEP 2: LOOK FOR NEW ENTRY SIGNAL
                # ==========================================

                print(f"Scanning {symbol} for new signal...")

                df5 = get_data(symbol, "5min")
                df15 = get_data(symbol, CONFIRM_TIMEFRAME)

                if df5 is None or df15 is None:
                    print(f"{symbol}: No Data")
                    continue

                signal = analyze(df5, df15)

                if signal is None:
                    print(f"{symbol}: No Signal")
                    continue

                # Cooldown check
                if last_signal_time is not None:
                    elapsed = (datetime.now() - last_signal_time).total_seconds() / 60
                    if elapsed < SIGNAL_COOLDOWN_MINUTES:
                        remaining = SIGNAL_COOLDOWN_MINUTES - elapsed
                        print(f"{symbol}: Cooldown ({remaining:.0f}min left)")
                        continue

                # Duplicate check
                if not is_new_signal(symbol, signal["signal"], signal["price"]):
                    print(f"{symbol}: Duplicate Signal")
                    continue

                # Daily limit check (6 trades max)
                if total_trades() >= 6:
                    print(f"{symbol}: Daily limit reached (6/6)")
                    continue

                # ==========================================
                # SEND ENTRY SIGNAL
                # ==========================================

                trade = trade_info(signal)

                message = f"""
🚨 <b>MEHDI GOLD AI PRO V4</b>

━━━━━━━━━━━━━━━━━━━━

💰 <b>PAIR</b> : {symbol}

📈 <b>SIGNAL</b> : {signal["signal"]}

💵 <b>ENTRY</b> : {signal["price"]}

🎯 <b>TP1</b> : {signal["tp1"]}

🎯 <b>TP2</b> : {signal["tp2"]}

🎯 <b>TP3</b> : {signal["tp3"]}

🛑 <b>STOP LOSS</b> : {signal["sl"]}

📊 <b>CONFIDENCE</b> : {signal["confidence"]}

━━━━━━━━━━━━━━━━━━━━

💼 <b>Capital</b> : {trade["capital"]}$

📦 <b>Lot Size</b> : {trade["lot"]}

⚖️ <b>Risk Reward</b> : 1:{trade["rr"]}

⚠️ <b>Risk</b> : {trade["risk"]}%

━━━━━━━━━━━━━━━━━━━━

📋 <b>Exit Plan</b> :
TP1 → Move to BreakEven
TP2 → Close 70%
TP3 → Close 100%
⏱️ → Auto close at {MAX_TRADE_MINUTES}min
⚠️ → Warning 5min before close

━━━━━━━━━━━━━━━━━━━━

🤖 Bot will track this trade and send CLOSE signal

⚠️ <i>Not financial advice - Always use SL</i>

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
"""

                send_signal(message)

                # ==========================================
                # SAVE AS ACTIVE TRADE
                # ==========================================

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
                }

                last_signal_time = datetime.now()
                time_warning_sent = False

                # Log trade
                save_trade(symbol, signal, trade)

                print(f"{symbol}: Signal Sent - Active trade created")

            except Exception as e:

                print(f"{symbol}: ERROR -> {e}")

        time.sleep(SLEEP_TIME)


if __name__ == "__main__":

    print("MEHDI GOLD AI PRO V4 STARTED")

    reset_memory()

    if SEND_START_MESSAGE:
        send_signal("""
✅ <b>MEHDI GOLD AI PRO V4 STARTED</b>

━━━━━━━━━━━━━━━━━━━━

📊 Pair : XAU/USD
⏱ Timeframe : M5 Entry / M15 Trend
🧠 Strategy : SMC + Multi-Indicator

📌 <b>Features</b>:
• Trade tracking system
• Auto close signals
• TP1 → BreakEven
• TP2 → Close 70%
• TP3 → Close 100%
• SL → Close at loss
• ⏱️ Auto close at 45min
• ⚠️ Warning 5min before close
• Trend/MACD reversal detection
• Max 6 trades per day

━━━━━━━━━━━━━━━━━━━━

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
""")

    Thread(
        target=bot_loop,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
