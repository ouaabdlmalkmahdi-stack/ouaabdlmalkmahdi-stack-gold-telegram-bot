# strategy_v7.py

from dataclasses import dataclass
from typing import Optional
import pandas as pd
import numpy as np


@dataclass
class Signal:
    side: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    confidence: int
    reason: str


# =========================
# SETTINGS
# =========================

EMA_FAST = 20
EMA_MEDIUM = 50
EMA_SLOW = 200

RSI_PERIOD = 14
ATR_PERIOD = 14
ADX_PERIOD = 14

RSI_BUY_MIN = 52
RSI_BUY_MAX = 68
RSI_SELL_MIN = 32
RSI_SELL_MAX = 48

ADX_MIN = 20

ATR_SL_MULTIPLIER = 1.5

RR_TP1 = 1.0
RR_TP2 = 2.0

MAX_RISK_PERCENT = 0.5


# =========================
# INDICATORS
# =========================

def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


def rsi(series, period=14):
    delta = series.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1 / period,
        min_periods=period,
        adjust=False
    ).mean()

    avg_loss = loss.ewm(
        alpha=1 / period,
        min_periods=period,
        adjust=False
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    return 100 - (100 / (1 + rs))


def atr(df, period=14):
    high = df["high"]
    low = df["low"]
    close = df["close"]

    prev_close = close.shift(1)

    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)

    return tr.ewm(
        alpha=1 / period,
        min_periods=period,
        adjust=False
    ).mean()


def macd(series):
    fast = ema(series, 12)
    slow = ema(series, 26)

    line = fast - slow
    signal = ema(line, 9)

    return line, signal


def adx(df, period=14):
    high = df["high"]
    low = df["low"]
    close = df["close"]

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = np.where(
        (up_move > down_move) & (up_move > 0),
        up_move,
        0
    )

    minus_dm = np.where(
        (down_move > up_move) & (down_move > 0),
        down_move,
        0
    )

    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs()
    ], axis=1).max(axis=1)

    atr_value = tr.ewm(
        alpha=1 / period,
        min_periods=period,
        adjust=False
    ).mean()

    plus_di = (
        100 *
        pd.Series(plus_dm, index=df.index)
        .ewm(alpha=1 / period, adjust=False)
        .mean()
        / atr_value
    )

    minus_di = (
        100 *
        pd.Series(minus_dm, index=df.index)
        .ewm(alpha=1 / period, adjust=False)
        .mean()
        / atr_value
    )

    dx = (
        100 *
        (plus_di - minus_di).abs()
        / (plus_di + minus_di).replace(0, np.nan)
    )

    return dx.ewm(
        alpha=1 / period,
        min_periods=period,
        adjust=False
    ).mean()


# =========================
# PREPARE DATA
# =========================

def prepare_m5(df):
    df = df.copy()

    df.columns = [c.lower().strip() for c in df.columns]

    required = {"open", "high", "low", "close"}

    if not required.issubset(df.columns):
        raise ValueError(
            f"M5 data must contain: {required}"
        )

    df["ema20"] = ema(df["close"], EMA_FAST)
    df["ema50"] = ema(df["close"], EMA_MEDIUM)

    df["rsi"] = rsi(
        df["close"],
        RSI_PERIOD
    )

    df["atr"] = atr(
        df,
        ATR_PERIOD
    )

    df["macd"], df["macd_signal"] = macd(
        df["close"]
    )

    df["adx"] = adx(
        df,
        ADX_PERIOD
    )

    return df


def prepare_m15(df):
    df = df.copy()

    df.columns = [c.lower().strip() for c in df.columns]

    df["ema50"] = ema(
        df["close"],
        EMA_MEDIUM
    )

    df["ema200"] = ema(
        df["close"],
        EMA_SLOW
    )

    return df


# =========================
# NEWS FILTER
# =========================

def news_blocked(
    current_time,
    news_events,
    before_minutes=30,
    after_minutes=20
):
    """
    news_events format:

    [
        {
            "time": datetime,
            "impact": "high"
        }
    ]
    """

    if not news_events:
        return False

    for event in news_events:

        impact = str(
            event.get("impact", "")
        ).lower()

        if impact not in (
            "high",
            "3",
            "red"
        ):
            continue

        event_time = event["time"]

        minutes = (
            current_time - event_time
        ).total_seconds() / 60

        if (
            -before_minutes
            <= minutes
            <= after_minutes
        ):
            return True

    return False


# =========================
# SWING LEVELS
# =========================

def recent_swing_low(df, lookback=8):
    return df["low"].iloc[-lookback:].min()


def recent_swing_high(df, lookback=8):
    return df["high"].iloc[-lookback:].max()


# =========================
# MAIN STRATEGY
# =========================

def generate_signal(
    m5,
    m15,
    news_events=None
) -> Optional[Signal]:

    if len(m5) < 250:
        return None

    if len(m15) < 210:
        return None

    m5 = prepare_m5(m5)
    m15 = prepare_m15(m15)

    # IMPORTANT:
    # Use CLOSED candles only.
    a = m5.iloc[-2]
    b = m5.iloc[-3]

    htf = m15.iloc[-2]

    current_time = (
        m5.index[-2]
        if isinstance(m5.index, pd.DatetimeIndex)
        else None
    )

    # =========================
    # NEWS
    # =========================

    if (
        current_time is not None
        and news_blocked(
            current_time,
            news_events
        )
    ):
        return None

    # =========================
    # BASIC DATA CHECK
    # =========================

    values = [
        a["close"],
        a["ema20"],
        a["ema50"],
        a["rsi"],
        a["atr"],
        a["macd"],
        a["macd_signal"],
        a["adx"],
        htf["ema50"],
        htf["ema200"]
    ]

    if any(pd.isna(x) for x in values):
        return None

    if a["atr"] <= 0:
        return None

    if a["adx"] < ADX_MIN:
        return None

    price = float(a["close"])

    # =========================
    # HIGHER TIMEFRAME TREND
    # =========================

    htf_buy = (
        htf["ema50"] > htf["ema200"]
    )

    htf_sell = (
        htf["ema50"] < htf["ema200"]
    )

    # =========================
    # M5 TREND
    # =========================

    m5_buy = (
        a["ema20"] > a["ema50"]
    )

    m5_sell = (
        a["ema20"] < a["ema50"]
    )

    # =========================
    # PULLBACK
    # =========================

    pullback_buy = (
        b["low"] <= b["ema20"]
        or
        b["low"] <= b["ema50"]
    )

    pullback_sell = (
        b["high"] >= b["ema20"]
        or
        b["high"] >= b["ema50"]
    )

    # =========================
    # CANDLE CONFIRMATION
    # =========================

    bullish_confirmation = (
        a["close"] > a["open"]
        and
        a["close"] > b["high"]
    )

    bearish_confirmation = (
        a["close"] < a["open"]
        and
        a["close"] < b["low"]
    )

    # =========================
    # MOMENTUM
    # =========================

    buy_momentum = (
        a["rsi"] >= RSI_BUY_MIN
        and
        a["rsi"] <= RSI_BUY_MAX
        and
        a["macd"] > a["macd_signal"]
    )

    sell_momentum = (
        a["rsi"] >= RSI_SELL_MIN
        and
        a["rsi"] <= RSI_SELL_MAX
        and
        a["macd"] < a["macd_signal"]
    )

    # =========================
    # BUY
    # =========================

    if (
        htf_buy
        and m5_buy
        and pullback_buy
        and bullish_confirmation
        and buy_momentum
    ):

        swing_low = recent_swing_low(
            m5.iloc[:-1],
            8
        )

        atr_value = float(a["atr"])

        sl = min(
            price - atr_value * ATR_SL_MULTIPLIER,
            swing_low
        )

        risk = price - sl

        if risk <= 0:
            return None

        tp1 = price + risk * RR_TP1
        tp2 = price + risk * RR_TP2

        confidence = 70

        if a["adx"] >= 25:
            confidence += 5

        if a["adx"] >= 30:
            confidence += 5

        if a["rsi"] >= 55:
            confidence += 5

        confidence = min(
            confidence,
            95
        )

        return Signal(
            side="BUY",
            entry=price,
            sl=float(sl),
            tp1=float(tp1),
            tp2=float(tp2),
            confidence=confidence,
            reason=(
                "M15 trend + M5 pullback + "
                "momentum + breakout"
            )
        )

    # =========================
    # SELL
    # =========================

    if (
        htf_sell
        and m5_sell
        and pullback_sell
        and bearish_confirmation
        and sell_momentum
    ):

        swing_high = recent_swing_high(
            m5.iloc[:-1],
            8
        )

        atr_value = float(a["atr"])

        sl = max(
            price + atr_value * ATR_SL_MULTIPLIER,
            swing_high
        )

        risk = sl - price

        if risk <= 0:
            return None

        tp1 = price - risk * RR_TP1
        tp2 = price - risk * RR_TP2

        confidence = 70

        if a["adx"] >= 25:
            confidence += 5

        if a["adx"] >= 30:
            confidence += 5

        if a["rsi"] <= 45:
            confidence += 5

        confidence = min(
            confidence,
            95
        )

        return Signal(
            side="SELL",
            entry=price,
            sl=float(sl),
            tp1=float(tp1),
            tp2=float(tp2),
            confidence=confidence,
            reason=(
                "M15 trend + M5 pullback + "
                "momentum + breakout"
            )
        )

    return None
