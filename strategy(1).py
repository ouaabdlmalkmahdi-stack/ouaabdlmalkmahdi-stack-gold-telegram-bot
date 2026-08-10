# -*- coding: utf-8 -*-
import pandas as pd
from datetime import datetime

from indicators import ema, rsi, macd, atr, adx
from config import (
    EMA_FAST, EMA_MEDIUM, EMA_SLOW, RSI_PERIOD, ATR_PERIOD,
    ADX_MIN, BUY_RSI_MIN, BUY_RSI_MAX, SELL_RSI_MIN, SELL_RSI_MAX,
    SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS, SYMBOL_CONFIG,
    MIN_CONFIDENCE, MAX_TRADE_MINUTES,
    CLOSE_ON_TREND_REVERSAL,
)

# XAU/USD ONLY — M5 entry, M15 confirmation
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
    df = df.copy()
    df["EMA20"] = ema(df["close"], EMA_FAST)
    df["EMA50"] = ema(df["close"], EMA_MEDIUM)
    df["EMA200"] = ema(df["close"], EMA_SLOW)
    df["RSI"] = rsi(df["close"], RSI_PERIOD)
    df["MACD"], df["MACD_SIGNAL"], df["MACD_HIST"] = macd(df["close"])
    df["ATR"] = atr(df, ATR_PERIOD)
    df["ADX"] = adx(df)
    return df


def trend_filter(df5, df15):
    c5, c15 = df5.iloc[-1], df15.iloc[-1]

    # M5 = primary direction
    buy5 = c5["EMA20"] > c5["EMA50"] > c5["EMA200"]
    sell5 = c5["EMA20"] < c5["EMA50"] < c5["EMA200"]

    # M15 = confirmation; reject only clear opposition
    buy15 = c15["EMA20"] > c15["EMA50"]
    sell15 = c15["EMA20"] < c15["EMA50"]

    return buy5 and not sell15, sell5 and not buy15


def market_ok(atr_value, adx_value):
    return (
        pd.notna(atr_value)
        and pd.notna(adx_value)
        and atr_value > 0
        and adx_value >= ADX_MIN
    )


def analyze(df5, df15, symbol="XAU/USD"):
    # This strategy intentionally generates signals for gold only.
    if symbol != SYMBOL or df5 is None or df15 is None:
        return None

    if len(df5) < 220 or len(df15) < 220:
        return None

    df5 = calculate_indicators(df5)
    df15 = calculate_indicators(df15)

    c = df5.iloc[-1]
    price = float(c["close"])
    rsi_v = float(c["RSI"])
    macd_v = float(c["MACD"])
    macd_s = float(c["MACD_SIGNAL"])
    atr_v = float(c["ATR"])
    adx_v = float(c["ADX"])

    if not market_ok(atr_v, adx_v):
        return None

    buy, sell = trend_filter(df5, df15)
    if not (buy or sell):
        return None

    # Fast M5 momentum confirmation.
    buy_momentum = macd_v > macd_s and BUY_RSI_MIN <= rsi_v <= BUY_RSI_MAX
    sell_momentum = macd_v < macd_s and SELL_RSI_MIN <= rsi_v <= SELL_RSI_MAX

    # If RSI configuration is broad, MACD remains mandatory.
    if buy and not buy_momentum:
        return None
    if sell and not sell_momentum:
        return None

    confidence = 60
    if adx_v >= 35:
        confidence += 10
    if buy and macd_v > macd_s:
        confidence += 10
    if sell and macd_v < macd_s:
        confidence += 10

    # Small structural confirmation from the latest closed candles.
    if buy and df5["high"].iloc[-1] > df5["high"].iloc[-2]:
        confidence += 10
    if sell and df5["low"].iloc[-1] < df5["low"].iloc[-2]:
        confidence += 10

    confidence = min(confidence, 100)
    if confidence < MIN_CONFIDENCE:
        return None

    sl, tp1, tp2, tp3 = get_symbol_config(symbol)
    decimals = 2 if price > 100 else 5

    if buy:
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

    if sell:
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

    return None


def check_exit(df5, df15, trade):
    """Compatible with main.py: check_exit(df5, df15, active_trade)."""
    if trade is None or df5 is None:
        return None

    price = float(df5["close"].iloc[-1])
    high = float(df5["high"].iloc[-1])
    low = float(df5["low"].iloc[-1])

    try:
        entry_time = trade.get("entry_time")
        if isinstance(entry_time, str):
            entry_time = datetime.fromisoformat(entry_time.replace("Z", "+00:00"))
        now = datetime.now(entry_time.tzinfo) if getattr(entry_time, "tzinfo", None) else datetime.now()
        elapsed = (now - entry_time).total_seconds() / 60
    except Exception:
        elapsed = 0

    direction = trade["signal"]
    entry = float(trade["entry_price"])

    if direction == "BUY" and low <= trade["sl"]:
        return _close(trade, price, "SL_HIT", "وقف الخسارة", elapsed, "LOSS")
    if direction == "SELL" and high >= trade["sl"]:
        return _close(trade, price, "SL_HIT", "وقف الخسارة", elapsed, "LOSS")

    if not trade.get("tp3_hit"):
        if direction == "BUY" and high >= trade["tp3"]:
            return _close(trade, price, "TP3_HIT", "TP3 تحقق", elapsed, "WIN", "TP3")
        if direction == "SELL" and low <= trade["tp3"]:
            return _close(trade, price, "TP3_HIT", "TP3 تحقق", elapsed, "WIN", "TP3")

    if not trade.get("tp2_hit"):
        if direction == "BUY" and high >= trade["tp2"]:
            return _close(trade, price, "TP2_HIT", "TP2 تحقق", elapsed, "PARTIAL_WIN", "TP2")
        if direction == "SELL" and low <= trade["tp2"]:
            return _close(trade, price, "TP2_HIT", "TP2 تحقق", elapsed, "PARTIAL_WIN", "TP2")

    if not trade.get("tp1_hit"):
        if direction == "BUY" and high >= trade["tp1"]:
            return _close(trade, price, "TP1_HIT", "TP1 تحقق", elapsed, "BREAK_EVEN", "TP1")
        if direction == "SELL" and low <= trade["tp1"]:
            return _close(trade, price, "TP1_HIT", "TP1 تحقق", elapsed, "BREAK_EVEN", "TP1")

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
