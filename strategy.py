import pandas as pd
from ta.trend import EMAIndicator
from ta.momentum import RSIIndicator

def analyze(data):
    if data is None:
        return None

    df = pd.DataFrame(data)

    df["close"] = df["close"].astype(float)

    ema20 = EMAIndicator(df["close"], window=20).ema_indicator()
    ema50 = EMAIndicator(df["close"], window=50).ema_indicator()
    rsi = RSIIndicator(df["close"], window=14).rsi()

    last_price = df["close"].iloc[-1]
    last_ema20 = ema20.iloc[-1]
    last_ema50 = ema50.iloc[-1]
    last_rsi = rsi.iloc[-1]

    if last_ema20 > last_ema50 and last_rsi < 70:
        return {
            "signal": "BUY",
            "price": last_price
        }

    if last_ema20 < last_ema50 and last_rsi > 30:
        return {
            "signal": "SELL",
            "price": last_price
        }

    return None
