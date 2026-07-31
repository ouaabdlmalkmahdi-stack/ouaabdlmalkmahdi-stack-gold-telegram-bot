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

    # Indicators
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

    # ==========================
    # FILTERS
    # ==========================

    if atr_value <= 0:
        return None

    if adx_value < ADX_MIN:
        return None

    if abs(price - ema_medium) < atr_value * 0.10:
        return None

    trend_buy = (
        ema_fast > ema_medium
        and ema_medium > ema_slow
    )

    trend_sell = (
        ema_fast < ema_medium
        and ema_medium < ema_slow
    )

    # ==========================
    # BUY
    # ==========================

    confidence = 0

    if trend_buy:

        confidence += 20

        if adx_value >= ADX_MIN:
            confidence += 20

        if BUY_RSI_MIN <= rsi_value <= BUY_RSI_MAX:
            confidence += 20

        if macd_value > macd_signal:
            confidence += 20

        if ema_fast > ema_medium:
            confidence += 20

        if confidence >= MIN_CONFIDENCE:

            return {

                "signal": "BUY",

                "price": round(price, 2),

                "tp1": round(price + atr_value * TP1_MULTIPLIER, 2),

                "tp2": round(price + atr_value * TP2_MULTIPLIER, 2),

                "tp3": round(price + atr_value * TP3_MULTIPLIER, 2),

                "sl": round(price - atr_value * SL_MULTIPLIER, 2),

                "confidence": f"{confidence}%"

            }

    # ==========================
    # SELL
    # ==========================

    confidence = 0

    if trend_sell:

        confidence += 20

        if adx_value >= ADX_MIN:
            confidence += 20

        if SELL_RSI_MIN <= rsi_value <= SELL_RSI_MAX:
            confidence += 20

        if macd_value < macd_signal:
            confidence += 20

        if ema_fast < ema_medium:
            confidence += 20

        if confidence >= MIN_CONFIDENCE:

            return {

                "signal": "SELL",

                "price": round(price, 2),

                "tp1": round(price - atr_value * TP1_MULTIPLIER, 2),

                "tp2": round(price - atr_value * TP2_MULTIPLIER, 2),

                "tp3": round(price - atr_value * TP3_MULTIPLIER, 2),

                "sl": round(price + atr_value * SL_MULTIPLIER, 2),

                "confidence": f"{confidence}%"

            }

    return None
