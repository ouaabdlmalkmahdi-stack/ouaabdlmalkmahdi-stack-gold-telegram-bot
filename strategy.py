import pandas as pd
from indicators import ema, rsi, macd, atr


def analyze(data):

    if data is None:
        return None

    if len(data) < 220:
        return None

    df = pd.DataFrame(data)

    # Convert
    for col in ["open", "high", "low", "close"]:
        df[col] = df[col].astype(float)

    # =====================
    # Indicators
    # =====================

    df["EMA20"] = ema(df["close"], 20)
    df["EMA50"] = ema(df["close"], 50)
    df["EMA200"] = ema(df["close"], 200)

    df["RSI"] = rsi(df["close"])

    df["MACD"], df["MACD_SIGNAL"] = macd(df["close"])

    df["ATR"] = atr(df)

    last = df.iloc[-1]
    prev = df.iloc[-2]

    price = last.close

    atr_value = last.ATR

    if pd.isna(atr_value):
        return None

    confidence = 0

    # =====================
    # EMA TREND
    # =====================

    uptrend = (
        last.EMA20 > last.EMA50 >
        last.EMA200
    )

    downtrend = (
        last.EMA20 < last.EMA50 <
        last.EMA200
    )

    if uptrend:
        confidence += 30

    if downtrend:
        confidence += 30

    # =====================
    # MACD
    # =====================

    macd_buy = (
        last.MACD > last.MACD_SIGNAL
        and prev.MACD <= prev.MACD_SIGNAL
    )

    macd_sell = (
        last.MACD < last.MACD_SIGNAL
        and prev.MACD >= prev.MACD_SIGNAL
    )

    if macd_buy or macd_sell:
        confidence += 20

    # =====================
    # RSI
    # =====================

    if 50 <= last.RSI <= 65:
        confidence += 20

    if 35 <= last.RSI <= 50:
        confidence += 20

    # =====================
    # Candle Direction
    # =====================

    if last.close > last.open:
        confidence += 15

    if last.close < last.open:
        confidence += 15

    # =====================
    # BUY
    # =====================

    if (
        uptrend
        and macd_buy
        and last.RSI > 50
        and confidence >= 70
    ):

        sl = price - atr_value * 2

        tp1 = price + atr_value * 2
        tp2 = price + atr_value * 4
        tp3 = price + atr_value * 6

        rr = round((tp3-price)/(price-sl),2)

        return {

            "signal":"BUY",

            "price":round(price,2),

            "tp1":round(tp1,2),

            "tp2":round(tp2,2),

            "tp3":round(tp3,2),

            "sl":round(sl,2),

            "confidence":f"{confidence}%",

            "rr":rr

        }

    # =====================
    # SELL
    # =====================

    if (
        downtrend
        and macd_sell
        and last.RSI < 50
        and confidence >= 70
    ):

        sl = price + atr_value * 2

        tp1 = price - atr_value * 2
        tp2 = price - atr_value * 4
        tp3 = price - atr_value * 6

        rr = round((price-tp3)/(sl-price),2)

        return {

            "signal":"SELL",

            "price":round(price,2),

            "tp1":round(tp1,2),

            "tp2":round(tp2,2),

            "tp3":round(tp3,2),

            "sl":round(sl,2),

            "confidence":f"{confidence}%",

            "rr":rr

        }

    return None
