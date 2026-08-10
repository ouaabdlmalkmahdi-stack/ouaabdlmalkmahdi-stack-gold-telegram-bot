# -*- coding: utf-8 -*-
"""
MEHDI GOLD AI PRO V5 - STANDALONE BACKTEST
------------------------------------------
- XAU/USD only
- M5 entry + latest CLOSED M15 confirmation
- Score-based strategy (less rigid than V4)
- No look-ahead: M15 is aligned by timestamp
- TP1/TP2/TP3 are PARTIAL exits of one position
- Default: 30 days, up to 5000 candles
- Uses API_KEY from environment/config.py
"""

import argparse
import json
import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests


SYMBOL = "XAU/USD"
M5 = "5min"
M15 = "15min"

EMA_FAST = 20
EMA_MEDIUM = 50
EMA_SLOW = 200
RSI_PERIOD = 14
ATR_PERIOD = 14
ADX_PERIOD = 14

# Reasonable, not overly strict
MIN_SCORE = 70
ADX_MIN = 18
BUY_RSI_MIN, BUY_RSI_MAX = 40, 68
SELL_RSI_MIN, SELL_RSI_MAX = 32, 60

SL = 20.0
TP1 = 6.0
TP2 = 12.0
TP3 = 20.0

# Position portions closed at TP1/2/3
TP1_SIZE = 0.25
TP2_SIZE = 0.35
TP3_SIZE = 0.40

MAX_TRADE_MINUTES = 45
MAX_TRADES_PER_DAY = 6
COOLDOWN_MINUTES = 10


def get_api_key():
    key = os.getenv("API_KEY", "").strip()
    if key:
        return key
    try:
        from config import API_KEY
        return (API_KEY or "").strip()
    except Exception:
        return ""


def fetch_history(interval, days):
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("API_KEY is missing. Set it as an environment variable.")

    # M5: 288 bars/day. M15: 96 bars/day.
    bars_per_day = 288 if interval == M5 else 96
    outputsize = min(days * bars_per_day + 250, 5000)

    params = {
        "symbol": SYMBOL,
        "interval": interval,
        "outputsize": outputsize,
        "apikey": api_key,
        "format": "JSON",
    }

    url = "https://api.twelvedata.com/time_series"
    r = requests.get(url, params=params, timeout=30)

    try:
        data = r.json()
    except Exception:
        raise RuntimeError(f"Twelve Data returned invalid JSON: HTTP {r.status_code}")

    if r.status_code != 200 or "values" not in data:
        raise RuntimeError(
            f"Twelve Data error {r.status_code}: "
            f"{data.get('message', data)}"
        )

    df = pd.DataFrame(data["values"]).rename(columns={"datetime": "time"})
    for c in ["open", "high", "low", "close", "volume"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    df = df.dropna(subset=["time", "open", "high", "low", "close"])
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)

    # Drop the currently forming candle if it is present.
    now = pd.Timestamp.now(tz="UTC")
    if interval == M5:
        cutoff = now.floor("5min")
    else:
        cutoff = now.floor("15min")
    df = df[df["time"] < cutoff].reset_index(drop=True)

    print(
        f"Fetched {interval}: {len(df)} closed candles | "
        f"{df['time'].iloc[0]} -> {df['time'].iloc[-1]}"
    )
    return df


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(s, n=14):
    d = s.diff()
    gain = d.clip(lower=0)
    loss = -d.clip(upper=0)
    ag = gain.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    al = loss.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    rs = ag / al.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    return out.fillna(50)


def atr(df, n=14):
    prev = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev).abs(),
            (df["low"] - prev).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False, min_periods=n).mean()


def adx(df, n=14):
    up = df["high"].diff()
    down = -df["low"].diff()

    plus_dm = pd.Series(
        np.where((up > down) & (up > 0), up, 0.0), index=df.index
    )
    minus_dm = pd.Series(
        np.where((down > up) & (down > 0), down, 0.0), index=df.index
    )

    prev = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev).abs(),
            (df["low"] - prev).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr_v = tr.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    pdi = 100 * plus_dm.ewm(alpha=1/n, adjust=False, min_periods=n).mean() / atr_v
    mdi = 100 * minus_dm.ewm(alpha=1/n, adjust=False, min_periods=n).mean() / atr_v
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1/n, adjust=False, min_periods=n).mean()


def indicators(df):
    x = df.copy()
    x["EMA20"] = ema(x["close"], EMA_FAST)
    x["EMA50"] = ema(x["close"], EMA_MEDIUM)
    x["EMA200"] = ema(x["close"], EMA_SLOW)
    x["RSI"] = rsi(x["close"], RSI_PERIOD)

    fast = ema(x["close"], 12)
    slow = ema(x["close"], 26)
    x["MACD"] = fast - slow
    x["MACD_SIGNAL"] = ema(x["MACD"], 9)
    x["ATR"] = atr(x, ATR_PERIOD)
    x["ADX"] = adx(x, ADX_PERIOD)
    return x


def signal_score(df5, df15):
    if len(df5) < 220 or len(df15) < 220:
        return None

    a = indicators(df5)
    b = indicators(df15)
    c5 = a.iloc[-1]
    p5 = a.iloc[-2]
    c15 = b.iloc[-1]

    if not np.isfinite(c5[["EMA20", "EMA50", "EMA200", "RSI", "MACD",
                           "MACD_SIGNAL", "ATR", "ADX"]]).all():
        return None

    # Directional scoring. M15 trend is mandatory, but EMA200 is not.
    buy = sell = 0

    if c15["EMA20"] > c15["EMA50"]:
        buy += 25
    elif c15["EMA20"] < c15["EMA50"]:
        sell += 25

    if c5["EMA20"] > c5["EMA50"]:
        buy += 20
    elif c5["EMA20"] < c5["EMA50"]:
        sell += 20

    if c5["close"] > c5["EMA200"]:
        buy += 10
    elif c5["close"] < c5["EMA200"]:
        sell += 10

    if c5["MACD"] > c5["MACD_SIGNAL"]:
        buy += 15
    elif c5["MACD"] < c5["MACD_SIGNAL"]:
        sell += 15

    if BUY_RSI_MIN <= c5["RSI"] <= BUY_RSI_MAX:
        buy += 10
    if SELL_RSI_MIN <= c5["RSI"] <= SELL_RSI_MAX:
        sell += 10

    if c5["ADX"] >= 25:
        if buy > sell:
            buy += 15
        elif sell > buy:
            sell += 15
    elif c5["ADX"] >= ADX_MIN:
        if buy > sell:
            buy += 8
        elif sell > buy:
            sell += 8
    else:
        return None

    if c5["high"] > p5["high"]:
        buy += 5
    if c5["low"] < p5["low"]:
        sell += 5

    if buy >= MIN_SCORE and buy > sell:
        return {"direction": "BUY", "score": min(buy, 100), "price": float(c5["close"])}
    if sell >= MIN_SCORE and sell > buy:
        return {"direction": "SELL", "score": min(sell, 100), "price": float(c5["close"])}
    return None


def align_m15(df15, time5):
    # Only M15 candles that were already closed at the M5 timestamp.
    x = df15[df15["time"] <= time5]
    return x


def simulate(df5, df15):
    trades = []
    active = None
    day_count = {}
    cooldown_until = None

    # Start after enough M5 history. M15 has its own independent history.
    start = 220

    for i in range(start, len(df5)):
        row = df5.iloc[i]
        now = row["time"]
        day = now.date()

        # Manage active trade first.
        if active is not None:
            direction = active["direction"]
            high = float(row["high"])
            low = float(row["low"])
            close = float(row["close"])
            elapsed = (now - active["entry_time"]).total_seconds() / 60

            # Conservative same-candle rule:
            # if SL and TP are both touched, assume SL first.
            if direction == "BUY":
                sl_hit = low <= active["sl"]
                tp3_hit = high >= active["tp3"]
                tp2_hit = high >= active["tp2"]
                tp1_hit = high >= active["tp1"]
            else:
                sl_hit = high >= active["sl"]
                tp3_hit = low <= active["tp3"]
                tp2_hit = low <= active["tp2"]
                tp1_hit = low <= active["tp1"]

            if sl_hit:
                pnl = (active["sl"] - active["entry"]) * active["remaining"] if direction == "BUY" else (active["entry"] - active["sl"]) * active["remaining"]
                trades.append(make_trade(active, now, active["sl"], pnl, "SL_HIT"))
                active = None
                continue

            # Partial TP handling. Each level is counted once.
            if not active["tp1_hit"] and tp1_hit:
                pnl = TP1 * TP1_SIZE
                active["realized"] += pnl
                active["remaining"] -= TP1_SIZE
                active["tp1_hit"] = True
                active["sl"] = active["entry"]

            if not active["tp2_hit"] and tp2_hit and active["remaining"] > 0:
                pnl = TP2 * TP2_SIZE
                active["realized"] += pnl
                active["remaining"] -= TP2_SIZE
                active["tp2_hit"] = True

            if not active["tp3_hit"] and tp3_hit and active["remaining"] > 0:
                pnl = TP3 * active["remaining"]
                active["realized"] += pnl
                active["remaining"] = 0
                active["tp3_hit"] = True
                trades.append(make_trade(active, now, active["tp3"], active["realized"], "TP3_HIT"))
                active = None
                continue

            if elapsed >= MAX_TRADE_MINUTES:
                rem = active["remaining"]
                move = (close - active["entry"]) if direction == "BUY" else (active["entry"] - close)
                pnl = active["realized"] + move * rem
                trades.append(make_trade(active, now, close, pnl, "TIME_EXIT"))
                active = None
                continue

            # Trend reversal uses the latest CLOSED M15 available at this exact time.
            m15 = align_m15(df15, now)
            if len(m15) >= 220:
                d15 = indicators(m15).iloc[-1]
                if direction == "BUY" and d15["EMA20"] < d15["EMA50"]:
                    rem = active["remaining"]
                    move = close - active["entry"]
                    pnl = active["realized"] + move * rem
                    trades.append(make_trade(active, now, close, pnl, "M15_REVERSAL"))
                    active = None
                    continue
                if direction == "SELL" and d15["EMA20"] > d15["EMA50"]:
                    rem = active["remaining"]
                    move = active["entry"] - close
                    pnl = active["realized"] + move * rem
                    trades.append(make_trade(active, now, close, pnl, "M15_REVERSAL"))
                    active = None
                    continue

            continue

        if cooldown_until is not None and now < cooldown_until:
            continue

        if day_count.get(day, 0) >= MAX_TRADES_PER_DAY:
            continue

        m15 = align_m15(df15, now)
        if len(m15) < 220:
            continue

        sig = signal_score(df5.iloc[:i+1], m15)
        if sig is None:
            continue

        entry = sig["price"]
        if sig["direction"] == "BUY":
            sl, tp1, tp2, tp3 = entry - SL, entry + TP1, entry + TP2, entry + TP3
        else:
            sl, tp1, tp2, tp3 = entry + SL, entry - TP1, entry - TP2, entry - TP3

        active = {
            "direction": sig["direction"],
            "entry": entry,
            "entry_time": now,
            "sl": sl,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "tp1_hit": False,
            "tp2_hit": False,
            "tp3_hit": False,
            "remaining": 1.0,
            "realized": 0.0,
            "score": sig["score"],
        }
        day_count[day] = day_count.get(day, 0) + 1
        cooldown_until = now + timedelta(minutes=COOLDOWN_MINUTES)

    return trades


def make_trade(active, exit_time, exit_price, pnl, exit_type):
    return {
        "direction": active["direction"],
        "entry": round(active["entry"], 5),
        "exit": round(float(exit_price), 5),
        "pnl_points": round(float(pnl), 5),
        "score": active["score"],
        "entry_time": str(active["entry_time"]),
        "exit_time": str(exit_time),
        "duration_min": round((exit_time - active["entry_time"]).total_seconds() / 60, 1),
        "exit_type": exit_type,
    }


def report(trades, days):
    if not trades:
        return {"days": days, "trades": 0, "verdict": "NO_TRADES"}

    pnls = np.array([t["pnl_points"] for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]

    equity = np.cumsum(pnls)
    peak = np.maximum.accumulate(np.r_[0.0, equity])
    dd = peak[1:] - equity
    max_dd = float(dd.max()) if len(dd) else 0.0

    gross_profit = float(wins.sum()) if len(wins) else 0.0
    gross_loss = abs(float(losses.sum())) if len(losses) else 0.0
    pf = gross_profit / gross_loss if gross_loss else float("inf")

    win_rate = float((pnls > 0).mean() * 100)
    avg_win = float(wins.mean()) if len(wins) else 0.0
    avg_loss = float(losses.mean()) if len(losses) else 0.0

    streak = best_streak = 0
    for p in pnls:
        if p < 0:
            streak += 1
            best_streak = max(best_streak, streak)
        else:
            streak = 0

    by_dir = {}
    for d in ("BUY", "SELL"):
        x = [t["pnl_points"] for t in trades if t["direction"] == d]
        by_dir[d] = {
            "trades": len(x),
            "win_rate": round(sum(p > 0 for p in x) / len(x) * 100, 1) if x else 0,
            "pnl": round(sum(x), 2),
        }

    # Simple research verdict; not a promise of future profitability.
    if len(trades) < 30:
        verdict = "INSUFFICIENT_SAMPLE"
    elif pf >= 1.30 and win_rate >= 50 and max_dd <= max(40, abs(pnls.sum()) * 0.75):
        verdict = "PROMISING"
    elif pf >= 1.05:
        verdict = "MARGINAL"
    else:
        verdict = "REJECT"

    return {
        "days": days,
        "trades": len(trades),
        "wins": int((pnls > 0).sum()),
        "losses": int((pnls < 0).sum()),
        "win_rate_pct": round(win_rate, 2),
        "net_points": round(float(pnls.sum()), 2),
        "gross_profit_points": round(gross_profit, 2),
        "gross_loss_points": round(gross_loss, 2),
        "profit_factor": round(pf, 3) if np.isfinite(pf) else None,
        "max_drawdown_points": round(max_dd, 2),
        "avg_win_points": round(avg_win, 2),
        "avg_loss_points": round(avg_loss, 2),
        "worst_loss_streak": best_streak,
        "avg_duration_min": round(float(np.mean([t["duration_min"] for t in trades])), 1),
        "by_direction": by_dir,
        "verdict": verdict,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--save", default=None)
    args = ap.parse_args()

    print("=" * 68)
    print("MEHDI GOLD AI PRO V5 - BACKTEST")
    print(f"XAU/USD | M5 entry + closed M15 confirmation | {args.days} days")
    print(f"Score >= {MIN_SCORE} | SL {SL} | TP {TP1}/{TP2}/{TP3}")
    print("=" * 68)

    df5 = fetch_history(M5, args.days)
    df15 = fetch_history(M15, args.days)

    trades = simulate(df5, df15)
    stats = report(trades, args.days)

    print("\nRESULTS")
    print(json.dumps(stats, indent=2, ensure_ascii=False))

    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump({"stats": stats, "trades": trades}, f, indent=2, ensure_ascii=False)
        print(f"\nSaved: {args.save}")


if __name__ == "__main__":
    main()
