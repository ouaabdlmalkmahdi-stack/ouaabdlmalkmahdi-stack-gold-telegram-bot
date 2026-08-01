import pandas as pd
from datetime import datetime

from indicators import (
    ema,
    rsi,
    macd,
    atr,
    adx
)

from config import (
    EMA_FAST, EMA_MEDIUM, EMA_SLOW,
    RSI_PERIOD,
    ATR_PERIOD,
    ADX_PERIOD, ADX_MIN,
    BUY_RSI_MIN, BUY_RSI_MAX,
    SELL_RSI_MIN, SELL_RSI_MAX,
    SL_MULTIPLIER, TP1_MULTIPLIER, TP2_MULTIPLIER, TP3_MULTIPLIER,
    MIN_CONFIDENCE,
    MAX_TRADE_MINUTES, MIN_TRADE_MINUTES,
    CLOSE_ON_TREND_REVERSAL,
    CLOSE_ON_MACD_REVERSAL,
    CLOSE_ON_OPPOSITE_SIGNAL
)


# ==========================================
# CALCULATE INDICATORS
# ==========================================

def calculate_indicators(df):

    df = df.copy()

    df["EMA20"] = ema(df["close"], EMA_FAST)
    df["EMA50"] = ema(df["close"], EMA_MEDIUM)
    df["EMA200"] = ema(df["close"], EMA_SLOW)

    df["RSI"] = rsi(df["close"], RSI_PERIOD)

    (
        df["MACD"],
        df["MACD_SIGNAL"],
        df["MACD_HIST"]
    ) = macd(df["close"])

    df["ATR"] = atr(df, ATR_PERIOD)

    df["ADX"] = adx(df)

    return df


# ==========================================
# TREND FILTER
# ==========================================

def trend_filter(df5, df15):

    c5 = df5.iloc[-1]
    c15 = df15.iloc[-1]

    buy = (
        c5["EMA20"] > c5["EMA50"] > c5["EMA200"]
        and
        c15["EMA20"] > c15["EMA50"] > c15["EMA200"]
    )

    sell = (
        c5["EMA20"] < c5["EMA50"] < c5["EMA200"]
        and
        c15["EMA20"] < c15["EMA50"] < c15["EMA200"]
    )

    return buy, sell


# ==========================================
# BOS
# ==========================================

def detect_bos(df):

    last_high = df["high"].iloc[-1]
    prev_high = df["high"].iloc[-2]

    last_low = df["low"].iloc[-1]
    prev_low = df["low"].iloc[-2]

    bos_buy = last_high > prev_high
    bos_sell = last_low < prev_low

    return bos_buy, bos_sell


# ==========================================
# CHOCH
# ==========================================

def detect_choch(df):

    last = df.iloc[-1]

    choch_buy = (
        last["close"] > last["EMA50"]
        and last["EMA20"] > last["EMA50"]
    )

    choch_sell = (
        last["close"] < last["EMA50"]
        and last["EMA20"] < last["EMA50"]
    )

    return choch_buy, choch_sell


# ==========================================
# FAIR VALUE GAP
# ==========================================

def detect_fvg(df):

    buy = (
        df["low"].iloc[-1] > df["high"].iloc[-3]
    )

    sell = (
        df["high"].iloc[-1] < df["low"].iloc[-3]
    )

    return buy, sell


# ==========================================
# ORDER BLOCK
# ==========================================

def detect_order_block(df):

    candle = df.iloc[-2]

    ob_buy = candle["close"] < candle["open"]
    ob_sell = candle["close"] > candle["open"]

    return ob_buy, ob_sell


# ==========================================
# LIQUIDITY SWEEP
# ==========================================

def detect_liquidity(df):

    low20 = df["low"].rolling(20).min().iloc[-3]
    high20 = df["high"].rolling(20).max().iloc[-3]

    liq_buy = df["low"].iloc[-2] < low20
    liq_sell = df["high"].iloc[-2] > high20

    return liq_buy, liq_sell


# ==========================================
# CONFIDENCE SCORE
# ==========================================

def calculate_confidence(
    buy_trend, sell_trend,
    bos_buy, bos_sell,
    choch_buy, choch_sell,
    fvg_buy, fvg_sell,
    ob_buy, ob_sell,
    liq_buy, liq_sell,
    rsi_value, macd_value, macd_signal, adx_value
):

    conf = 0

    if buy_trend or sell_trend:
        conf += 20

    if adx_value >= ADX_MIN:
        conf += 20

    if buy_trend and macd_value > macd_signal:
        conf += 10

    if sell_trend and macd_value < macd_signal:
        conf += 10

    if BUY_RSI_MIN <= rsi_value <= BUY_RSI_MAX:
        conf += 10

    if SELL_RSI_MIN <= rsi_value <= SELL_RSI_MAX:
        conf += 10

    if bos_buy or bos_sell:
        conf += 5

    if choch_buy or choch_sell:
        conf += 5

    if fvg_buy or fvg_sell:
        conf += 5

    if ob_buy or ob_sell:
        conf += 5

    if liq_buy or liq_sell:
        conf += 5

    if adx_value >= 35:
        conf += 5

    return min(conf, 100)


# ==========================================
# SESSION FILTER
# ==========================================

def session_filter():

    hour = datetime.utcnow().hour

    # London + New York
    if 7 <= hour <= 20:
        return True

    return False


# ==========================================
# MARKET FILTER
# ==========================================

def market_filter(atr_value, adx_value):

    if atr_value <= 0:
        return False

    if adx_value < ADX_MIN:
        return False

    return True


# ==========================================
# MAIN ANALYZE (ENTRY SIGNAL)
# ==========================================

def analyze(df5, df15):

    if df5 is None or df15 is None:
        return None

    if len(df5) < 220 or len(df15) < 220:
        return None

    df5 = calculate_indicators(df5)
    df15 = calculate_indicators(df15)

    c5 = df5.iloc[-1]

    price = float(c5["close"])

    r = float(c5["RSI"])
    m = float(c5["MACD"])
    ms = float(c5["MACD_SIGNAL"])

    a = float(c5["ATR"])
    d = float(c5["ADX"])

    if pd.isna(a) or pd.isna(d):
        return None

    buy_trend, sell_trend = trend_filter(df5, df15)

    bos_buy, bos_sell = detect_bos(df5)
    choch_buy, choch_sell = detect_choch(df5)
    fvg_buy, fvg_sell = detect_fvg(df5)
    ob_buy, ob_sell = detect_order_block(df5)
    liq_buy, liq_sell = detect_liquidity(df5)

    if not session_filter():
        return None

    if not market_filter(a, d):
        return None

    confidence = calculate_confidence(
        buy_trend, sell_trend,
        bos_buy, bos_sell,
        choch_buy, choch_sell,
        fvg_buy, fvg_sell,
        ob_buy, ob_sell,
        liq_buy, liq_sell,
        r, m, ms, d
    )

    if confidence < MIN_CONFIDENCE:
        return None

    # ==========================
    # BUY
    # ==========================

    if buy_trend and m > ms:

        sl = price - (a * SL_MULTIPLIER)
        tp1 = price + (a * TP1_MULTIPLIER)
        tp2 = price + (a * TP2_MULTIPLIER)
        tp3 = price + (a * TP3_MULTIPLIER)

        return {
            "signal": "BUY",
            "price": round(price, 2),
            "sl": round(sl, 2),
            "tp1": round(tp1, 2),
            "tp2": round(tp2, 2),
            "tp3": round(tp3, 2),
            "confidence": f"{confidence}%",
            "duration": "15-45 Minutes",
            "exit_plan": {
                "tp1": "BreakEven",
                "tp2": "Close70",
                "tp3": "Close100"
            }
        }

    # ==========================
    # SELL
    # ==========================

    if sell_trend and m < ms:

        sl = price + (a * SL_MULTIPLIER)
        tp1 = price - (a * TP1_MULTIPLIER)
        tp2 = price - (a * TP2_MULTIPLIER)
        tp3 = price - (a * TP3_MULTIPLIER)

        return {
            "signal": "SELL",
            "price": round(price, 2),
            "sl": round(sl, 2),
            "tp1": round(tp1, 2),
            "tp2": round(tp2, 2),
            "tp3": round(tp3, 2),
            "confidence": f"{confidence}%",
            "duration": "15-45 Minutes",
            "exit_plan": {
                "tp1": "BreakEven",
                "tp2": "Close70",
                "tp3": "Close100"
            }
        }

    return None


# =====================================================
# TRADE CLOSE / EXIT SYSTEM  (NEW)
# =====================================================

def check_exit(trade, df5, df15):
    """
    كيفحص إذا الصفقة النشيطة خاصها تتسد

    trade = {
        "signal": "BUY" / "SELL",
        "entry_price": float,
        "sl": float,
        "tp1": float,
        "tp2": float,
        "tp3": float,
        "entry_time": datetime ISO string,
        "tp1_hit": bool,
        "tp2_hit": bool,
        "tp3_hit": bool,
    }

    returns: None (مبقا) أو dict (سد الصفقة)
    """

    if trade is None or df5 is None:
        return None

    current_price = float(df5["close"].iloc[-1])
    current_high = float(df5["high"].iloc[-1])
    current_low = float(df5["low"].iloc[-1])

    now = datetime.now()
    entry_time_str = trade["entry_time"]
    if isinstance(entry_time_str, str):
        entry_time = datetime.fromisoformat(entry_time_str)
    else:
        entry_time = entry_time_str
    elapsed_minutes = (now - entry_time).total_seconds() / 60

    direction = trade["signal"]
    entry = trade["entry_price"]

    # ==============================
    # 1. SL HIT
    # ==============================
    if direction == "BUY":
        if current_low <= trade["sl"]:
            return _build_close(
                trade, current_price, "SL_HIT",
                "Stop Loss hit - Close trade at LOSS",
                elapsed_minutes, result="LOSS"
            )
    else:
        if current_high >= trade["sl"]:
            return _build_close(
                trade, current_price, "SL_HIT",
                "Stop Loss hit - Close trade at LOSS",
                elapsed_minutes, result="LOSS"
            )

    # ==============================
    # 2. TP3 HIT - Close 100%
    # ==============================
    if not trade.get("tp3_hit"):
        if direction == "BUY" and current_high >= trade["tp3"]:
            return _build_close(
                trade, current_price, "TP3_HIT",
                "TP3 reached - Close trade 100% WIN",
                elapsed_minutes, result="WIN", tp_level="TP3"
            )
        elif direction == "SELL" and current_low <= trade["tp3"]:
            return _build_close(
                trade, current_price, "TP3_HIT",
                "TP3 reached - Close trade 100% WIN",
                elapsed_minutes, result="WIN", tp_level="TP3"
            )

    # ==============================
    # 3. TP2 HIT - Close 70%
    # ==============================
    if not trade.get("tp2_hit"):
        if direction == "BUY" and current_high >= trade["tp2"]:
            trade["tp2_hit"] = True
            return _build_close(
                trade, current_price, "TP2_HIT",
                "TP2 reached - Close 70% and move SL to BreakEven",
                elapsed_minutes, result="PARTIAL_WIN", tp_level="TP2"
            )
        elif direction == "SELL" and current_low <= trade["tp2"]:
            trade["tp2_hit"] = True
            return _build_close(
                trade, current_price, "TP2_HIT",
                "TP2 reached - Close 70% and move SL to BreakEven",
                elapsed_minutes, result="PARTIAL_WIN", tp_level="TP2"
            )

    # ==============================
    # 4. TP1 HIT - BreakEven
    # ==============================
    if not trade.get("tp1_hit"):
        if direction == "BUY" and current_high >= trade["tp1"]:
            trade["tp1_hit"] = True
            return _build_close(
                trade, current_price, "TP1_HIT",
                "TP1 reached - Move SL to BreakEven",
                elapsed_minutes, result="BREAK_EVEN", tp_level="TP1"
            )
        elif direction == "SELL" and current_low <= trade["tp1"]:
            trade["tp1_hit"] = True
            return _build_close(
                trade, current_price, "TP1_HIT",
                "TP1 reached - Move SL to BreakEven",
                elapsed_minutes, result="BREAK_EVEN", tp_level="TP1"
            )

    # ==============================
    # 5. TIME LIMIT
    # ==============================
    if elapsed_minutes >= MAX_TRADE_MINUTES and elapsed_minutes >= MIN_TRADE_MINUTES:
        return _build_close(
            trade, current_price, "TIME_LIMIT",
            f"Time limit reached ({MAX_TRADE_MINUTES} min) - Close at market price",
            elapsed_minutes, result="TIME_EXIT"
        )

    # ==============================
    # 6. TREND REVERSAL
    # ==============================
    if CLOSE_ON_TREND_REVERSAL and df15 is not None:
        try:
            df15_calc = calculate_indicators(df15)
            c15 = df15_calc.iloc[-1]
            if direction == "BUY":
                if c15["EMA20"] < c15["EMA50"]:
                    return _build_close(
                        trade, current_price, "TREND_REVERSAL",
                        "Trend reversed on 15min - Close trade",
                        elapsed_minutes, result="REVERSAL"
                    )
            else:
                if c15["EMA20"] > c15["EMA50"]:
                    return _build_close(
                        trade, current_price, "TREND_REVERSAL",
                        "Trend reversed on 15min - Close trade",
                        elapsed_minutes, result="REVERSAL"
                    )
        except:
            pass

    # ==============================
    # 7. MACD REVERSAL
    # ==============================
    if CLOSE_ON_MACD_REVERSAL:
        try:
            df5_calc = calculate_indicators(df5)
            c5 = df5_calc.iloc[-1]
            macd_now = float(c5["MACD"])
            signal_now = float(c5["MACD_SIGNAL"])

            if direction == "BUY" and macd_now < signal_now:
                return _build_close(
                    trade, current_price, "MACD_REVERSAL",
                    "MACD crossed below Signal - Momentum lost - Close trade",
                    elapsed_minutes, result="REVERSAL"
                )
            elif direction == "SELL" and macd_now > signal_now:
                return _build_close(
                    trade, current_price, "MACD_REVERSAL",
                    "MACD crossed above Signal - Momentum lost - Close trade",
                    elapsed_minutes, result="REVERSAL"
                )
        except:
            pass

    # ==============================
    # 8. OPPOSITE SIGNAL
    # ==============================
    if CLOSE_ON_OPPOSITE_SIGNAL and df15 is not None:
        try:
            opposite = analyze(df5, df15)
            if opposite and opposite["signal"] != direction:
                return _build_close(
                    trade, current_price, "OPPOSITE_SIGNAL",
                    f"Opposite {opposite['signal']} signal appeared - Close current trade",
                    elapsed_minutes, result="REVERSAL"
                )
        except:
            pass

    return None


# =====================================================
# BUILD CLOSE DATA
# =====================================================

def _build_close(trade, current_price, exit_type, reason, elapsed_minutes, result="CLOSE", tp_level=None):
    """بناء بيانات الإغلاق"""

    direction = trade["signal"]
    entry = trade["entry_price"]

    if direction == "BUY":
        pnl_points = current_price - entry
    else:
        pnl_points = entry - current_price

    pnl_percent = (pnl_points / entry) * 100 if entry != 0 else 0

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
        "pnl_points": round(pnl_points, 2),
        "pnl_percent": round(pnl_percent, 2),
        "timestamp": datetime.now().isoformat(),
    }


# =====================================================
# FORMAT CLOSE SIGNAL FOR TELEGRAM
# =====================================================

def format_close_signal(close_data):
    """تنسيق رسالة إغلاق الصفقة"""

    if close_data is None:
        return None

    direction = close_data["direction"]
    result = close_data["result"]
    exit_type = close_data["exit_type"]

    if result in ("WIN", "PARTIAL_WIN"):
        icon = "✅"
        result_text = "WIN"
    elif result == "LOSS":
        icon = "❌"
        result_text = "LOSS"
    elif result == "BREAK_EVEN":
        icon = "⚠️"
        result_text = "BREAK EVEN"
    else:
        icon = "⏱️"
        result_text = "TIME EXIT"

    pnl = close_data["pnl_points"]
    pnl_sign = "+" if pnl >= 0 else ""
    pnl_str = f"{pnl_sign}{pnl:.2f}"

    pnl_pct = close_data["pnl_percent"]
    pnl_pct_sign = "+" if pnl_pct >= 0 else ""
    pnl_pct_str = f"{pnl_pct_sign}{pnl_pct:.2f}%"

    tp_info = ""
    if close_data.get("tp_level"):
        tp_info = f"\n🎯 <b>TP Level</b> : {close_data['tp_level']}"

    message = f"""
{icon} <b>CLOSE SIGNAL - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

📈 <b>Direction</b> : {direction}

💵 <b>Entry Price</b> : {close_data['entry_price']}

💵 <b>Close Price</b> : {close_data['current_price']}

━━━━━━━━━━━━━━━━━━━━

📌 <b>Close Reason</b> :
{close_data['reason']}

📊 <b>Result</b> : {result_text}

💰 <b>P&L</b> : {pnl_str} points ({pnl_pct_str})

⏱️ <b>Duration</b> : {close_data['elapsed_minutes']:.0f} minutes{tp_info}

━━━━━━━━━━━━━━━━━━━━

🛑 <b>SL</b> : {close_data['sl']}

🎯 <b>TP1</b> : {close_data['tp1']}

🎯 <b>TP2</b> : {close_data['tp2']}

🎯 <b>TP3</b> : {close_data['tp3']}

━━━━━━━━━━━━━━━━━━━━

{icon} <b>{result_text}</b> | {exit_type}

🤖 Bot will look for new signals

━━━━━━━━━━━━━━━━━━━━

⚠️ <i>Not financial advice - Always use SL</i>

🤖 <b>Powered By MEHDI GOLD AI PRO</b>
"""

    return message
