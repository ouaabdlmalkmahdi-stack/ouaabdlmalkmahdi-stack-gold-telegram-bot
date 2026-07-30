import pandas as pd
import ta

def analyze(df):
    df["ema50"] = ta.trend.EMAIndicator(df["close"], window=50).ema_indicator()
    df["ema200"] = ta.trend.EMAIndicator(df["close"], window=200).ema_indicator()

    df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=14).rsi()

    macd = ta.trend.MACD(df["close"])
    df["macd"] = macd.macd()
    df["signal"] = macd.macd_signal()

    last = df.iloc[-1]

    if (
        last["ema50"] > last["ema200"]
        and last["rsi"] < 70
        and last["macd"] > last["signal"]
    ):
        return "BUY"

    if (
        last["ema50"] < last["ema200"]
        and last["rsi"] > 30
        and last["macd"] < last["signal"]
    ):
        return "SELL"

    return "WAIT"
