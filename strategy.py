import pandas as pd
from datetime import datetime

from indicators import (
    ema,
    rsi,
    macd,
    atr,
    adx
)

from config import *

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

        c5["EMA20"] >

        c5["EMA50"] >

        c5["EMA200"]

        and

        c15["EMA20"] >

        c15["EMA50"] >

        c15["EMA200"]

    )

    sell = (

        c5["EMA20"] <

        c5["EMA50"] <

        c5["EMA200"]

        and

        c15["EMA20"] <

        c15["EMA50"] <

        c15["EMA200"]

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
        and
        last["EMA20"] > last["EMA50"]
    )

    choch_sell = (
        last["close"] < last["EMA50"]
        and
        last["EMA20"] < last["EMA50"]
    )

    return choch_buy, choch_sell


# ==========================================
# FAIR VALUE GAP
# ==========================================

def detect_fvg(df):

    buy = (
        df["low"].iloc[-1]
        >
        df["high"].iloc[-3]
    )

    sell = (
        df["high"].iloc[-1]
        <
        df["low"].iloc[-3]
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
    buy_trend,
    sell_trend,
    bos_buy,
    bos_sell,
    choch_buy,
    choch_sell,
    fvg_buy,
    fvg_sell,
    ob_buy,
    ob_sell,
    liq_buy,
    liq_sell,
    rsi_value,
    macd_value,
    macd_signal,
    adx_value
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
# MAIN ANALYZE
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
        buy_trend,
        sell_trend,
        bos_buy,
        bos_sell,
        choch_buy,
        choch_sell,
        fvg_buy,
        fvg_sell,
        ob_buy,
        ob_sell,
        liq_buy,
        liq_sell,
        r,
        m,
        ms,
        d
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

            "price": round(price,2),

            "sl": round(sl,2),

            "tp1": round(tp1,2),

            "tp2": round(tp2,2),

            "tp3": round(tp3,2),

            "confidence": f"{confidence}%",

            "duration": "15-45 Minutes",

            "exit_plan": {

                "tp1":"BreakEven",

                "tp2":"Close70",

                "tp3":"Close100"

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

            "signal":"SELL",

            "price":round(price,2),

            "sl":round(sl,2),

            "tp1":round(tp1,2),

            "tp2":round(tp2,2),

            "tp3":round(tp3,2),

            "confidence":f"{confidence}%",

            "duration":"15-45 Minutes",

            "exit_plan":{

                "tp1":"BreakEven",

                "tp2":"Close70",

                "tp3":"Close100"

            }

        }

    return None 
    
