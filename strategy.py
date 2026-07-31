import pandas as pd
from indicators import ema, rsi, macd, atr


def analyze(data):

    if data is None or len(data) < 200:
        return None

    df = pd.DataFrame(data)

    # تحويل القيم إلى float
    df["open"] = df["open"].astype(float)
    df["high"] = df["high"].astype(float)
    df["low"] = df["low"].astype(float)
    df["close"] = df["close"].astype(float)

    # Indicators
    df["EMA20"] = ema(df["close"], 20)
    df["EMA50"] = ema(df["close"], 50)
    df["EMA200"] = ema(df["close"], 200)

    df["RSI"] = rsi(df["close"])

    df["MACD"], df["MACD_SIGNAL"] = macd(df["close"])

    df["ATR"] = atr(df)

    last = df.iloc[-1]

    price = last["close"]
    ema20 = last["EMA20"]
    ema50 = last["EMA50"]
    ema200 = last["EMA200"]

    rsi_value = last["RSI"]

    macd_value = last["MACD"]
    macd_signal = last["MACD_SIGNAL"]

    atr_value = last["ATR"]

    if pd.isna(atr_value):
        return None

    # BUY
    if (
        ema20 > ema50
        and ema50 > ema200
        and macd_value > macd_signal
        and 50 <= rsi_value <= 68
    ):

        confidence = 70

        if ema20 > ema50:
            confidence += 10

        if ema50 > ema200:
            confidence += 10

        if macd_value > macd_signal:
            confidence += 5

        if 55 <= rsi_value <= 65:
            confidence += 5

        return {
            "signal": "BUY",
            "price": f"{price:.2f}",
            "tp1": f"{price + atr_value * 1.5:.2f}",
            "tp2": f"{price + atr_value * 3:.2f}",
            "tp3": f"{price + atr_value * 5:.2f}",
            "sl": f"{price - atr_value * 1.5:.2f}",
            "confidence": f"{confidence}%"
        }

    # SELL
    if (
        ema20 < ema50
        and ema50 < ema200
        and macd_value < macd_signal
        and 32 <= rsi_value <= 50
    ):

        confidence = 70

        if ema20 < ema50:
            confidence += 10

        if ema50 < ema200:
            confidence += 10

        if macd_value < macd_signal:
            confidence += 5

        if 35 <= rsi_value <= 45:
            confidence += 5

        return {
            "signal": "SELL",
            "price": f"{price:.2f}",
            "tp1": f"{price - atr_value * 1.5:.2f}",
            "tp2": f"{price - atr_value * 3:.2f}",
            "tp3": f"{price - atr_value * 5:.2f}",
            "sl": f"{price + atr_value * 1.5:.2f}",
            "confidence": f"{confidence}%"
        }

    return None
