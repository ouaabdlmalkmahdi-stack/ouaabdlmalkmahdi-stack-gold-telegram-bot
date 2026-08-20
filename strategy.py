# strategy.py
# MEHDI GOLD AI PRO V7
# XAU/USD M5 + M15
# Trend + Pullback + Momentum + News Filter

import pandas as pd
import numpy as np
from datetime import datetime, timezone


# ============================================================
# SETTINGS
# ============================================================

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

TP1_RR = 1.0
TP2_RR = 2.0

MIN_CONFIDENCE = 70

NEWS_BLOCK_BEFORE = 30
NEWS_BLOCK_AFTER = 20


# ============================================================
# INDICATORS
# ============================================================

def ema(series, period):
    return series.ewm(
        span=period,
        adjust=False
    ).mean()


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
        (up_move > down_move) &
        (up_move > 0),
        up_move,
        0
    )

    minus_dm = np.where(
        (down_move > up_move) &
        (down_move > 0),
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
        pd.Series(
            plus_dm,
            index=df.index
        ).ewm(
            alpha=1 / period,
            adjust=False
        ).mean()
        / atr_value
    )

    minus_di = (
        100 *
        pd.Series(
            minus_dm,
            index=df.index
        ).ewm(
            alpha=1 / period,
            adjust=False
        ).mean()
        / atr_value
    )

    dx = (
        100 *
        (plus_di - minus_di).abs()
        /
        (plus_di + minus_di).replace(
            0,
            np.nan
        )
    )

    return dx.ewm(
        alpha=1 / period,
        min_periods=period,
        adjust=False
    ).mean()


# ============================================================
# DATA PREPARATION
# ============================================================

def prepare_m5(df):

    df = df.copy()

    df.columns = [
        str(c).lower().strip()
        for c in df.columns
    ]

    required = {
        "open",
        "high",
        "low",
        "close"
    }

    if not required.issubset(df.columns):
        return None

    df["ema20"] = ema(
        df["close"],
        EMA_FAST
    )

    df["ema50"] = ema(
        df["close"],
        EMA_MEDIUM
    )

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

    df.columns = [
        str(c).lower().strip()
        for c in df.columns
    ]

    required = {
        "open",
        "high",
        "low",
        "close"
    }

    if not required.issubset(df.columns):
        return None

    df["ema50"] = ema(
        df["close"],
        EMA_MEDIUM
    )

    df["ema200"] = ema(
        df["close"],
        EMA_SLOW
    )

    return df


# ============================================================
# NEWS FILTER
# ============================================================

def news_blocked(
    current_time,
    news_events=None
):

    if not news_events:
        return False

    for event in news_events:

        try:

            impact = str(
                event.get(
                    "impact",
                    ""
                )
            ).lower()

            if impact not in (
                "high",
                "3",
                "red"
            ):
                continue

            event_time = event.get("time")

            if event_time is None:
                continue

            if isinstance(
                event_time,
                str
            ):

                event_time = pd.to_datetime(
                    event_time,
                    utc=True
                ).to_pydatetime()

            if event_time.tzinfo is None:
                event_time = event_time.replace(
                    tzinfo=timezone.utc
                )

            if current_time.tzinfo is None:
                current_time = current_time.replace(
                    tzinfo=timezone.utc
                )

            diff_minutes = (
                current_time - event_time
            ).total_seconds() / 60

            if (
                -NEWS_BLOCK_BEFORE
                <= diff_minutes
                <= NEWS_BLOCK_AFTER
            ):
                return True

        except Exception:
            continue

    return False


# ============================================================
# ANALYZE
# Compatible with old main.py
# ============================================================

def analyze(
    df_m5,
    df_m15,
    news_events=None,
    *args,
    **kwargs
):

    try:

        m5 = prepare_m5(df_m5)
        m15 = prepare_m15(df_m15)

        if m5 is None or m15 is None:
            return None

        if len(m5) < 250:
            return None

        if len(m15) < 205:
            return None

        # CLOSED candles ONLY
        candle = m5.iloc[-2]
        previous = m5.iloc[-3]

        htf = m15.iloc[-2]

        numeric_values = [
            candle["close"],
            candle["ema20"],
            candle["ema50"],
            candle["rsi"],
            candle["atr"],
            candle["macd"],
            candle["macd_signal"],
            candle["adx"],
            htf["ema50"],
            htf["ema200"]
        ]

        if any(
            pd.isna(x)
            for x in numeric_values
        ):
            return None

        price = float(
            candle["close"]
        )

        current_time = None

        if isinstance(
            m5.index,
            pd.DatetimeIndex
        ):
            current_time = m5.index[-2]

        # ====================================================
        # NEWS
        # ====================================================

        if current_time is not None:

            if news_blocked(
                current_time,
                news_events
            ):
                print(
                    "📰 NEWS FILTER: "
                    "High-impact event - blocked"
                )
                return None

        # ====================================================
        # ADX
        # ====================================================

        if candle["adx"] < ADX_MIN:
            return None

        # ====================================================
        # M15 TREND
        # ====================================================

        trend_buy = (
            htf["ema50"] >
            htf["ema200"]
        )

        trend_sell = (
            htf["ema50"] <
            htf["ema200"]
        )

        # ====================================================
        # M5 TREND
        # ====================================================

        m5_buy = (
            candle["ema20"] >
            candle["ema50"]
        )

        m5_sell = (
            candle["ema20"] <
            candle["ema50"]
        )

        # ====================================================
        # PULLBACK
        # ====================================================

        pullback_buy = (
            previous["low"]
            <= previous["ema20"]
            or
            previous["low"]
            <= previous["ema50"]
        )

        pullback_sell = (
            previous["high"]
            >= previous["ema20"]
            or
            previous["high"]
            >= previous["ema50"]
        )

        # ====================================================
        # CONFIRMATION
        # ====================================================

        bullish_candle = (
            candle["close"]
            > candle["open"]
            and
            candle["close"]
            > previous["high"]
        )

        bearish_candle = (
            candle["close"]
            < candle["open"]
            and
            candle["close"]
            < previous["low"]
        )

        # ====================================================
        # MOMENTUM
        # ====================================================

        buy_momentum = (
            RSI_BUY_MIN
            <= candle["rsi"]
            <= RSI_BUY_MAX
            and
            candle["macd"]
            > candle["macd_signal"]
        )

        sell_momentum = (
            RSI_SELL_MIN
            <= candle["rsi"]
            <= RSI_SELL_MAX
            and
            candle["macd"]
            < candle["macd_signal"]
        )

        # ====================================================
        # BUY
        # ====================================================

        if (
            trend_buy
            and
            m5_buy
            and
            pullback_buy
            and
            bullish_candle
            and
            buy_momentum
        ):

            atr_value = float(
                candle["atr"]
            )

            swing_low = float(
                m5.iloc[-10:-1]["low"].min()
            )

            sl = min(
                price -
                atr_value *
                ATR_SL_MULTIPLIER,
                swing_low
            )

            risk = price - sl

            if risk <= 0:
                return None

            tp1 = price + risk * TP1_RR
            tp2 = price + risk * TP2_RR

            confidence = 70

            if candle["adx"] >= 25:
                confidence += 5

            if candle["adx"] >= 30:
                confidence += 5

            if candle["rsi"] >= 55:
                confidence += 5

            confidence = min(
                confidence,
                95
            )

            if confidence < MIN_CONFIDENCE:
                return None

            return {
                "signal": "BUY",
                "direction": "BUY",
                "side": "BUY",

                "price": price,
                "entry": price,

                "sl": float(sl),

                "tp1": float(tp1),
                "tp2": float(tp2),

                # Compatibility with old bot
                "tp3": float(
                    price + risk * 2.5
                ),

                "confidence": confidence,

                "duration": "5-30 Minutes",

                "risk_reward": 2.0,

                "reason": (
                    "M15 trend + "
                    "M5 pullback + "
                    "momentum + "
                    "breakout"
                ),

                "exit_plan": (
                    "TP1 → protect position | "
                    "TP2 → final target"
                )
            }

        # ====================================================
        # SELL
        # ====================================================

        if (
            trend_sell
            and
            m5_sell
            and
            pullback_sell
            and
            bearish_candle
            and
            sell_momentum
        ):

            atr_value = float(
                candle["atr"]
            )

            swing_high = float(
                m5.iloc[-10:-1]["high"].max()
            )

            sl = max(
                price +
                atr_value *
                ATR_SL_MULTIPLIER,
                swing_high
            )

            risk = sl - price

            if risk <= 0:
                return None

            tp1 = price - risk * TP1_RR
            tp2 = price - risk * TP2_RR

            confidence = 70

            if candle["adx"] >= 25:
                confidence += 5

            if candle["adx"] >= 30:
                confidence += 5

            if candle["rsi"] <= 45:
                confidence += 5

            confidence = min(
                confidence,
                95
            )

            if confidence < MIN_CONFIDENCE:
                return None

            return {
                "signal": "SELL",
                "direction": "SELL",
                "side": "SELL",

                "price": price,
                "entry": price,

                "sl": float(sl),

                "tp1": float(tp1),
                "tp2": float(tp2),

                "tp3": float(
                    price - risk * 2.5
                ),

                "confidence": confidence,

                "duration": "5-30 Minutes",

                "risk_reward": 2.0,

                "reason": (
                    "M15 trend + "
                    "M5 pullback + "
                    "momentum + "
                    "breakdown"
                ),

                "exit_plan": (
                    "TP1 → protect position | "
                    "TP2 → final target"
                )
            }

        return None

    except Exception as e:

        print(
            f"❌ Strategy V7 error: {e}"
        )

        return None


# ============================================================
# CHECK EXIT
# Compatible with old main.py
# ============================================================

def check_exit(
    trade,
    current_price,
    *args,
    **kwargs
):

    if not trade:
        return None

    try:

        direction = str(
            trade.get(
                "signal",
                trade.get(
                    "direction",
                    ""
                )
            )
        ).upper()

        entry = float(
            trade.get(
                "entry",
                trade.get(
                    "price",
                    0
                )
            )
        )

        sl = float(
            trade.get(
                "sl",
                0
            )
        )

        tp1 = float(
            trade.get(
                "tp1",
                0
            )
        )

        tp2 = float(
            trade.get(
                "tp2",
                0
            )
        )

        price = float(
            current_price
        )

        if direction == "BUY":

            if price <= sl:
                return {
                    "action": "CLOSE",
                    "reason": "SL",
                    "price": price
                }

            if price >= tp2:
                return {
                    "action": "CLOSE",
                    "reason": "TP2",
                    "price": price
                }

            if price >= tp1:
                return {
                    "action": "TP1",
                    "reason": "TP1",
                    "price": price
                }

        elif direction == "SELL":

            if price >= sl:
                return {
                    "action": "CLOSE",
                    "reason": "SL",
                    "price": price
                }

            if price <= tp2:
                return {
                    "action": "CLOSE",
                    "reason": "TP2",
                    "price": price
                }

            if price <= tp1:
                return {
                    "action": "TP1",
                    "reason": "TP1",
                    "price": price
                }

        return None

    except Exception as e:

        print(
            f"❌ Exit check error: {e}"
        )

        return None


# ============================================================
# FORMAT CLOSE SIGNAL
# Compatible with old main.py
# ============================================================

def format_close_signal(
    trade,
    result=None,
    *args,
    **kwargs
):

    if not trade:
        return "❌ No active trade"

    direction = str(
        trade.get(
            "signal",
            trade.get(
                "direction",
                ""
            )
        )
    ).upper()

    entry = trade.get(
        "entry",
        trade.get(
            "price",
            0
        )
    )

    price = 0

    reason = ""

    if isinstance(result, dict):

        price = result.get(
            "price",
            0
        )

        reason = result.get(
            "reason",
            result.get(
                "action",
                ""
            )
        )

    elif result is not None:

        reason = str(result)

    return (
        f"🔔 XAU/USD {direction}\n"
        f"Entry: {float(entry):.2f}\n"
        f"Close: {float(price):.2f}\n"
        f"Reason: {reason}"
    )


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    print(
        "✅ MEHDI GOLD AI PRO V7 strategy loaded"
    )

    print(
        "✅ analyze() available"
    )

    print(
        "✅ check_exit() available"
    )

    print(
        "✅ format_close_signal() available"
    )
