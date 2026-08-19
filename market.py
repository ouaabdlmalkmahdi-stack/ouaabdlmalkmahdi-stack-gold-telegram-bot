```python
# -*- coding: utf-8 -*-
"""
MEHDI GOLD AI PRO V6 - QUALITY GOLD ENGINE

XAU/USD only
M5 entry + M15 confirmation

FEATURES
--------
- 24/24 trading
- Maximum 10 new trades per Casablanca calendar day
- Duplicate-signal protection
- M5/M15 trend alignment
- Liquidity sweep + displacement
- VWAP
- MACD + RSI momentum
- ADX + ATR volatility filter
- TP1 / TP2 / TP3
- TP1 -> BreakEven
- TP2 -> Close70
- TP3 -> Close100
- Time exit
- M15 trend-reversal exit
- Win-rate statistics
- Daily statistics
- Existing main.py / Telegram interface preserved

IMPORTANT
---------
The 70% win-rate figure is a TARGET for backtesting,
not a guaranteed live result.
"""

import math
import pandas as pd

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from indicators import ema, rsi, macd, atr, adx

from config import (
    EMA_FAST,
    EMA_MEDIUM,
    EMA_SLOW,
    RSI_PERIOD,
    ATR_PERIOD,
    ADX_MIN,
    SL_POINTS,
    TP1_POINTS,
    TP2_POINTS,
    TP3_POINTS,
    SYMBOL_CONFIG,
    MAX_TRADE_MINUTES,
    CLOSE_ON_TREND_REVERSAL,
)


SYMBOL = "XAU/USD"

# ============================================================
# V6 SETTINGS
# ============================================================

MAX_TRADES_PER_DAY = 10

# Minimum score for a signal.
# We use two levels so the engine can operate 24/24.
DAY_SCORE_MIN = 80
NIGHT_SCORE_MIN = 85

# Minimum time between new signals.
# This prevents several entries from the same market impulse.
MIN_SIGNAL_GAP_MINUTES = 15

# Prevent same-direction repeated signals.
DUPLICATE_PRICE_DISTANCE = 0.35

# How many historical signals must be remembered.
SIGNAL_MEMORY_SIZE = 100

# Statistics target only - NOT a guaranteed result.
TARGET_WIN_RATE = 70.0

CASABLANCA_TZ = ZoneInfo("Africa/Casablanca")


# ============================================================
# INTERNAL STATE
# ============================================================

_STATE = {
    "day": None,
    "trades_today": 0,
    "wins": 0,
    "losses": 0,
    "time_exits": 0,
    "reversals": 0,
    "tp1_hits": 0,
    "tp2_hits": 0,
    "tp3_hits": 0,
    "total_closed": 0,
    "gross_profit": 0.0,
    "gross_loss": 0.0,
    "last_signal_time": None,
    "last_signal_direction": None,
    "last_signal_price": None,
    "signal_memory": [],
}


# ============================================================
# SYMBOL CONFIG
# ============================================================

def get_symbol_config(symbol):
    cfg = SYMBOL_CONFIG.get(symbol, {})

    return (
        cfg.get("sl_points", SL_POINTS),
        cfg.get("tp1_points", TP1_POINTS),
        cfg.get("tp2_points", TP2_POINTS),
        cfg.get("tp3_points", TP3_POINTS),
    )


# ============================================================
# TIME
# ============================================================

def _now_casablanca():
    return datetime.now(timezone.utc).astimezone(CASABLANCA_TZ)


def _casablanca_hour():
    now = _now_casablanca()
    return now.hour + (now.minute / 60.0)


def _today_key():
    return _now_casablanca().date().isoformat()


def _reset_daily_state_if_needed():
    today = _today_key()

    if _STATE["day"] != today:
        _STATE["day"] = today
        _STATE["trades_today"] = 0

        # Keep lifetime statistics.
        # Only daily trade counter resets.
        print(
            f"🔄 V6 daily counter reset | "
            f"Casablanca={today}"
        )


# ============================================================
# 24/24 TRADING
# ============================================================

def trading_session_open():
    """
    V6 trades 24/24.

    Kept as a function so main.py does not need modification.
    """
    return True


def session_threshold():
    """
    Day:
        06:00 -> 19:59 : score >= 80

    Night:
        20:00 -> 05:59 : score >= 85

    There is NO trading-time shutdown.
    """

    hour = _casablanca_hour()

    if 6.0 <= hour < 20.0:
        return DAY_SCORE_MIN

    return NIGHT_SCORE_MIN


# ============================================================
# DAILY LIMIT
# ============================================================

def daily_limit_reached():
    _reset_daily_state_if_needed()

    return _STATE["trades_today"] >= MAX_TRADES_PER_DAY


def trades_remaining_today():
    _reset_daily_state_if_needed()

    return max(
        0,
        MAX_TRADES_PER_DAY - _STATE["trades_today"]
    )


# ============================================================
# INDICATORS
# ============================================================

def calculate_indicators(df):

    x = df.copy()

    # Ensure numeric OHLC
    for col in ("open", "high", "low", "close"):
        x[col] = pd.to_numeric(
            x[col],
            errors="coerce"
        )

    x["EMA20"] = ema(
        x["close"],
        EMA_FAST
    )

    x["EMA50"] = ema(
        x["close"],
        EMA_MEDIUM
    )

    x["EMA200"] = ema(
        x["close"],
        EMA_SLOW
    )

    x["RSI"] = rsi(
        x["close"],
        RSI_PERIOD
    )

    (
        x["MACD"],
        x["MACD_SIGNAL"],
        x["MACD_HIST"]
    ) = macd(x["close"])

    x["ATR"] = atr(
        x,
        ATR_PERIOD
    )

    x["ADX"] = adx(x)

    # --------------------------------------------------------
    # VWAP
    # --------------------------------------------------------

    if "volume" not in x.columns:

        vol = pd.Series(
            1.0,
            index=x.index
        )

    else:

        vol = pd.to_numeric(
            x["volume"],
            errors="coerce"
        ).fillna(0.0)

        if float(vol.sum()) <= 0:
            vol = pd.Series(
                1.0,
                index=x.index
            )

    typical = (
        x["high"]
        + x["low"]
        + x["close"]
    ) / 3.0

    idx = pd.to_datetime(
        x.index,
        errors="coerce"
    )

    if isinstance(idx, pd.DatetimeIndex):

        if idx.tz is not None:
            day = idx.tz_convert(
                CASABLANCA_TZ
            ).normalize()
        else:
            day = idx.normalize()

    else:
        day = pd.Series(
            [None] * len(x),
            index=x.index
        )

    pv = typical * vol

    x["VWAP"] = (
        pv.groupby(day).cumsum()
        /
        vol.groupby(day).cumsum()
    )

    # --------------------------------------------------------
    # Liquidity levels
    # --------------------------------------------------------

    x["swing_high"] = (
        x["high"]
        .shift(1)
        .rolling(10)
        .max()
    )

    x["swing_low"] = (
        x["low"]
        .shift(1)
        .rolling(10)
        .min()
    )

    return x


# ============================================================
# MARKET FILTER
# ============================================================

def market_ok(atr_value, adx_value):

    return (
        pd.notna(atr_value)
        and pd.notna(adx_value)
        and float(atr_value) > 0
        and float(adx_value) >= ADX_MIN
    )


# ============================================================
# TREND ALIGNMENT
# ============================================================

def _trend_alignment(df5, df15, direction):

    c5 = df5.iloc[-1]
    c15 = df15.iloc[-1]

    if direction == "BUY":

        return (
            c5["EMA20"] > c5["EMA50"]
            > c5["EMA200"]

            and

            c15["EMA20"] > c15["EMA50"]

            and

            c15["close"] > c15["EMA200"]
        )

    return (
        c5["EMA20"] < c5["EMA50"]
        < c5["EMA200"]

        and

        c15["EMA20"] < c15["EMA50"]

        and

        c15["close"] < c15["EMA200"]
    )


# ============================================================
# LIQUIDITY SWEEP + DISPLACEMENT
# ============================================================

def _structure_setup(df5, direction):

    if len(df5) < 15:
        return False

    c = df5.iloc[-1]
    prev = df5.iloc[-2]

    recent = df5.iloc[-11:-1]

    prior_low = float(
        recent["low"].min()
    )

    prior_high = float(
        recent["high"].max()
    )

    # BUY
    if direction == "BUY":

        sweep = (
            float(prev["low"])
            < prior_low
        )

        displacement = (
            float(c["close"])
            > float(prev["high"])

            and

            float(c["close"])
            > float(c["open"])
        )

        return sweep and displacement

    # SELL
    sweep = (
        float(prev["high"])
        > prior_high
    )

    displacement = (
        float(c["close"])
        < float(prev["low"])

        and

        float(c["close"])
        < float(c["open"])
    )

    return sweep and displacement


# ============================================================
# MOMENTUM
# ============================================================

def _momentum_ok(c, direction):

    if direction == "BUY":

        return (
            c["MACD"] > c["MACD_SIGNAL"]
            and
            c["RSI"] >= 50
        )

    return (
        c["MACD"] < c["MACD_SIGNAL"]
        and
        c["RSI"] <= 50
    )


# ============================================================
# SCORE
# ============================================================

def _score_setup(df5, df15, direction):

    c = df5.iloc[-1]

    score = 0
    reasons = []

    # --------------------------------------------------------
    # HTF trend
    # --------------------------------------------------------

    if _trend_alignment(
        df5,
        df15,
        direction
    ):

        score += 25
        reasons.append("HTF")

    # --------------------------------------------------------
    # Liquidity sweep
    # --------------------------------------------------------

    if _structure_setup(
        df5,
        direction
    ):

        score += 25
        reasons.append("SWEEP")

    # --------------------------------------------------------
    # VWAP
    # --------------------------------------------------------

    vwap = c.get("VWAP")

    if pd.notna(vwap):

        if (
            direction == "BUY"
            and c["close"] > vwap
        ):

            score += 15
            reasons.append("VWAP")

        elif (
            direction == "SELL"
            and c["close"] < vwap
        ):

            score += 15
            reasons.append("VWAP")

    # --------------------------------------------------------
    # MACD + RSI
    # --------------------------------------------------------

    if _momentum_ok(
        c,
        direction
    ):

        score += 15
        reasons.append("MOM")

    # --------------------------------------------------------
    # ADX
    # --------------------------------------------------------

    if (
        pd.notna(c["ADX"])
        and
        float(c["ADX"])
        >= max(ADX_MIN, 25)
    ):

        score += 10
        reasons.append("ADX")

    # --------------------------------------------------------
    # Candle displacement
    # --------------------------------------------------------

    body = abs(
        float(c["close"])
        -
        float(c["open"])
    )

    atr_v = (
        float(c["ATR"])
        if pd.notna(c["ATR"])
        else 0.0
    )

    if (
        atr_v > 0
        and
        body >= 0.30 * atr_v
    ):

        score += 10
        reasons.append("BODY")

    return min(score, 100), reasons


# ============================================================
# DIAGNOSTICS
# ============================================================

def _diagnostic_line(
    direction,
    score,
    reasons,
    df5
):

    c = df5.iloc[-1]

    tags = (
        ",".join(reasons)
        if reasons
        else "NONE"
    )

    momentum = _momentum_ok(
        c,
        direction
    )

    rsi_value = (
        float(c["RSI"])
        if pd.notna(c["RSI"])
        else 0.0
    )

    adx_value = (
        float(c["ADX"])
        if pd.notna(c["ADX"])
        else 0.0
    )

    return (
        f"{direction}={score}"
        f" [{tags}]"
        f" MOM={'Y' if momentum else 'N'}"
        f" RSI={rsi_value:.1f}"
        f" ADX={adx_value:.1f}"
    )


# ============================================================
# DUPLICATE PROTECTION
# ============================================================

def _same_signal_recent(
    direction,
    price
):

    now = _now_casablanca()

    # --------------------------------------------------------
    # Current signal memory
    # --------------------------------------------------------

    for item in _STATE["signal_memory"]:

        try:

            if item["direction"] != direction:
                continue

            old_price = float(
                item["price"]
            )

            old_time = item["time"]

            age = (
                now - old_time
            ).total_seconds() / 60.0

            if (
                age <= MIN_SIGNAL_GAP_MINUTES
                and
                abs(price - old_price)
                <= DUPLICATE_PRICE_DISTANCE
            ):

                return True

        except Exception:
            continue

    # --------------------------------------------------------
    # Last signal protection
    # --------------------------------------------------------

    last_time = (
        _STATE["last_signal_time"]
    )

    if last_time is not None:

        age = (
            now - last_time
        ).total_seconds() / 60.0

        if age < MIN_SIGNAL_GAP_MINUTES:

            if (
                _STATE["last_signal_direction"]
                == direction
            ):

                old_price = float(
                    _STATE["last_signal_price"]
                )

                if (
                    abs(price - old_price)
                    <= DUPLICATE_PRICE_DISTANCE
                ):

                    return True

    return False


def _remember_signal(
    direction,
    price
):

    now = _now_casablanca()

    _STATE["last_signal_time"] = now
    _STATE["last_signal_direction"] = direction
    _STATE["last_signal_price"] = price

    _STATE["signal_memory"].append(
        {
            "time": now,
            "direction": direction,
            "price": price,
        }
    )

    if (
        len(_STATE["signal_memory"])
        > SIGNAL_MEMORY_SIZE
    ):

        _STATE["signal_memory"] = (
            _STATE["signal_memory"][
                -SIGNAL_MEMORY_SIZE:
            ]
        )


# ============================================================
# REGISTER NEW TRADE
# ============================================================

def register_new_trade():
    """
    Call this after main.py successfully sends/opens a signal.

    analyze() itself does NOT increment the daily counter,
    because repeated scans of the same candle must not consume
    the 10-trade allowance.
    """

    _reset_daily_state_if_needed()

    if daily_limit_reached():
        return False

    _STATE["trades_today"] += 1

    return True


# ============================================================
# MAIN ANALYSIS
# ============================================================

def analyze(
    df5,
    df15,
    symbol="XAU/USD"
):

    if (
        symbol != SYMBOL
        or df5 is None
        or df15 is None
    ):

        return None

    if (
        len(df5) < 220
        or len(df15) < 220
    ):

        return None

    _reset_daily_state_if_needed()

    # --------------------------------------------------------
    # 10 trades/day
    # --------------------------------------------------------

    if daily_limit_reached():

        print(
            "🛑 V6 | DAILY LIMIT | "
            f"{MAX_TRADES_PER_DAY} trades"
        )

        return None

    d5 = calculate_indicators(df5)
    d15 = calculate_indicators(df15)

    c = d5.iloc[-1]

    if not market_ok(
        c["ATR"],
        c["ADX"]
    ):

        return None

    threshold = session_threshold()

    candidates = []
    diagnostics = []

    # --------------------------------------------------------
    # Evaluate BUY + SELL
    # --------------------------------------------------------

    for direction in (
        "BUY",
        "SELL"
    ):

        score, reasons = _score_setup(
            d5,
            d15,
            direction
        )

        diagnostics.append(
            _diagnostic_line(
                direction,
                score,
                reasons,
                d5
            )
        )

        momentum = _momentum_ok(
            c,
            direction
        )

        if (
            momentum
            and
            score >= threshold
        ):

            candidates.append(
                (
                    score,
                    direction,
                    reasons
                )
            )

    # --------------------------------------------------------
    # No signal
    # --------------------------------------------------------

    if not candidates:

        print(
            "🔎 XAU/USD | No Signal | "
            +
            " | ".join(diagnostics)
            +
            f" | Threshold={threshold}"
        )

        return None

    # --------------------------------------------------------
    # Best signal
    # --------------------------------------------------------

    confidence, direction, reasons = max(
        candidates,
        key=lambda z: z[0]
    )

    price = float(
        c["close"]
    )

    # --------------------------------------------------------
    # Duplicate protection
    # --------------------------------------------------------

    if _same_signal_recent(
        direction,
        price
    ):

        print(
            f"♻️ V6 | Duplicate blocked | "
            f"{direction} | {price}"
        )

        return None

    # --------------------------------------------------------
    # Price levels
    # --------------------------------------------------------

    sl, tp1, tp2, tp3 = (
        get_symbol_config(symbol)
    )

    decimals = (
        2
        if price > 100
        else 5
    )

    # --------------------------------------------------------
    # BUY
    # --------------------------------------------------------

    if direction == "BUY":

        signal = {
            "signal": "BUY",
            "price": round(
                price,
                decimals
            ),
            "entry_price": round(
                price,
                decimals
            ),
            "sl": round(
                price - sl,
                decimals
            ),
            "tp1": round(
                price + tp1,
                decimals
            ),
            "tp2": round(
                price + tp2,
                decimals
            ),
            "tp3": round(
                price + tp3,
                decimals
            ),
            "confidence": f"{confidence}%",
            "score": confidence,
            "duration": "5-30 Minutes",
            "reasons": reasons,
            "exit_plan": {
                "tp1": "BreakEven",
                "tp2": "Close70",
                "tp3": "Close100",
            },
        }

    # --------------------------------------------------------
    # SELL
    # --------------------------------------------------------

    else:

        signal = {
            "signal": "SELL",
            "price": round(
                price,
                decimals
            ),
            "entry_price": round(
                price,
                decimals
            ),
            "sl": round(
                price + sl,
                decimals
            ),
            "tp1": round(
                price - tp1,
                decimals
            ),
            "tp2": round(
                price - tp2,
                decimals
            ),
            "tp3": round(
                price - tp3,
                decimals
            ),
            "confidence": f"{confidence}%",
            "score": confidence,
            "duration": "5-30 Minutes",
            "reasons": reasons,
            "exit_plan": {
                "tp1": "BreakEven",
                "tp2": "Close70",
                "tp3": "Close100",
            },
        }

    # --------------------------------------------------------
    # Remember signal
    # --------------------------------------------------------

    _remember_signal(
        direction,
        price
    )

    print(
        f"🚨 V6 SIGNAL | "
        f"{direction} | "
        f"Score={confidence} | "
        f"Price={price} | "
        f"Reasons={','.join(reasons)} | "
        f"Remaining="
        f"{trades_remaining_today()}"
    )

    return signal


# ============================================================
# EXIT ENGINE
# ============================================================

def check_exit(
    df5,
    df15,
    trade
):

    if (
        trade is None
        or df5 is None
    ):

        return None

    price = float(
        df5["close"].iloc[-1]
    )

    high = float(
        df5["high"].iloc[-1]
    )

    low = float(
        df5["low"].iloc[-1]
    )

    direction = trade["signal"]

    entry = float(
        trade["entry_price"]
    )

    # --------------------------------------------------------
    # Elapsed time
    # --------------------------------------------------------

    try:

        entry_time = trade.get(
            "entry_time"
        )

        if isinstance(
            entry_time,
            str
        ):

            entry_time = datetime.fromisoformat(
                entry_time.replace(
                    "Z",
                    "+00:00"
                )
            )

        if entry_time is not None:

            if entry_time.tzinfo:

                now = datetime.now(
                    entry_time.tzinfo
                )

            else:

                now = datetime.now()

            elapsed = (
                now - entry_time
            ).total_seconds() / 60.0

        else:

            elapsed = 0

    except Exception:

        elapsed = 0

    # --------------------------------------------------------
    # SL
    # --------------------------------------------------------

    if direction == "BUY":

        if low <= float(trade["sl"]):

            return _close(
                trade,
                price,
                "SL_HIT",
                "وقف الخسارة",
                elapsed,
                "LOSS"
            )

    else:

        if high >= float(trade["sl"]):

            return _close(
                trade,
                price,
                "SL_HIT",
                "وقف الخسارة",
                elapsed,
                "LOSS"
            )

    # --------------------------------------------------------
    # TP3
    # --------------------------------------------------------

    if not trade.get(
        "tp3_hit"
    ):

        if direction == "BUY":

            if high >= float(
                trade["tp3"]
            ):

                return _close(
                    trade,
                    price,
                    "TP3_HIT",
                    "TP3 تحقق",
                    elapsed,
                    "WIN",
                    "TP3"
                )

        else:

            if low <= float(
                trade["tp3"]
            ):

                return _close(
                    trade,
                    price,
                    "TP3_HIT",
                    "TP3 تحقق",
                    elapsed,
                    "WIN",
                    "TP3"
                )

    # --------------------------------------------------------
    # TIME EXIT
    # --------------------------------------------------------

    if elapsed >= MAX_TRADE_MINUTES:

        result = (
            "WIN"
            if (
                (
                    direction == "BUY"
                    and price > entry
                )
                or
                (
                    direction == "SELL"
                    and price < entry
                )
            )
            else
            "LOSS"
        )

        return _close(
            trade,
            price,
            "TIME_EXIT",
            (
                f"الحد الزمني "
                f"{MAX_TRADE_MINUTES} دقيقة"
            ),
            elapsed,
            result
        )

    # --------------------------------------------------------
    # TREND REVERSAL
    # --------------------------------------------------------

    if (
        CLOSE_ON_TREND_REVERSAL
        and
        df15 is not None
    ):

        d15 = calculate_indicators(
            df15
        )

        c15 = d15.iloc[-1]

        if (
            direction == "BUY"
            and
            c15["EMA20"]
            <
            c15["EMA50"]
        ):

            return _close(
                trade,
                price,
                "REVERSAL",
                "انعكاس M15",
                elapsed,
                "REVERSAL"
            )

        if (
            direction == "SELL"
            and
            c15["EMA20"]
            >
            c15["EMA50"]
        ):

            return _close(
                trade,
                price,
                "REVERSAL",
                "انعكاس M15",
                elapsed,
                "REVERSAL"
            )

    return None


# ============================================================
# CLOSE
# ============================================================

def _close(
    trade,
    price,
    exit_type,
    reason,
    elapsed,
    result,
    tp_level=None
):

    entry = float(
        trade["entry_price"]
    )

    direction = trade["signal"]

    pnl = (
        price - entry
        if direction == "BUY"
        else
        entry - price
    )

    data = {
        "exit_type": exit_type,
        "exit_price": round(
            price,
            5
        ),
        "entry_price": entry,
        "signal": direction,
        "pnl_points": round(
            pnl,
            5
        ),
        "reason": reason,
        "elapsed_minutes": round(
            elapsed,
            1
        ),
        "result": result,
        "tp_level": tp_level,
    }

    # Update statistics
    register_closed_trade(
        data
    )

    return data


# ============================================================
# STATISTICS
# ============================================================

def register_closed_trade(data):

    if not data:
        return

    result = data.get(
        "result"
    )

    pnl = float(
        data.get(
            "pnl_points",
            0
        )
    )

    _STATE["total_closed"] += 1

    if result == "WIN":

        _STATE["wins"] += 1
        _STATE["gross_profit"] += max(
            pnl,
            0
        )

    elif result == "LOSS":

        _STATE["losses"] += 1
        _STATE["gross_loss"] += abs(
            min(pnl, 0)
        )

    elif result == "TIME_EXIT":

        _STATE["time_exits"] += 1

    elif result == "REVERSAL":

        _STATE["reversals"] += 1

        if pnl > 0:
            _STATE["wins"] += 1
            _STATE["gross_profit"] += pnl

        elif pnl < 0:
            _STATE["losses"] += 1
            _STATE["gross_loss"] += abs(pnl)

    tp_level = data.get(
        "tp_level"
    )

    if tp_level == "TP1":
        _STATE["tp1_hits"] += 1

    elif tp_level == "TP2":
        _STATE["tp2_hits"] += 1

    elif tp_level == "TP3":
        _STATE["tp3_hits"] += 1


def get_statistics():

    total = (
        _STATE["wins"]
        +
        _STATE["losses"]
    )

    if total > 0:

        win_rate = (
            _STATE["wins"]
            /
            total
            *
            100.0
        )

    else:

        win_rate = 0.0

    if (
        _STATE["gross_loss"]
        > 0
    ):

        profit_factor = (
            _STATE["gross_profit"]
            /
            _STATE["gross_loss"]
        )

    else:

        profit_factor = (
            math.inf
            if _STATE["gross_profit"] > 0
            else 0.0
        )

    return {
        "date": _today_key(),
        "trades_today": _STATE[
            "trades_today"
        ],
        "remaining_today": (
            trades_remaining_today()
        ),
        "max_trades_per_day": (
            MAX_TRADES_PER_DAY
        ),
        "total_closed": _STATE[
            "total_closed"
        ],
        "wins": _STATE[
            "wins"
        ],
        "losses": _STATE[
            "losses"
        ],
        "time_exits": _STATE[
            "time_exits"
        ],
        "reversals": _STATE[
            "reversals"
        ],
        "tp1_hits": _STATE[
            "tp1_hits"
        ],
        "tp2_hits": _STATE[
            "tp2_hits"
        ],
        "tp3_hits": _STATE[
            "tp3_hits"
        ],
        "win_rate": round(
            win_rate,
            2
        ),
        "target_win_rate": (
            TARGET_WIN_RATE
        ),
        "profit_factor": (
            round(
                profit_factor,
                2
            )
            if math.isfinite(
                profit_factor
            )
            else None
        ),
        "gross_profit_points": round(
            _STATE[
                "gross_profit"
            ],
            5
        ),
        "gross_loss_points": round(
            _STATE[
                "gross_loss"
            ],
            5
        ),
    }


def format_statistics():

    s = get_statistics()

    pf = s["profit_factor"]

    pf_text = (
        "∞"
        if pf is None
        else
        f"{pf:.2f}"
    )

    return (
        "📊 <b>MEHDI GOLD AI PRO V6</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📅 التاريخ: {s['date']}\n"
        f"📈 صفقات اليوم: "
        f"{s['trades_today']}/"
        f"{s['max_trades_per_day']}\n"
        f"🎯 المتبقي: "
        f"{s['remaining_today']}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"✅ Wins: {s['wins']}\n"
        f"❌ Losses: {s['losses']}\n"
        f"📊 Win Rate: "
        f"{s['win_rate']:.2f}%\n"
        f"🎯 Target: "
        f"{s['target_win_rate']:.0f}%\n"
        f"💰 Profit Factor: {pf_text}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🎯 TP1: {s['tp1_hits']}\n"
        f"🎯 TP2: {s['tp2_hits']}\n"
        f"🎯 TP3: {s['tp3_hits']}\n"
        f"⏱ Time Exit: {s['time_exits']}\n"
        f"🔄 Reversal: {s['reversals']}"
    )


# ============================================================
# TELEGRAM CLOSE MESSAGE
# ============================================================

def format_close_signal(
    data,
    *args,
    **kwargs
):

    if not data:
        return None

    pnl = float(
        data["pnl_points"]
    )

    # --------------------------------------------------------
    # IMPORTANT:
    # Keep the existing project conversion.
    # If your broker uses a different contract/lot value,
    # change these two constants in your config.
    # --------------------------------------------------------

    USD_PER_POINT_PER_LOT = 1.0

    usd = (
        pnl
        *
        USD_PER_POINT_PER_LOT
    )

    mad = usd * 10

    emoji = (
        "✅"
        if pnl >= 0
        else
        "❌"
    )

    level = ""

    if data.get(
        "tp_level"
    ):

        level = (
            f"\n🎯 <b>"
            f"{data['tp_level']}"
            f"</b>"
        )

    stats = get_statistics()

    return (
        f"{emoji} "
        f"<b>XAU/USD | إغلاق الصفقة</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"📊 {data['signal']}\n"
        f"💵 الدخول: "
        f"{data['entry_price']}\n"
        f"💸 الإغلاق: "
        f"{data['exit_price']}\n"
        f"📝 {data['reason']}"
        f"{level}\n"
        f"⏱ "
        f"{data['elapsed_minutes']:.0f} دقيقة\n"
        f"━━━━━━━━━━━━━━\n"
        f"💰 {usd:+.2f}$ | "
        f"🇲🇦 {mad:+.0f} DH\n"
        f"📊 Win Rate: "
        f"{stats['win_rate']:.1f}%"
    )


# ============================================================
# OPTIONAL HELPERS FOR MAIN.PY / TELEGRAM
# ============================================================

def get_daily_status():

    _reset_daily_state_if_needed()

    return {
        "trades_today": _STATE[
            "trades_today"
        ],
        "max_trades": MAX_TRADES_PER_DAY,
        "remaining": trades_remaining_today(),
        "win_rate": get_statistics()[
            "win_rate"
        ],
    }


def reset_daily_counter():

    _STATE["trades_today"] = 0

    print(
        "🔄 V6 daily trade counter "
        "manually reset"
    )


def reset_all_statistics():

    _STATE["wins"] = 0
    _STATE["losses"] = 0
    _STATE["time_exits"] = 0
    _STATE["reversals"] = 0
    _STATE["tp1_hits"] = 0
    _STATE["tp2_hits"] = 0
    _STATE["tp3_hits"] = 0
    _STATE["total_closed"] = 0
    _STATE["gross_profit"] = 0.0
    _STATE["gross_loss"] = 0.0

    print(
        "🧹 V6 statistics reset"
    )
```
