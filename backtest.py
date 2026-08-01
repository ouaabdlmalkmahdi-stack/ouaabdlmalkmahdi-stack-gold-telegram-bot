"""
 ==========================================
  BACKTEST - MEHDI GOLD AI PRO V4
  Fixed Points System | SL 25pts | TP 8/15/25pts
  Max 6 trades per day
 ==========================================
"""

import argparse
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from config import (
    API_KEY, SYMBOLS, TIMEFRAME, CONFIRM_TIMEFRAME,
    MAX_TRADE_MINUTES, MIN_CONFIDENCE,
    SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS,
    MAX_TRADES_PER_DAY
)
from strategy import analyze, calculate_indicators


# =====================================================
# FETCH HISTORICAL DATA
# =====================================================

def fetch_history(symbol, interval, days=30):
    outputsize = min(days * 288, 5000)

    url = (
        f"https://api.twelvedata.com/time_series"
        f"?symbol={symbol}"
        f"&interval={interval}"
        f"&outputsize={outputsize}"
        f"&apikey={API_KEY}"
    )

    print(f"Fetching {symbol} {interval} ({days} days, {outputsize} candles)...")

    try:
        response = requests.get(url, timeout=30)
        data = response.json()

        if "values" not in data:
            print(f"API Error: {data.get('message', data)}")
            return None

        df = pd.DataFrame(data["values"])
        df = df.rename(columns={"datetime": "time"})
        df = df.iloc[::-1].reset_index(drop=True)

        for col in ["open", "high", "low", "close", "volume"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df["time"] = pd.to_datetime(df["time"])
        df = df.dropna()

        print(f"Got {len(df)} candles from {df['time'].iloc[0]} to {df['time'].iloc[-1]}")
        return df

    except Exception as e:
        print(f"Fetch error: {e}")
        return None


# =====================================================
# RUN BACKTEST
# =====================================================

def run_backtest(df5, df15, days=30):
    trades = []
    current_trade = None
    trades_today = {}
    cooldown_until = None

    start_idx = 220

    print(f"\nRunning backtest on {len(df5) - start_idx} candles...")
    print(f"SL: {SL_POINTS}pts | TP1: {TP1_POINTS}pts | TP2: {TP2_POINTS}pts | TP3: {TP3_POINTS}pts")
    print(f"Min Confidence: {MIN_CONFIDENCE}% | Max trades/day: {MAX_TRADES_PER_DAY}")
    print("=" * 60)

    for i in range(start_idx, len(df5) - 1):
        window5 = df5.iloc[:i+1].copy()
        window15 = df15.iloc[:i+1].copy() if len(df15) > i else None

        if window15 is None or len(window15) < 220:
            continue

        current_time = df5["time"].iloc[i]
        current_day = current_time.date()

        # 1. CHECK ACTIVE TRADE EXIT
        if current_trade is not None:
            exit_result = _simulate_exit(current_trade, window5, window15, current_time)

            if exit_result is not None:
                exit_result["entry_time"] = current_trade["entry_time"]
                exit_result["exit_time"] = current_time
                trades.append(exit_result)

                if exit_result["exit_type"] == "TP1_HIT":
                    current_trade["sl"] = current_trade["entry_price"]
                    current_trade["tp1_hit"] = True
                elif exit_result["exit_type"] == "TP2_HIT":
                    current_trade["sl"] = current_trade["entry_price"]
                    current_trade["tp2_hit"] = True
                else:
                    current_trade = None
                continue

        # 2. LOOK FOR NEW ENTRY
        if current_trade is not None:
            continue

        if cooldown_until and current_time < cooldown_until:
            continue

        if current_day not in trades_today:
            trades_today[current_day] = 0

        if trades_today[current_day] >= MAX_TRADES_PER_DAY:
            continue

        signal = analyze(window5, window15)

        if signal is None:
            continue

        current_trade = {
            "signal": signal["signal"],
            "entry_price": signal["price"],
            "sl": signal["sl"],
            "tp1": signal["tp1"],
            "tp2": signal["tp2"],
            "tp3": signal["tp3"],
            "entry_time": current_time,
            "entry_idx": i,
            "tp1_hit": False,
            "tp2_hit": False,
            "tp3_hit": False,
            "confidence": signal["confidence"],
        }

        trades_today[current_day] += 1
        cooldown_until = current_time + timedelta(minutes=10)

        print(f"[{current_time}] ENTRY {signal['signal']} @ {signal['price']} | SL: {signal['sl']} ({SL_POINTS}pts) | TP1: {signal['tp1']} ({TP1_POINTS}pts) | TP3: {signal['tp3']} ({TP3_POINTS}pts) | Conf: {signal['confidence']}")

    # Close remaining
    if current_trade is not None:
        last_price = float(df5["close"].iloc[-1])
        pnl = (last_price - current_trade["entry_price"]) if current_trade["signal"] == "BUY" else (current_trade["entry_price"] - last_price)
        trades.append({
            "exit_type": "END_OF_DATA",
            "direction": current_trade["signal"],
            "entry_price": current_trade["entry_price"],
            "current_price": round(last_price, 2),
            "pnl_points": round(pnl, 2),
            "pnl_percent": round((pnl / current_trade["entry_price"]) * 100, 2),
            "result": "OPEN",
            "exit_time": df5["time"].iloc[-1],
            "entry_time": current_trade["entry_time"],
            "elapsed_minutes": 0,
        })

    return trades


# =====================================================
# SIMULATE EXIT - FIXED POINTS
# =====================================================

def _simulate_exit(trade, df5, df15, current_time):
    last = df5.iloc[-1]
    current_high = float(last["high"])
    current_low = float(last["low"])
    current_close = float(last["close"])

    direction = trade["signal"]
    entry = trade["entry_price"]

    candles_elapsed = df5.index.get_loc(df5.index[-1]) - trade["entry_idx"]
    elapsed_minutes = candles_elapsed * 5

    # SL
    if direction == "BUY" and current_low <= trade["sl"]:
        return _make_exit(trade, current_close, "SL_HIT", "Stop Loss hit", elapsed_minutes, "LOSS")
    elif direction == "SELL" and current_high >= trade["sl"]:
        return _make_exit(trade, current_close, "SL_HIT", "Stop Loss hit", elapsed_minutes, "LOSS")

    # TP3
    if not trade.get("tp3_hit"):
        if direction == "BUY" and current_high >= trade["tp3"]:
            return _make_exit(trade, current_close, "TP3_HIT", "TP3 reached", elapsed_minutes, "WIN", "TP3")
        elif direction == "SELL" and current_low <= trade["tp3"]:
            return _make_exit(trade, current_close, "TP3_HIT", "TP3 reached", elapsed_minutes, "WIN", "TP3")

    # TP2
    if not trade.get("tp2_hit"):
        if direction == "BUY" and current_high >= trade["tp2"]:
            trade["tp2_hit"] = True
            return _make_exit(trade, current_close, "TP2_HIT", "TP2 reached", elapsed_minutes, "PARTIAL_WIN", "TP2")
        elif direction == "SELL" and current_low <= trade["tp2"]:
            trade["tp2_hit"] = True
            return _make_exit(trade, current_close, "TP2_HIT", "TP2 reached", elapsed_minutes, "PARTIAL_WIN", "TP2")

    # TP1
    if not trade.get("tp1_hit"):
        if direction == "BUY" and current_high >= trade["tp1"]:
            trade["tp1_hit"] = True
            return _make_exit(trade, current_close, "TP1_HIT", "TP1 reached", elapsed_minutes, "BREAK_EVEN", "TP1")
        elif direction == "SELL" and current_low <= trade["tp1"]:
            trade["tp1_hit"] = True
            return _make_exit(trade, current_close, "TP1_HIT", "TP1 reached", elapsed_minutes, "BREAK_EVEN", "TP1")

    # Time limit
    if elapsed_minutes >= MAX_TRADE_MINUTES:
        return _make_exit(trade, current_close, "TIME_LIMIT", f"Time limit ({MAX_TRADE_MINUTES}min)", elapsed_minutes, "TIME_EXIT")

    # Trend reversal (15min)
    try:
        df15_calc = calculate_indicators(df15)
        c15 = df15_calc.iloc[-1]
        if direction == "BUY" and c15["EMA20"] < c15["EMA50"]:
            return _make_exit(trade, current_close, "TREND_REVERSAL", "Trend reversed 15min", elapsed_minutes, "REVERSAL")
        elif direction == "SELL" and c15["EMA20"] > c15["EMA50"]:
            return _make_exit(trade, current_close, "TREND_REVERSAL", "Trend reversed 15min", elapsed_minutes, "REVERSAL")
    except:
        pass

    return None


def _make_exit(trade, current_price, exit_type, reason, elapsed_minutes, result, tp_level=None):
    direction = trade["signal"]
    entry = trade["entry_price"]

    if direction == "BUY":
        pnl = current_price - entry
    else:
        pnl = entry - current_price

    return {
        "exit_type": exit_type,
        "direction": direction,
        "entry_price": entry,
        "current_price": round(current_price, 2),
        "sl": trade["sl"],
        "tp1": trade["tp1"],
        "tp2": trade["tp2"],
        "tp3": trade["tp3"],
        "tp_level": tp_level,
        "reason": reason,
        "result": result,
        "elapsed_minutes": round(elapsed_minutes, 1),
        "pnl_points": round(pnl, 2),
        "pnl_percent": round((pnl / entry) * 100, 2) if entry != 0 else 0,
    }


# =====================================================
# GENERATE REPORT
# =====================================================

def generate_report(trades, days):
    if not trades:
        return "No trades in backtest period."

    total = len(trades)
    wins = sum(1 for t in trades if t["result"] in ("WIN", "PARTIAL_WIN"))
    losses = sum(1 for t in trades if t["result"] == "LOSS")
    break_evens = sum(1 for t in trades if t["result"] == "BREAK_EVEN")
    time_exits = sum(1 for t in trades if t["result"] == "TIME_EXIT")
    reversals = sum(1 for t in trades if t["result"] == "REVERSAL")
    opens = sum(1 for t in trades if t["result"] == "OPEN")

    # Win rate = wins + break evens (no loss) / total
    no_loss = wins + break_evens + time_exits
    win_rate = (no_loss / total) * 100 if total > 0 else 0
    pure_win_rate = (wins / total) * 100 if total > 0 else 0

    total_pnl = sum(t["pnl_points"] for t in trades)
    total_pnl_pct = sum(t["pnl_percent"] for t in trades)

    best_trade = max(trades, key=lambda x: x["pnl_points"])
    worst_trade = min(trades, key=lambda x: x["pnl_points"])

    max_win_streak = 0
    max_loss_streak = 0
    current_win = 0
    current_loss = 0

    for t in trades:
        if t["pnl_points"] > 0:
            current_win += 1
            current_loss = 0
            max_win_streak = max(max_win_streak, current_win)
        elif t["pnl_points"] < 0:
            current_loss += 1
            current_win = 0
            max_loss_streak = max(max_loss_streak, current_loss)
        else:
            current_win = 0
            current_loss = 0

    avg_duration = sum(t.get("elapsed_minutes", 0) for t in trades) / total if total > 0 else 0

    exit_counts = {}
    for t in trades:
        et = t["exit_type"]
        exit_counts[et] = exit_counts.get(et, 0) + 1

    gross_profit = sum(t["pnl_points"] for t in trades if t["pnl_points"] > 0)
    gross_loss = abs(sum(t["pnl_points"] for t in trades if t["pnl_points"] < 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    report = f"""
📊 <b>BACKTEST REPORT - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

📅 <b>Period</b> : {days} days
⚙️ <b>SL</b> : {SL_POINTS} pts | <b>TP1</b> : {TP1_POINTS} pts | <b>TP2</b> : {TP2_POINTS} pts | <b>TP3</b> : {TP3_POINTS} pts

📈 <b>Total Trades</b> : {total}

✅ <b>Wins</b> : {wins}
❌ <b>Losses</b> : {losses}
⚠️ <b>Break Even</b> : {break_evens}
⏱️ <b>Time Exits</b> : {time_exits}
🔄 <b>Reversals</b> : {reversals}

━━━━━━━━━━━━━━━━━━━━

📊 <b>Pure Win Rate</b> : {pure_win_rate:.1f}%
🛡️ <b>No-Loss Rate</b> : {win_rate:.1f}%

💰 <b>Total P&L</b> : {total_pnl:+.2f} points
📊 <b>Total P&L %</b> : {total_pnl_pct:+.2f}%

⚖️ <b>Profit Factor</b> : {profit_factor:.2f}

🔥 <b>Best Win Streak</b> : {max_win_streak}
❄️ <b>Worst Loss Streak</b> : {max_loss_streak}

⏱️ <b>Avg Duration</b> : {avg_duration:.0f} min

━━━━━━━━━━━━━━━━━━━━

🟢 <b>Best Trade</b> : {best_trade['direction']} {best_trade['pnl_points']:+.2f} pts
🔴 <b>Worst Trade</b> : {worst_trade['direction']} {worst_trade['pnl_points']:+.2f} pts

━━━━━━━━━━━━━━━━━━━━

📋 <b>Exit Breakdown</b> :
"""

    for et, count in sorted(exit_counts.items(), key=lambda x: -x[1]):
        pct = (count / total) * 100
        report += f"  {et}: {count} ({pct:.0f}%)\n"

    report += f"""
━━━━━━━━━━━━━━━━━━━━

💼 <b>Lot Progression</b> :
• Start: 0.01 lot ($200)
• +$100 profit → 0.02 lot
• +$200 profit → 0.03 lot
• Each $100 → +0.01 lot

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO - Backtest</b>
"""

    return report, {
        "total": total,
        "wins": wins,
        "losses": losses,
        "win_rate": win_rate,
        "pure_win_rate": pure_win_rate,
        "total_pnl": total_pnl,
        "profit_factor": profit_factor,
        "max_win_streak": max_win_streak,
        "max_loss_streak": max_loss_streak,
        "avg_duration": avg_duration,
    }


# =====================================================
# MAIN
# =====================================================

def main():
    parser = argparse.ArgumentParser(description="MEHDI GOLD AI PRO Backtest")
    parser.add_argument("--days", type=int, default=30, help="Days to backtest")
    parser.add_argument("--send", action="store_true", help="Send to Telegram")
    parser.add_argument("--confidence", type=int, default=None, help="Override MIN_CONFIDENCE")
    args = parser.parse_args()

    symbol = SYMBOLS[0]

    print(f"""
    =============================================
      MEHDI GOLD AI PRO - BACKTEST
      Symbol: {symbol}
      Days: {args.days}
      SL: {SL_POINTS}pts | TP: {TP1_POINTS}/{TP2_POINTS}/{TP3_POINTS}pts
    =============================================
    """)

    if args.confidence:
        import config
        config.MIN_CONFIDENCE = args.confidence

    df5 = fetch_history(symbol, TIMEFRAME, args.days)
    df15 = fetch_history(symbol, CONFIRM_TIMEFRAME, args.days)

    if df5 is None or df15 is None:
        print("ERROR: Could not fetch data")
        return

    trades = run_backtest(df5, df15, args.days)

    if not trades:
        print("No trades. Try lower confidence: --confidence 70")
        return

    report, stats = generate_report(trades, args.days)

    print("\n" + "=" * 60)
    print(report)
    print("=" * 60)

    if args.send:
        from telegram_bot import send_signal
        send_signal(report)
        print("\nReport sent to Telegram!")

    import json
    results_file = f"backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(results_file, "w") as f:
        json.dump({
            "date": datetime.now().isoformat(),
            "days": args.days,
            "stats": stats,
            "trades": [
                {
                    "direction": t["direction"],
                    "entry": t["entry_price"],
                    "exit": t["current_price"],
                    "pnl": t["pnl_points"],
                    "result": t["result"],
                    "exit_type": t["exit_type"],
                    "duration": t.get("elapsed_minutes", 0),
                }
                for t in trades
            ]
        }, f, indent=2)

    print(f"\nResults saved to {results_file}")


if __name__ == "__main__":
    main()
