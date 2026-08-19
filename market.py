# -*- coding: utf-8 -*-

"""
MEHDI GOLD AI PRO V6
====================

FREE MARKET DATA ENGINE
XAU/USD only

Source:
    XAUS - free XAU/USD intraday API

No API key required.

Source endpoint:
    https://xaus.com/api/v1/intraday

The API provides XAU/USD spot observations sampled
approximately every 2 minutes.

This module converts those observations into:
    M5
    M15

Compatible with:

    from market import get_data

Examples:

    df5 = get_data("XAU/USD", "5min", 350)
    df15 = get_data("XAU/USD", "15min", 350)
"""

import time
import requests
import pandas as pd


# ============================================================
# CONFIG
# ============================================================

SYMBOL = "XAU/USD"

BASE_URL = "https://xaus.com/api/v1/intraday"

REQUEST_TIMEOUT = 20

# We request 48h because V6 needs at least 220 candles.
# 48h gives plenty of data for both M5 and M15.
HOURS = 48

# Number of candles requested by the V6 engine.
DEFAULT_OUTPUT_SIZE = 350

# Cache the raw 2-minute series.
# This is important to avoid unnecessary requests.
CACHE_SECONDS = 90

_RAW_CACHE = None
_RAW_CACHE_TIME = 0.0


# ============================================================
# SYMBOL
# ============================================================

def _normalize_symbol(symbol):
    """
    Normalize project symbol.
    """

    if not symbol:
        return SYMBOL

    value = str(symbol).strip().upper()

    if value in (
        "XAU/USD",
        "XAUUSD",
        "XAU-USD",
        "XAU",
    ):
        return SYMBOL

    return value


# ============================================================
# FETCH XAUS INTRADAY
# ============================================================

def _fetch_intraday():
    """
    Download free XAU/USD intraday observations.

    No API key is required.
    """

    global _RAW_CACHE
    global _RAW_CACHE_TIME

    now = time.time()

    # --------------------------------------------------------
    # CACHE
    # --------------------------------------------------------

    if (
        _RAW_CACHE is not None
        and now - _RAW_CACHE_TIME < CACHE_SECONDS
    ):
        return _RAW_CACHE.copy()

    params = {
        "symbol": "xau",
        "hours": HOURS,
    }

    try:

        response = requests.get(
            BASE_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
            headers={
                "Accept": "application/json",
                "User-Agent": (
                    "MEHDI-GOLD-AI-PRO-V6"
                ),
            },
        )

    except requests.RequestException as exc:

        print(
            f"❌ XAUS request error: {exc}"
        )

        return None

    # --------------------------------------------------------
    # STATUS
    # --------------------------------------------------------

    if response.status_code == 429:

        print(
            "❌ XAUS HTTP 429 | "
            "Rate limit"
        )

        # If we have old data, use it.
        if _RAW_CACHE is not None:
            print(
                "⚠️ Using cached market data"
            )
            return _RAW_CACHE.copy()

        return None

    if response.status_code != 200:

        print(
            f"❌ XAUS HTTP "
            f"{response.status_code}"
        )

        try:
            print(
                response.text[:500]
            )
        except Exception:
            pass

        if _RAW_CACHE is not None:
            print(
                "⚠️ Using cached market data"
            )
            return _RAW_CACHE.copy()

        return None

    # --------------------------------------------------------
    # JSON
    # --------------------------------------------------------

    try:

        data = response.json()

    except ValueError:

        print(
            "❌ XAUS returned invalid JSON"
        )

        return None

    # --------------------------------------------------------
    # DATA STATE
    # --------------------------------------------------------

    data_state = data.get(
        "data_state",
        {}
    )

    status = data_state.get(
        "status"
    )

    if status == "unavailable":

        print(
            "❌ XAUS data unavailable"
        )

        return None

    if status == "stale":

        age = data_state.get(
            "age_seconds"
        )

        print(
            f"⚠️ XAUS data stale"
            f" | age={age}s"
        )

    # --------------------------------------------------------
    # POINTS
    # --------------------------------------------------------

    points = data.get(
        "points"
    )

    if not points:

        print(
            "❌ XAUS returned "
            "no intraday points"
        )

        return None

    # --------------------------------------------------------
    # CONVERT TO DATAFRAME
    # --------------------------------------------------------

    rows = []

    for point in points:

        if not isinstance(
            point,
            dict
        ):
            continue

        timestamp = (
            point.get("t")
            or point.get("time")
            or point.get("timestamp")
        )

        price = (
            point.get("p")
            or point.get("price")
        )

        if timestamp is None:
            continue

        if price is None:
            continue

        try:

            price = float(price)

        except (
            TypeError,
            ValueError,
        ):

            continue

        try:

            # XAUS uses ISO timestamps.
            dt = pd.to_datetime(
                timestamp,
                utc=True,
            )

        except Exception:

            continue

        rows.append(
            {
                "datetime": dt,
                "price": price,
            }
        )

    if not rows:

        print(
            "❌ XAUS points could "
            "not be parsed"
        )

        return None

    df = pd.DataFrame(
        rows
    )

    # --------------------------------------------------------
    # CLEAN
    # --------------------------------------------------------

    df = df.dropna(
        subset=[
            "datetime",
            "price",
        ]
    )

    df = df.sort_values(
        "datetime"
    )

    df = df[
        ~df["datetime"].duplicated(
            keep="last"
        )
    ]

    df = df.set_index(
        "datetime"
    )

    # Keep numeric
    df["price"] = pd.to_numeric(
        df["price"],
        errors="coerce",
    )

    df = df.dropna(
        subset=["price"]
    )

    if df.empty:

        print(
            "❌ XAUS dataframe empty"
        )

        return None

    # --------------------------------------------------------
    # CACHE
    # --------------------------------------------------------

    _RAW_CACHE = df.copy()
    _RAW_CACHE_TIME = now

    print(
        f"✅ XAUS XAU/USD | "
        f"{len(df)} raw points | "
        f"Last: {df.index[-1]} | "
        f"Price: {df['price'].iloc[-1]}"
    )

    return df


# ============================================================
# BUILD OHLC CANDLES
# ============================================================

def _build_candles(
    raw,
    timeframe,
):
    """
    Convert 2-minute price observations
    into OHLC candles.

    Example:
        5min  -> M5
        15min -> M15
    """

    if raw is None:
        return None

    if raw.empty:
        return None

    if timeframe == "5min":
        rule = "5min"

    elif timeframe == "15min":
        rule = "15min"

    elif timeframe == "30min":
        rule = "30min"

    elif timeframe in (
        "1h",
        "60min",
    ):
        rule = "1h"

    else:

        print(
            f"❌ Unsupported timeframe: "
            f"{timeframe}"
        )

        return None

    # --------------------------------------------------------
    # OHLC
    # --------------------------------------------------------

    ohlc = raw["price"].resample(
        rule,
        label="right",
        closed="right",
    ).ohlc()

    if ohlc is None:
        return None

    if ohlc.empty:
        return None

    # --------------------------------------------------------
    # Volume
    # --------------------------------------------------------
    #
    # Spot feed does not provide exchange
    # volume. V6's VWAP code already
    # handles zero volume by using equal
    # weighting.
    #

    ohlc["volume"] = 0.0

    # --------------------------------------------------------
    # Remove incomplete/empty candles
    # --------------------------------------------------------

    ohlc = ohlc.dropna(
        subset=[
            "open",
            "high",
            "low",
            "close",
        ]
    )

    # --------------------------------------------------------
    # Remove duplicate timestamps
    # --------------------------------------------------------

    ohlc = ohlc[
        ~ohlc.index.duplicated(
            keep="last"
        )
    ]

    ohlc = ohlc.sort_index()

    return ohlc


# ============================================================
# GET CANDLES
# ============================================================

def get_candles(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350,
):
    """
    Main market candle function.
    """

    normalized_symbol = (
        _normalize_symbol(symbol)
    )

    # Only XAU/USD is supported.
    if normalized_symbol != SYMBOL:

        print(
            f"❌ Unsupported symbol: "
            f"{symbol}"
        )

        return None

    # --------------------------------------------------------
    # Validate interval
    # --------------------------------------------------------

    allowed = {
        "5min",
        "5m",
        "15min",
        "15m",
        "30min",
        "30m",
        "1h",
        "60min",
    }

    interval = str(
        interval
    ).strip().lower()

    if interval not in allowed:

        print(
            f"❌ Unsupported interval: "
            f"{interval}"
        )

        return None

    # Normalize
    if interval == "5m":
        interval = "5min"

    elif interval == "15m":
        interval = "15min"

    elif interval == "30m":
        interval = "30min"

    elif interval == "60min":
        interval = "1h"

    # --------------------------------------------------------
    # Get raw data
    # --------------------------------------------------------

    raw = _fetch_intraday()

    if raw is None:

        print(
            f"❌ No raw data | "
            f"{SYMBOL}"
        )

        return None

    # --------------------------------------------------------
    # Build candles
    # --------------------------------------------------------

    df = _build_candles(
        raw,
        interval,
    )

    if df is None or df.empty:

        print(
            f"❌ No candles | "
            f"{SYMBOL} | "
            f"{interval}"
        )

        return None

    # --------------------------------------------------------
    # Output size
    # --------------------------------------------------------

    try:

        outputsize = int(
            outputsize
        )

    except (
        TypeError,
        ValueError,
    ):

        outputsize = (
            DEFAULT_OUTPUT_SIZE
        )

    if outputsize > 0:

        df = df.iloc[
            -outputsize:
        ].copy()

    # --------------------------------------------------------
    # Log
    # --------------------------------------------------------

    last_time = df.index[-1]

    last_close = float(
        df["close"].iloc[-1]
    )

    print(
        f"✅ XAUS XAU/USD | "
        f"{interval} | "
        f"{len(df)} candles | "
        f"Last: {last_time} | "
        f"Close: {last_close:.2f}"
    )

    return df


# ============================================================
# REQUIRED BY MAIN.PY
# ============================================================

def get_data(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350,
):
    """
    Compatibility function.

    main.py can continue using:

        from market import get_data
    """

    return get_candles(
        symbol=symbol,
        interval=interval,
        outputsize=outputsize,
    )


# ============================================================
# ALIASES
# ============================================================

def get_market_data(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350,
):

    return get_data(
        symbol,
        interval,
        outputsize,
    )


def get_price(
    symbol=SYMBOL,
):

    df = get_data(
        symbol,
        "5min",
        10,
    )

    if df is None:
        return None

    if df.empty:
        return None

    return float(
        df["close"].iloc[-1]
    )


# ============================================================
# CACHE
# ============================================================

def clear_cache():

    global _RAW_CACHE
    global _RAW_CACHE_TIME

    _RAW_CACHE = None
    _RAW_CACHE_TIME = 0.0

    print(
        "🧹 XAUS market cache cleared"
    )


# ============================================================
# TEST
# ============================================================

def test_market():

    print(
        "=" * 60
    )

    print(
        "MEHDI GOLD AI PRO V6"
    )

    print(
        "FREE XAUS MARKET TEST"
    )

    print(
        "=" * 60
    )

    # --------------------------------------------------------
    # M5
    # --------------------------------------------------------

    print(
        "\n📊 Testing M5..."
    )

    df5 = get_data(
        "XAU/USD",
        "5min",
        350,
    )

    if (
        df5 is None
        or df5.empty
    ):

        print(
            "❌ M5 FAILED"
        )

    else:

        print(
            f"✅ M5 OK | "
            f"{len(df5)} candles"
        )

        print(
            df5.tail(3)
        )

    # --------------------------------------------------------
    # M15
    # --------------------------------------------------------

    print(
        "\n📊 Testing M15..."
    )

    df15 = get_data(
        "XAU/USD",
        "15min",
        350,
    )

    if (
        df15 is None
        or df15.empty
    ):

        print(
            "❌ M15 FAILED"
        )

    else:

        print(
            f"✅ M15 OK | "
            f"{len(df15)} candles"
        )

        print(
            df15.tail(3)
        )

    # --------------------------------------------------------
    # Final
    # --------------------------------------------------------

    print(
        "\n" + "=" * 60
    )

    if (
        df5 is not None
        and not df5.empty
        and df15 is not None
        and not df15.empty
    ):

        print(
            "✅ MARKET TEST PASSED"
        )

        return True

    print(
        "❌ MARKET TEST FAILED"
    )

    return False


# ============================================================
# DIRECT RUN
# ============================================================

if __name__ == "__main__":

    test_market()
