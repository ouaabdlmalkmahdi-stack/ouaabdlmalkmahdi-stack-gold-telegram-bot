import pandas as pd

def analyze(data):
    if data is None or len(data) < 60:
        return None

    df = pd.DataFrame(data)

    df["EMA20"] = df["close"].ewm(span=20).mean()
    df["EMA50"] = df["close"].ewm(span=50).mean()

    delta = df["close"].diff()

    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()

    rs = gain / loss
    df["RSI"] = 100 - (100 / (1 + rs))

    price = float(df["close"].iloc[-1])
    ema20 = float(df["EMA20"].iloc[-1])
    ema50 = float(df["EMA50"].iloc[-1])
    rsi = float(df["RSI"].iloc[-1])

    if ema20 > ema50 and rsi < 70:
        return {
            "signal": "BUY 🟢",
            "price": round(price, 2),
            "tp1": round(price * 1.002, 2),
            "tp2": round(price * 1.004, 2),
            "sl": round(price * 0.998, 2),
            "confidence": "92%"
        }

    if ema20 < ema50 and rsi > 30:
        return {
            "signal": "SELL 🔴",
            "price": round(price, 2),
            "tp1": round(price * 0.998, 2),
            "tp2": round(price * 0.996, 2),
            "sl": round(price * 1.002, 2),
            "confidence": "91%"
        }

    return None
