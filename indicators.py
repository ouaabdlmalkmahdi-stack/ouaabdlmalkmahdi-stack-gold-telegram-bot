import pandas as pd


# ==========================
# EMA
# ==========================
def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


# ==========================
# SMA
# ==========================
def sma(series, period):
    return series.rolling(period).mean()


# ==========================
# RSI
# ==========================
def rsi(series, period=14):

    delta = series.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(alpha=1/period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, adjust=False).mean()

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


# ==========================
# MACD
# ==========================
def macd(series):

    ema12 = ema(series, 12)
    ema26 = ema(series, 26)

    macd_line = ema12 - ema26
    signal_line = ema(macd_line, 9)

    return macd_line, signal_line


# ==========================
# ATR
# ==========================
def atr(df, period=14):

    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    return tr.ewm(alpha=1/period, adjust=False).mean()


# ==========================
# ADX
# ==========================
def adx(df, period=14):

    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    plus_dm = high.diff()
    minus_dm = -low.diff()

    plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0)

    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs()
    ], axis=1).max(axis=1)

    atr_value = tr.rolling(period).mean()

    plus_di = 100 * (plus_dm.rolling(period).sum() / atr_value)
    minus_di = 100 * (minus_dm.rolling(period).sum() / atr_value)

    dx = ((plus_di - minus_di).abs() / (plus_di + minus_di)) * 100

    return dx.rolling(period).mean()
