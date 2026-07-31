import pandas as pd
from indicators import ema, rsi, macd, atr


def analyze(data):

    if data is None:
        return None

    df = pd.DataFrame(data)

    if len(df) < 220:
        return None

    # Convert
    for col in ["open", "high", "low", "close"]:
        df[col] = df[col].astype(float)

    # Indicators
    df["EMA20"] = ema(df["close"], 20)
    df["EMA50"] = ema(df["close"], 50)
    df["EMA200"] = ema(df["close"], 200)

    df["RSI"] = rsi(df["close"])

    df["MACD"], df["MACD_SIGNAL"] = macd(df["close"])

    df["ATR"] = atr(df)

    last = df.iloc[-1]
    prev = df.iloc[-2]

    # Trend
    uptrend = (
        last["EMA20"] > last["EMA50"] > last["EMA200"]
    )

    downtrend = (
        last["EMA20"] < last["EMA50"] < last["EMA200"]
    )

    # RSI
    buy_rsi = 50 <= last["RSI"] <= 68
    sell_rsi = 32 <= last["RSI"] <= 50

    # MACD Cross
    buy_macd = (
        prev["MACD"] < prev["MACD_SIGNAL"]
        and last["MACD"] > last["MACD_SIGNAL"]
    )

    sell_macd = (
        prev["MACD"] > prev["MACD_SIGNAL"]
        and last["MACD"] < last["MACD_SIGNAL"]
    )

    price = last["close"]
    atr_value = last["ATR"]

    if pd.isna(atr_value):
        return None

    # Confidence
    confidence = 60

    if abs(last["EMA20"] - last["EMA50"]) > atr_value * 0.3:
        confidence += 10

    if abs(last["MACD"] - last["MACD_SIGNAL"]) > 0:
        confidence += 10

    if 55 <= last["RSI"] <= 62:
        confidence += 10

    confidence = min(confidence, 95)

    # BUY
    if uptrend and buy_macd and buy_rsi:

        return {

            "signal": "BUY",

            "price": round(price,2),

            "tp1": round(price + atr_value*1.5,2),

            "tp2": round(price + atr_value*3,2),

            "tp3": round(price + atr_value*5,2),

            "sl": round(price - atr_value*1.5,2),

            "confidence": f"{confidence}%"

        }

    # SELL
    if downtrend and sell_macd and sell_rsi:

        return {

            "signal": "SELL",

            "price": round(price,2),

            "tp1": round(price - atr_value*1.5,2),

            "tp2": round(price - atr_value*3,2),

            "tp3": round(price - atr_value*5,2),

            "sl": round(price + atr_value*1.5,2),

            "confidence": f"{confidence}%"

        }

    return None
