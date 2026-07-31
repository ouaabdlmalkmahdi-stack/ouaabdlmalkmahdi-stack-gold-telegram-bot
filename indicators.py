import pandas as pd
import numpy as np

# =====================================================
# EMA
# =====================================================

def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


# =====================================================
# RSI
# =====================================================

def rsi(series, period=14):

    delta = series.diff()

    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)

    avg_gain = gain.ewm(alpha=1/period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, adjust=False).mean()

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


# =====================================================
# MACD
# =====================================================

def macd(series):

    ema12 = ema(series, 12)
    ema26 = ema(series, 26)

    macd_line = ema12 - ema26
    signal = ema(macd_line, 9)
    histogram = macd_line - signal

    return macd_line, signal, histogram


# =====================================================
# ATR
# =====================================================

def atr(df, period=14):

    high = df["high"]
    low = df["low"]
    close = df["close"]

    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    return tr.rolling(period).mean()


# =====================================================
# ADX
# =====================================================

def adx(df, period=14):

    high = df["high"]
    low = df["low"]
    close = df["close"]

    plus_dm = high.diff()
    minus_dm = -low.diff()

    plus_dm = plus_dm.where(
        (plus_dm > minus_dm) & (plus_dm > 0),
        0
    )

    minus_dm = minus_dm.where(
        (minus_dm > plus_dm) & (minus_dm > 0),
        0
    )

    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()

    tr = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    atr_value = tr.rolling(period).mean()

    plus_di = (
        100 *
        plus_dm.rolling(period).mean()
        / atr_value
    )

    minus_di = (
        100 *
        minus_dm.rolling(period).mean()
        / atr_value
    )

    dx = (
        (plus_di - minus_di).abs()
        /
        (plus_di + minus_di)
    ) * 100

    return dx.rolling(period).mean()


# =====================================================
# TREND
# =====================================================

def trend_direction(ema_fast, ema_medium, ema_slow):

    if ema_fast > ema_medium > ema_slow:
        return "BUY"

    if ema_fast < ema_medium < ema_slow:
        return "SELL"

    return "SIDEWAYS"
