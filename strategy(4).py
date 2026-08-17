# -*- coding: utf-8 -*-
"""
MEHDI GOLD AI PRO V6 - QUALITY GOLD ENGINE
XAU/USD only | M5 entry | M15 confirmation

Entry model:
- 06:00-20:00 Africa/Casablanca: score >= 80
- 20:00-06:00: exceptional setups only, score >= 90
- M5/M15 trend alignment
- Liquidity sweep + displacement
- VWAP
- MACD + RSI momentum
- ADX + ATR volatility filter

The existing Telegram/main.py interface is intentionally preserved.
"""

import pandas as pd
from datetime import datetime, timezone

from indicators import ema, rsi, macd, atr, adx
from config import (
    EMA_FAST, EMA_MEDIUM, EMA_SLOW, RSI_PERIOD, ATR_PERIOD,
    ADX_MIN, SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS,
    SYMBOL_CONFIG, MAX_TRADE_MINUTES, CLOSE_ON_TREND_REVERSAL,
)

SYMBOL = "XAU/USD"


def get_symbol_config(symbol):
    cfg = SYMBOL_CONFIG.get(symbol, {})
    return (
        cfg.get("sl_points", SL_POINTS),
        cfg.get("tp1_points", TP1_POINTS),
        cfg.get("tp2_points", TP2_POINTS),
        cfg.get("tp3_points", TP3_POINTS),
    )


def calculate_indicators(df):
    x = df.copy()
    x["EMA20"] = ema(x["close"], EMA_FAST)
    x["EMA50"] = ema(x["close"], EMA_MEDIUM)
    x["EMA200"] = ema(x["close"], EMA_SLOW)
    x["RSI"] = rsi(x["close"], RSI_PERIOD)
    x["MACD"], x["MACD_SIGNAL"], x["MACD_HIST"] = macd(x["close"])
    x["ATR"] = atr(x, ATR_PERIOD)
    x["ADX"] = adx(x)

    # VWAP. If volume is unavailable, use equal weights.
    if "volume" not in x.columns:
        vol = pd.Series(1.0, index=x.index)
    else:
        vol = pd.to_numeric(x["volume"], errors="coerce").fillna(0.0)
        if float(vol.sum()) == 0:
            vol = pd.Series(1.0, index=x.index)

    typical = (x["high"] + x["low"] + x["close"]) / 3.0
    idx = pd.to_datetime(x.index, errors="coerce")
    if isinstance(idx, pd.DatetimeIndex) and idx.tz is not None:
        day = idx.tz_convert("Africa/Casablanca").normalize()
    else:
        day = idx.normalize()

    pv = typical * vol
    x["VWAP"] = pv.groupby(day).cumsum() / vol.groupby(day).cumsum()

    # Liquidity levels from the preceding 10 closed candles.
    x["swing_high"] = x["high"].shift(1).rolling(10).max()
    x["swing_low"] = x["low"].shift(1).rolling(10).min()
    return x


def _casablanca_hour():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(timezone.utc).astimezone(
            ZoneInfo("Africa/Casablanca")
        ).hour + datetime.now(timezone.utc).astimezone(
            ZoneInfo("Africa/Casablanca")
        ).minute / 60.0
    except Exception:
        return datetime.now().hour + datetime.now().minute / 60.0


def session_threshold():
    """Return the entry threshold for the active Casablanca session.

    New entries are allowed only from 06:00 through 19:59 Casablanca.
    Outside that window, analyze() returns no entry signal.
    """
    hour = _casablanca_hour()
    if 6.0 <= hour < 20.0:
        return 80
    return None


def trading_session_open():
    """True only when new entries are allowed in Casablanca time."""
    hour = _casablanca_hour()
    return 6.0 <= hour < 20.0


def market_ok(atr_value, adx_value):
    return (
        pd.notna(atr_value)
        and pd.notna(adx_value)
        and float(atr_value) > 0
        and float(adx_value) >= ADX_MIN
    )


def _trend_alignment(df5, df15, direction):
    c5 = df5.iloc[-1]
    c15 = df15.iloc[-1]

    if direction == "BUY":
        return (
            c5["EMA20"] > c5["EMA50"] > c5["EMA200"]
            and c15["EMA20"] > c15["EMA50"]
            and c15["close"] > c15["EMA200"]
        )

    return (
        c5["EMA20"] < c5["EMA50"] < c5["EMA200"]
        and c15["EMA20"] < c15["EMA50"]
        and c15["close"] < c15["EMA200"]
    )


def _structure_setup(df5, direction):
    if len(df5) < 15:
        return False

    c = df5.iloc[-1]
    prev = df5.iloc[-2]
    recent = df5.iloc[-11:-1]

    prior_low = float(recent["low"].min())
    prior_high = float(recent["high"].max())

    if direction == "BUY":
        sweep = float(prev["low"]) < prior_low
        displacement = (
            float(c["close"]) > float(prev["high"])
            and float(c["close"]) > float(c["open"])
        )
        return sweep and displacement

    sweep = float(prev["high"]) > prior_high
    displacement = (
        float(c["close"]) < float(prev["low"])
        and float(c["close"]) < float(c["open"])
    )
    return sweep and displacement


def _score_setup(df5, df15, direction):
    c = df5.iloc[-1]
    score = 0
    reasons = []

    if _trend_alignment(df5, df15, direction):
        score += 25
        reasons.append("HTF")

    if _structure_setup(df5, direction):
        score += 25
        reasons.append("SWEEP")

    vwap = c.get("VWAP")
    if pd.notna(vwap):
        if direction == "BUY" and c["close"] > vwap:
            score += 15
            reasons.append("VWAP")
        elif direction == "SELL" and c["close"] < vwap:
            score += 15
            reasons.append("VWAP")

    if direction == "BUY":
        momentum = c["MACD"] > c["MACD_SIGNAL"] and c["RSI"] >= 50
    else:
        momentum = c["MACD"] < c["MACD_SIGNAL"] and c["RSI"] <= 50
    if momentum:
        score += 15
        reasons.append("MOM")

    if pd.notna(c["ADX"]) and c["ADX"] >= max(ADX_MIN, 25):
        score += 10
        reasons.append("ADX")

    body = abs(float(c["close"]) - float(c["open"]))
    atr_v = float(c["ATR"]) if pd.notna(c["ATR"]) else 0.0
    if atr_v > 0 and body >= 0.30 * atr_v:
        score += 10
        reasons.append("BODY")

    return min(score, 100), reasons


def _diagnostic_line(direction, score, reasons, df5):
    """Compact diagnostic text for the caller/logs."""
    c = df5.iloc[-1]
    tags = ",".join(reasons) if reasons else "NONE"
    if direction == "BUY":
        momentum = c["MACD"] > c["MACD_SIGNAL"] and c["RSI"] >= 50
    else:
        momentum = c["MACD"] < c["MACD_SIGNAL"] and c["RSI"] <= 50

    return (
        f"{direction}={score}/80"
        f" [{tags}]"
        f" MOM={'Y' if momentum else 'N'}"
        f" RSI={float(c['RSI']):.1f}"
        f" ADX={float(c['ADX']):.1f}"
    )


def analyze(df5, df15, symbol="XAU/USD"):
    if symbol != SYMBOL or df5 is None or df15 is None:
        return None

    if len(df5) < 220 or len(df15) < 220:
        return None

    # No new entries outside the requested Casablanca trading window.
    # Existing positions are handled by check_exit(), not analyze().
    if not trading_session_open():
        return None

    d5 = calculate_indicators(df5)
    d15 = calculate_indicators(df15)
    c = d5.iloc[-1]

    if not market_ok(c["ATR"], c["ADX"]):
        return None

    threshold = session_threshold()
    candidates = []

    diagnostics = []

    for direction in ("BUY", "SELL"):
        score, reasons = _score_setup(d5, d15, direction)

        if direction == "BUY":
            momentum = c["MACD"] > c["MACD_SIGNAL"] and c["RSI"] >= 50
        else:
            momentum = c["MACD"] < c["MACD_SIGNAL"] and c["RSI"] <= 50

        diagnostics.append(
            _diagnostic_line(direction, score, reasons, d5)
        )

        if momentum and score >= threshold:
            candidates.append((score, direction, reasons))

    # Keep the existing return interface unchanged. Diagnostics are emitted
    # through a lightweight print so main.py does not need to be modified.
    if not candidates:
        print(
            "🔎 XAU/USD | No Signal | "
            + " | ".join(diagnostics)
        )
        return None

    confidence, direction, reasons = max(candidates, key=lambda z: z[0])
    price = float(c["close"])
    sl, tp1, tp2, tp3 = get_symbol_config(symbol)
    decimals = 2 if price > 100 else 5

    if direction == "BUY":
        return {
            "signal": "BUY",
            "price": round(price, decimals),
            "sl": round(price - sl, decimals),
            "tp1": round(price + tp1, decimals),
            "tp2": round(price + tp2, decimals),
            "tp3": round(price + tp3, decimals),
            "confidence": f"{confidence}%",
            "duration": "5-30 Minutes",
            "exit_plan": {"tp1": "BreakEven", "tp2": "Close70", "tp3": "Close100"},
        }

    return {
        "signal": "SELL",
        "price": round(price, decimals),
        "sl": round(price + sl, decimals),
        "tp1": round(price - tp1, decimals),
        "tp2": round(price - tp2, decimals),
        "tp3": round(price - tp3, decimals),
        "confidence": f"{confidence}%",
        "duration": "5-30 Minutes",
        "exit_plan": {"tp1": "BreakEven", "tp2": "Close70", "tp3": "Close100"},
    }


def check_exit(df5, df15, trade):
    if trade is None or df5 is None:
        return None

    price = float(df5["close"].iloc[-1])
    high = float(df5["high"].iloc[-1])
    low = float(df5["low"].iloc[-1])

    direction = trade["signal"]
    entry = float(trade["entry_price"])

    try:
        entry_time = trade.get("entry_time")
        if isinstance(entry_time, str):
            entry_time = datetime.fromisoformat(entry_time.replace("Z", "+00:00"))
        now = datetime.now(entry_time.tzinfo) if getattr(entry_time, "tzinfo", None) else datetime.now()
        elapsed = (now - entry_time).total_seconds() / 60
    except Exception:
        elapsed = 0

    # Main.py manages the live TP1/TP2/TP3 partials and break-even.
    if direction == "BUY" and low <= trade["sl"]:
        return _close(trade, price, "SL_HIT", "وقف الخسارة", elapsed, "LOSS")
    if direction == "SELL" and high >= trade["sl"]:
        return _close(trade, price, "SL_HIT", "وقف الخسارة", elapsed, "LOSS")

    if not trade.get("tp3_hit"):
        if direction == "BUY" and high >= trade["tp3"]:
            return _close(trade, price, "TP3_HIT", "TP3 تحقق", elapsed, "WIN", "TP3")
        if direction == "SELL" and low <= trade["tp3"]:
            return _close(trade, price, "TP3_HIT", "TP3 تحقق", elapsed, "WIN", "TP3")

    if elapsed >= MAX_TRADE_MINUTES:
        return _close(trade, price, "TIME_EXIT", f"الحد الزمني {MAX_TRADE_MINUTES} دقيقة", elapsed, "TIME_EXIT")

    if CLOSE_ON_TREND_REVERSAL and df15 is not None:
        d15 = calculate_indicators(df15)
        c15 = d15.iloc[-1]
        if direction == "BUY" and c15["EMA20"] < c15["EMA50"]:
            return _close(trade, price, "REVERSAL", "انعكاس M15", elapsed, "REVERSAL")
        if direction == "SELL" and c15["EMA20"] > c15["EMA50"]:
            return _close(trade, price, "REVERSAL", "انعكاس M15", elapsed, "REVERSAL")

    return None


def _close(trade, price, exit_type, reason, elapsed, result, tp_level=None):
    entry = float(trade["entry_price"])
    direction = trade["signal"]
    pnl = price - entry if direction == "BUY" else entry - price
    return {
        "exit_type": exit_type,
        "exit_price": round(price, 5),
        "entry_price": entry,
        "signal": direction,
        "pnl_points": round(pnl, 5),
        "reason": reason,
        "elapsed_minutes": round(elapsed, 1),
        "result": result,
        "tp_level": tp_level,
    }


def format_close_signal(data, *args, **kwargs):
    if not data:
        return None
    pnl = float(data["pnl_points"])
    usd = pnl * 0.01 * 100
    mad = usd * 10
    emoji = "✅" if pnl >= 0 else "❌"
    level = f"\n🎯 <b>{data['tp_level']}</b>" if data.get("tp_level") else ""
    return (
        f"{emoji} <b>XAU/USD | إغلاق الصفقة</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"📊 {data['signal']}\n"
        f"💵 الدخول: {data['entry_price']}\n"
        f"💸 الإغلاق: {data['exit_price']}\n"
        f"📝 {data['reason']}\n"
        f"⏱ {data['elapsed_minutes']:.0f} دقيقة{level}\n"
        f"━━━━━━━━━━━━━━\n"
        f"💰 {usd:+.2f}$ | 🇲🇦 {mad:+.0f} DH"
    )
