import pandas as pd
from indicators import ema, rsi, macd, atr

def analyze(data):

    if data is None or len(data) < 100:
        return None

    df = pd.DataFrame(data)

    df["EMA20"] = ema(df["close"], 20)
    df["EMA50"] = ema(df["close"], 50)

    df["RSI"] = rsi(df["close"])

    df["MACD"], df["MACD_SIGNAL"] = macd(df["close"])

    df["ATR"] = atr(df)

    last = df.iloc[-1]

    price = float(last["close"])
    ema20 = float(last["EMA20"])
    ema50 = float(last["EMA50"])
    rsi_value = float(last["RSI"])
    macd_value = float(last["MACD"])
    signal_value = float(last["MACD_SIGNAL"])
    atr_value = float(last["ATR"])

    # BUY
    if (
        ema20 > ema50
        and macd_value > signal_value
        and 45 < rsi_value < 70
    ):

        return {
            "signal": "BUY",
            "price": round(price,2),
            "tp1": round(price + atr_value*1.5,2),
            "tp2": round(price + atr_value*3,2),
            "tp3": round(price + atr_value*5,2),
            "sl": round(price - atr_value*1.5,2),
            "confidence": "High"
        }

    # SELL
    if (
        ema20 < ema50
        and macd_value < signal_value
        and 30 < rsi_value < 55
    ):

        return {
            "signal": "SELL",
            "price": round(price,2),
            "tp1": round(price - atr_value*1.5,2),
            "tp2": round(price - atr_value*3,2),
            "tp3": round(price - atr_value*5,2),
            "sl": round(price + atr_value*1.5,2),
            "confidence": "High"
        }

    return None
