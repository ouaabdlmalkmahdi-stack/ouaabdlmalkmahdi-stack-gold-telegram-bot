import pandas as pd

from indicators import (
    ema,
    rsi,
    macd,
    atr,
    adx
)

from config import (
    EMA_FAST,
    EMA_MEDIUM,
    EMA_SLOW,

    RSI_PERIOD,
    BUY_RSI_MIN,
    BUY_RSI_MAX,
    SELL_RSI_MIN,
    SELL_RSI_MAX,

    ATR_PERIOD,

    TP1_MULTIPLIER,
    TP2_MULTIPLIER,
    TP3_MULTIPLIER,

    SL_MULTIPLIER,

    MIN_CONFIDENCE,
    ADX_MIN
)


def analyze(data):

    if data is None:
        return None

    if len(data) < 220:
        return None

    df = pd.DataFrame(data)

    df["open"] = df["open"].astype(float)
    df["high"] = df["high"].astype(float)
    df["low"] = df["low"].astype(float)
    df["close"] = df["close"].astype(float)

    if "volume" in df.columns:
        df["volume"] = df["volume"].astype(float)

    df["EMA_FAST"] = ema(df["close"], EMA_FAST)
    df["EMA_MEDIUM"] = ema(df["close"], EMA_MEDIUM)
    df["EMA_SLOW"] = ema(df["close"], EMA_SLOW)

    df["RSI"] = rsi(df["close"], RSI_PERIOD)

    df["MACD"], df["MACD_SIGNAL"] = macd(df["close"])

    df["ATR"] = atr(df, ATR_PERIOD)

    df["ADX"] = adx(df)

    last = df.iloc[-1]

    price = float(last["close"])

    ema_fast = float(last["EMA_FAST"])
    ema_medium = float(last["EMA_MEDIUM"])
    ema_slow = float(last["EMA_SLOW"])

    rsi_value = float(last["RSI"])

    macd_value = float(last["MACD"])
    macd_signal = float(last["MACD_SIGNAL"])

    atr_value = float(last["ATR"])

    adx_value = float(last["ADX"])

    if pd.isna(atr_value):
        return None

    if pd.isna(adx_value):
        return None

    confidence = 0

    trend_buy = (
        ema_fast > ema_medium
        and ema_medium > ema_slow
    )

    trend_sell = (
        ema_fast < ema_medium
        and ema_medium < ema_slow
    )
        # ==========================
    # CONFIDENCE SCORE
    # ==========================

    if adx_value >= ADX_MIN:
        confidence += 20

    if trend_buy or trend_sell:
        confidence += 20

    if abs(macd_value - macd_signal) > 0:
        confidence += 20

    # ==========================
    # BUY CONDITIONS
    # ==========================

    if trend_buy:

        if BUY_RSI_MIN <= rsi_value <= BUY_RSI_MAX:

            confidence += 20

        if macd_value > macd_signal:

            confidence += 20

        if confidence >= MIN_CONFIDENCE:

            sl = price - (atr_value * SL_MULTIPLIER)

            tp1 = price + (atr_value * TP1_MULTIPLIER)

            tp2 = price + (atr_value * TP2_MULTIPLIER)

            tp3 = price + (atr_value * TP3_MULTIPLIER)

            return {

                "signal": "BUY",

                "price": round(price, 2),

                "tp1": round(tp1, 2),

                "tp2": round(tp2, 2),

                "tp3": round(tp3, 2),

                "sl": round(sl, 2),

                "confidence": f"{confidence}%"

            }

    # ==========================
    # SELL CONDITIONS
    # ==========================

    if trend_sell:

        confidence = 0

        if adx_value >= ADX_MIN:
            confidence += 20

        confidence += 20

        if SELL_RSI_MIN <= rsi_value <= SELL_RSI_MAX:
            confidence += 20

        if macd_value < macd_signal:
            confidence += 20

        confidence += 20

        if confidence >= MIN_CONFIDENCE:

            sl = price + (atr_value * SL_MULTIPLIER)

            tp1 = price - (atr_value * TP1_MULTIPLIER)

            tp2 = price - (atr_value * TP2_MULTIPLIER)

            tp3 = price - (atr_value * TP3_MULTIPLIER)

            return {

                "signal": "SELL",

                "price": round(price, 2),

                "tp1": round(tp1, 2),

                "tp2": round(tp2, 2),

                "tp3": round(tp3, 2),

                "sl": round(sl, 2),

                "confidence": f"{confidence}%"

            } 
    # ==========================
    # EXTRA FILTERS
    # ==========================

    # تجاهل السوق إذا كان ATR ضعيف جداً
    if atr_value <= 0:
        return None

    # تجاهل السوق إذا كان ADX أقل من الحد الأدنى
    if adx_value < ADX_MIN:
        return None

    # تجاهل إذا كان السعر قريب جداً من EMA50
    if abs(price - ema_medium) < (atr_value * 0.10):
        return None

    # ==========================
    # NO SIGNAL
    # ==========================

    return None
