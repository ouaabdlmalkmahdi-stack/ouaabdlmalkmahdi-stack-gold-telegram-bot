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
    SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS,
    SYMBOL_CONFIG,
    MIN_CONFIDENCE,
    MAX_TRADE_MINUTES, MIN_TRADE_MINUTES,
    CLOSE_ON_TREND_REVERSAL,
    CLOSE_ON_MACD_REVERSAL,
    CLOSE_ON_OPPOSITE_SIGNAL
)


# ==========================================
# GET SYMBOL SL/TP
# ==========================================

def get_symbol_config(symbol):
    """يرجع SL/TP حسب الزوج"""
    if symbol in SYMBOL_CONFIG:
        cfg = SYMBOL_CONFIG[symbol]
        return cfg["sl_points"], cfg["tp1_points"], cfg["tp2_points"], cfg["tp3_points"]
    # default: XAU/USD values
    return SL_POINTS, TP1_POINTS, TP2_POINTS, TP3_POINTS


# ==========================================
# CALCULATE INDICATORS
# ==========================================

def calculate_indicators(df):
    df = df.copy()
    df["EMA20"] = ema(df["close"], EMA_FAST)
    df["EMA50"] = ema(df["close"], EMA_MEDIUM)
    df["EMA200"] = ema(df["close"], EMA_SLOW)
    df["RSI"] = rsi(df["close"], RSI_PERIOD)
    (df["MACD"], df["MACD_SIGNAL"], df["MACD_HIST"]) = macd(df["close"])
    df["ATR"] = atr(df, ATR_PERIOD)
    df["ADX"] = adx(df)
    return df


# ==========================================
# TREND FILTER
# ==========================================

def trend_filter(df5, df15):
    """
    XAU/USD M5 = timeframe principal.
    M15 = confirmation seulement, pas la source principale du signal.
    """
    c5 = df5.iloc[-1]
    c15 = df15.iloc[-1]

    # Direction principale: M5
    m5_buy = c5["EMA20"] > c5["EMA50"] > c5["EMA200"]
    m5_sell = c5["EMA20"] < c5["EMA50"] < c5["EMA200"]

    # Confirmation M15: on bloque seulement si M15 est clairement opposé.
    m15_buy = c15["EMA20"] > c15["EMA50"]
    m15_sell = c15["EMA20"] < c15["EMA50"]

    buy = m5_buy and not m15_sell
    sell = m5_sell and not m15_buy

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
    choch_buy = last["close"] > last["EMA50"] and last["EMA20"] > last["EMA50"]
    choch_sell = last["close"] < last["EMA50"] and last["EMA20"] < last["EMA50"]
    return choch_buy, choch_sell


# ==========================================
# FAIR VALUE GAP
# ==========================================

def detect_fvg(df):
    buy = df["low"].iloc[-1] > df["high"].iloc[-3]
    sell = df["high"].iloc[-1] < df["low"].iloc[-3]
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

    # SMC reversal bonus
    if sell_trend and rsi_value >= 60:
        conf += 5
    if buy_trend and rsi_value <= 40:
        conf += 5

    return min(conf, 100)


# ==========================================
# SESSION FILTER
# ==========================================

def session_filter():
    return True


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

def analyze(df5, df15, symbol="XAU/USD"):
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

    # M5 is the primary decision timeframe; M15 is confirmation only.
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

    # نجيب SL/TP حسب الزوج
    sl_pts, tp1_pts, tp2_pts, tp3_pts = get_symbol_config(symbol)

    # تحديد عدد الخانات بعد الفاصلة حسب السعر
    decimals = 2 if price > 100 else 5

    # BUY
    if buy_trend and (m > ms or r <= 50):
        sl = price - sl_pts
        tp1 = price + tp1_pts
        tp2 = price + tp2_pts
        tp3 = price + tp3_pts

        return {
            "signal": "BUY",
            "price": round(price, decimals),
            "sl": round(sl, decimals),
            "tp1": round(tp1, decimals),
            "tp2": round(tp2, decimals),
            "tp3": round(tp3, decimals),
            "confidence": f"{confidence}%",
            "duration": "15-45 Minutes",
            "exit_plan": {
                "tp1": "BreakEven",
                "tp2": "Close70",
                "tp3": "Close100"
            }
        }

    # SELL
    if sell_trend and (m < ms or r >= 50):
        sl = price + sl_pts
        tp1 = price - tp1_pts
        tp2 = price - tp2_pts
        tp3 = price - tp3_pts

        return {
            "signal": "SELL",
            "price": round(price, decimals),
            "sl": round(sl, decimals),
            "tp1": round(tp1, decimals),
            "tp2": round(tp2, decimals),
            "tp3": round(tp3, decimals),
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
# TRADE CLOSE / EXIT SYSTEM
# =====================================================

def check_exit(trade, df5, df15):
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

    # 1. SL HIT
    if direction == "BUY":
        if current_low <= trade["sl"]:
            return _build_close(trade, current_price, "SL_HIT",
                "وقف الخسارة لمس - إغلاق الصفقة خسارة",
                elapsed_minutes, result="LOSS")
    else:
        if current_high >= trade["sl"]:
            return _build_close(trade, current_price, "SL_HIT",
                "وقف الخسارة لمس - إغلاق الصفقة خسارة",
                elapsed_minutes, result="LOSS")

    # 2. TP3 - Close 100%
    if not trade.get("tp3_hit"):
        if direction == "BUY" and current_high >= trade["tp3"]:
            return _build_close(trade, current_price, "TP3_HIT",
                "الهدف 3 تحقق - إغلاق 100% ربح",
                elapsed_minutes, result="WIN", tp_level="TP3")
        elif direction == "SELL" and current_low <= trade["tp3"]:
            return _build_close(trade, current_price, "TP3_HIT",
                "الهدف 3 تحقق - إغلاق 100% ربح",
                elapsed_minutes, result="WIN", tp_level="TP3")

    # 3. TP2 - Close 70%
    if not trade.get("tp2_hit"):
        if direction == "BUY" and current_high >= trade["tp2"]:
            return _build_close(trade, current_price, "TP2_HIT",
                "الهدف 2 تحقق - إغلاق 70% ونقل SL لسعر الدخول",
                elapsed_minutes, result="PARTIAL_WIN", tp_level="TP2")
        elif direction == "SELL" and current_low <= trade["tp2"]:
            return _build_close(trade, current_price, "TP2_HIT",
                "الهدف 2 تحقق - إغلاق 70% ونقل SL لسعر الدخول",
                elapsed_minutes, result="PARTIAL_WIN", tp_level="TP2")

    # 4. TP1 - BreakEven
    if not trade.get("tp1_hit"):
        if direction == "BUY" and current_high >= trade["tp1"]:
            return _build_close(trade, current_price, "TP1_HIT",
                "الهدف 1 تحقق - نقل SL لسعر الدخول",
                elapsed_minutes, result="BREAK_EVEN", tp_level="TP1")
        elif direction == "SELL" and current_low <= trade["tp1"]:
            return _build_close(trade, current_price, "TP1_HIT",
                "الهدف 1 تحقق - نقل SL لسعر الدخول",
                elapsed_minutes, result="BREAK_EVEN", tp_level="TP1")

    # 5. TIME LIMIT
    if elapsed_minutes >= MAX_TRADE_MINUTES:
        return _build_close(trade, current_price, "TIME_EXIT",
            f"الوقت انتهى ({MAX_TRADE_MINUTES} دقيقة) - إغلاق الصفقة",
            elapsed_minutes, result="TIME_EXIT")

    # 6. TREND REVERSAL
    if CLOSE_ON_TREND_REVERSAL and df15 is not None:
        df15i = calculate_indicators(df15)
        c15 = df15i.iloc[-1]
        if direction == "BUY" and c15["EMA20"] < c15["EMA50"]:
            return _build_close(trade, current_price, "REVERSAL",
                "انعكاس الاتجاه على 15min - إغلاق الصفقة",
                elapsed_minutes, result="REVERSAL")
        if direction == "SELL" and c15["EMA20"] > c15["EMA50"]:
            return _build_close(trade, current_price, "REVERSAL",
                "انعكاس الاتجاه على 15min - إغلاق الصفقة",
                elapsed_minutes, result="REVERSAL")

    return None


def _build_close(trade, exit_price, exit_type, reason, elapsed, result="WIN", tp_level=None):
    direction = trade["signal"]
    entry = trade["entry_price"]

    if direction == "BUY":
        pnl_points = exit_price - entry
    else:
        pnl_points = entry - exit_price

    return {
        "exit_type": exit_type,
        "exit_price": round(exit_price, 5),
        "entry_price": entry,
        "signal": direction,
        "pnl_points": round(pnl_points, 5),
        "reason": reason,
        "elapsed_minutes": round(elapsed, 1),
        "result": result,
        "tp_level": tp_level
    }


def format_close_signal(close_data):
    if close_data is None:
        return None

    pnl = close_data["pnl_points"]
    pnl_usd = pnl * 0.01 * 100
    pnl_mad = pnl_usd * 10

    sign = "+" if pnl >= 0 else ""
    usd_sign = "+" if pnl_usd >= 0 else ""
    mad_sign = "+" if pnl_mad >= 0 else ""

    result_emoji = "✅" if pnl >= 0 else "❌"

    tp_info = ""
    if close_data.get("tp_level"):
        tp_info = f"\n\n🎯 <b>الهدف المحقق:</b> {close_data['tp_level']}"

    msg = f"""
{result_emoji} <b>إغلاق صفقة - MEHDI GOLD AI PRO</b>

━━━━━━━━━━━━━━━━━━━━

📊 <b>الصفقة:</b> {close_data['signal']}

💵 <b>سعر الدخول:</b> {close_data['entry_price']}

💸 <b>سعر الإغلاق:</b> {close_data['exit_price']}

📝 <b>السبب:</b> {close_data['reason']}

⏱️ <b>المدة:</b> {close_data['elapsed_minutes']:.0f} دقيقة{tp_info}

━━━━━━━━━━━━━━━━━━━━

📊 <b>الربح/الخسارة:</b>

💵 {sign}{pnl:.2f} نقطة

💰 {usd_sign}{pnl_usd:.2f} دولار

🇲🇦 {mad_sign}{pnl_mad:.0f} درهم

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO</b>
"""
    return msg
