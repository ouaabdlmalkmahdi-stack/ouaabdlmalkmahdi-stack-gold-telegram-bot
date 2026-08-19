# -*- coding: utf-8 -*-

"""
MEHDI GOLD AI PRO V6
Market Data Engine

XAU/USD
M5 + M15
Compatible with:

    from market import get_data

Uses Twelve Data / LSE-compatible symbol handling.
"""

import os
import time
import requests
import pandas as pd


# ============================================================
# CONFIG
# ============================================================

API_KEY = (
    os.getenv("TWELVE_DATA_API_KEY")
    or os.getenv("API_KEY")
    or ""
).strip()

SYMBOL = "XAU/USD"

BASE_URL = "https://api.twelvedata.com/time_series"

REQUEST_TIMEOUT = 20

OUTPUT_SIZE_M5 = 350
OUTPUT_SIZE_M15 = 350


# ============================================================
# INTERNAL CACHE
# ============================================================

_CACHE = {}

CACHE_SECONDS = {
    "5min": 45,
    "15min": 120,
}


# ============================================================
# SYMBOL HELPERS
# ============================================================

def _symbol_variants(symbol):
    """
    Different providers may use different XAU/USD notation.
    """

    symbol = symbol.strip()

    variants = [
        symbol,
        symbol.replace("/", ""),
        "XAU/USD",
        "XAUUSD",
    ]

    # Remove duplicates while preserving order
    result = []

    for item in variants:
        if item not in result:
            result.append(item)

    return result


# ============================================================
# API REQUEST
# ============================================================

def _request_data(
    symbol,
    interval,
    outputsize
):

    if not API_KEY:

        print(
            "❌ Market API key missing"
        )

        return None

    params = {
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "apikey": API_KEY,
        "format": "JSON",
        "timezone": "UTC",
    }

    try:

        response = requests.get(
            BASE_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException as exc:

        print(
            f"❌ Market request error: {exc}"
        )

        return None

    if response.status_code != 200:

        print(
            f"❌ Market HTTP "
            f"{response.status_code}"
        )

        return None

    try:

        data = response.json()

    except ValueError:

        print(
            "❌ Market returned invalid JSON"
        )

        return None

    if isinstance(data, dict):

        if data.get("status") == "error":

            message = data.get(
                "message",
                "Unknown API error"
            )

            print(
                f"❌ Market API: {message}"
            )

            return None

        values = data.get(
            "values"
        )

    else:

        values = None

    if not values:

        return None

    return values


# ============================================================
# DATAFRAME CONVERTER
# ============================================================

def _to_dataframe(values):

    df = pd.DataFrame(values)

    if df.empty:
        return None

    # --------------------------------------------------------
    # Time
    # --------------------------------------------------------

    if "datetime" in df.columns:

        df["datetime"] = pd.to_datetime(
            df["datetime"],
            errors="coerce",
            utc=True,
        )

        df = df.dropna(
            subset=["datetime"]
        )

        df = df.set_index(
            "datetime"
        )

    # --------------------------------------------------------
    # OHLC
    # --------------------------------------------------------

    for col in (
        "open",
        "high",
        "low",
        "close",
    ):

        if col in df.columns:

            df[col] = pd.to_numeric(
                df[col],
                errors="coerce",
            )

    # --------------------------------------------------------
    # Volume
    # --------------------------------------------------------

    if "volume" in df.columns:

        df["volume"] = pd.to_numeric(
            df["volume"],
            errors="coerce",
        ).fillna(0.0)

    else:

        # Gold feeds sometimes have
        # no usable volume.
        df["volume"] = 0.0

    # --------------------------------------------------------
    # Remove invalid candles
    # --------------------------------------------------------

    required = [
        "open",
        "high",
        "low",
        "close",
    ]

    for col in required:

        if col not in df.columns:

            print(
                f"❌ Missing column: {col}"
            )

            return None

    df = df.dropna(
        subset=required
    )

    # API normally returns newest first.
    df = df.sort_index()

    # Remove duplicate timestamps.
    df = df[
        ~df.index.duplicated(
            keep="last"
        )
    ]

    return df


# ============================================================
# GET CANDLES
# ============================================================

def get_candles(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350,
):

    cache_key = (
        f"{symbol}|"
        f"{interval}|"
        f"{outputsize}"
    )

    now = time.time()

    cached = _CACHE.get(
        cache_key
    )

    if cached:

        cached_time, cached_df = cached

        ttl = CACHE_SECONDS.get(
            interval,
            60
        )

        if (
            now - cached_time
            < ttl
        ):

            return cached_df.copy()

    # --------------------------------------------------------
    # Try supported symbol variants
    # --------------------------------------------------------

    values = None
    used_symbol = None

    for candidate in _symbol_variants(
        symbol
    ):

        values = _request_data(
            candidate,
            interval,
            outputsize,
        )

        if values:

            used_symbol = candidate

            break

    if not values:

        print(
            f"❌ No data | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    df = _to_dataframe(
        values
    )

    if df is None or df.empty:

        print(
            f"❌ Empty dataframe | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    # --------------------------------------------------------
    # Cache
    # --------------------------------------------------------

    _CACHE[
        cache_key
    ] = (
        now,
        df.copy()
    )

    # --------------------------------------------------------
    # Log
    # --------------------------------------------------------

    last_time = df.index[-1]
    last_close = float(
        df["close"].iloc[-1]
    )

    print(
        f"✅ Market XAU/USD | "
        f"{interval} | "
        f"{len(df)} candles | "
        f"Last: {last_time} | "
        f"Close: {last_close}"
    )

    return df


# ============================================================
# MAIN COMPATIBILITY FUNCTION
# ============================================================

def get_data(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350,
):

    """
    Compatibility function required by main.py.

    Example:

        from market import get_data

        df5 = get_data(
            "XAU/USD",
            "5min"
        )

        df15 = get_data(
            "XAU/USD",
            "15min"
        )
    """

    return get_candles(
        symbol=symbol,
        interval=interval,
        outputsize=outputsize,
    )


# ============================================================
# COMMON ALIASES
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
    symbol=SYMBOL
):

    df = get_data(
        symbol,
        "5min",
        10,
    )

    if df is None or df.empty:

        return None

    return float(
        df["close"].iloc[-1]
    )


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    print(
        "=" * 50
    )

    print(
        "MEHDI GOLD AI PRO V6"
    )

    print(
        "Market Data Test"
    )

    print(
        "=" * 50
    )

    df5 = get_data(
        "XAU/USD",
        "5min",
        350,
    )

    if df5 is not None:

        print(
            f"M5 OK: "
            f"{len(df5)} candles"
        )

        print(
            df5.tail(3)
        )

    else:

        print(
            "❌ M5 failed"
        )

    df15 = get_data(
        "XAU/USD",
        "15min",
        350,
    )

    if df15 is not None:

        print(
            f"M15 OK: "
            f"{len(df15)} candles"
        )

        print(
            df15.tail(3)
        )

    else:

        print(
            "❌ M15 failed"
        )

    print(
        "=" * 50
    )
