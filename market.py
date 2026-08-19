# -*- coding: utf-8 -*-

"""
MEHDI GOLD AI PRO V6
====================

Market Data Engine
XAU/USD
M5 + M15

Compatible with:
    from market import get_data

Provider:
    GoldPrice.dev

Environment variable:
    GOLDPRICE_API_KEY

Example:
    df5 = get_data("XAU/USD", "5min", 350)
    df15 = get_data("XAU/USD", "15min", 350)
"""

import os
import time
import requests
import pandas as pd


# ============================================================
# CONFIG
# ============================================================

API_KEY = (
    os.getenv("GOLDPRICE_API_KEY")
    or ""
).strip()

SYMBOL = "XAU/USD"

BASE_URL = "https://api.goldprice.dev/v1/history"

REQUEST_TIMEOUT = 20

DEFAULT_LIMIT = 350

MAX_LIMIT = 10000

# Cache prevents unnecessary repeated API requests.
CACHE_SECONDS = {
    "5min": 45,
    "15min": 120,
}

_CACHE = {}


# ============================================================
# INTERVAL CONVERSION
# ============================================================

def _normalize_interval(interval):
    """
    Convert project intervals to GoldPrice.dev format.
    """

    value = str(interval).strip().lower()

    mapping = {
        "1min": "1m",
        "1m": "1m",

        "5min": "5m",
        "5m": "5m",

        "15min": "15m",
        "15m": "15m",

        "30min": "30m",
        "30m": "30m",

        "1h": "1h",
        "60min": "1h",
    }

    if value not in mapping:
        raise ValueError(
            f"Unsupported interval: {interval}"
        )

    return mapping[value]


# ============================================================
# SYMBOL CONVERSION
# ============================================================

def _normalize_symbol(symbol):
    """
    GoldPrice.dev accepts XAU/USD and XAU-USD-SPOT.
    """

    if not symbol:
        return "XAU/USD"

    value = str(symbol).strip().upper()

    if value in (
        "XAU/USD",
        "XAUUSD",
        "XAU-USD",
        "XAU-USD-SPOT",
    ):
        return "XAU/USD"

    return value


# ============================================================
# REQUEST
# ============================================================

def _request(
    symbol,
    interval,
    limit,
):
    """
    Request historical intraday bars.

    Returns:
        list[dict] or None
    """

    if not API_KEY:
        print(
            "❌ GOLDPRICE_API_KEY missing"
        )
        return None

    provider_symbol = _normalize_symbol(
        symbol
    )

    provider_interval = _normalize_interval(
        interval
    )

    limit = max(
        1,
        min(
            int(limit),
            MAX_LIMIT
        )
    )

    # GoldPrice.dev requires from/to.
    # We request enough recent history to
    # cover the required number of candles.

    minutes_per_bar = {
        "1m": 1,
        "5m": 5,
        "15m": 15,
        "30m": 30,
        "1h": 60,
    }[provider_interval]

    # Add safety margin.
    total_minutes = (
        minutes_per_bar
        * limit
        * 1.20
    )

    now = pd.Timestamp.now(
        tz="UTC"
    )

    start = (
        now
        - pd.Timedelta(
            minutes=total_minutes
        )
    )

    params = {
        "symbol": provider_symbol,
        "interval": provider_interval,
        "from": start.isoformat(),
        "to": now.isoformat(),
        "limit": limit,
    }

    headers = {
        "Authorization": (
            f"Bearer {API_KEY}"
        ),
        "Accept": "application/json",
    }

    try:

        response = requests.get(
            BASE_URL,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException as exc:

        print(
            f"❌ Market request error: "
            f"{exc}"
        )

        return None

    # --------------------------------------------------------
    # Rate limit
    # --------------------------------------------------------

    if response.status_code == 429:

        retry_after = response.headers.get(
            "Retry-After"
        )

        if retry_after:

            print(
                "❌ Market HTTP 429 | "
                f"Retry-After: "
                f"{retry_after}s"
            )

        else:

            print(
                "❌ Market HTTP 429 | "
                "Rate limit reached"
            )

        return None

    # --------------------------------------------------------
    # Authentication
    # --------------------------------------------------------

    if response.status_code in (
        401,
        403,
    ):

        print(
            f"❌ Market HTTP "
            f"{response.status_code} | "
            "Check GOLDPRICE_API_KEY"
        )

        return None

    # --------------------------------------------------------
    # Other errors
    # --------------------------------------------------------

    if response.status_code != 200:

        print(
            f"❌ Market HTTP "
            f"{response.status_code}"
        )

        try:
            print(
                response.text[:500]
            )
        except Exception:
            pass

        return None

    # --------------------------------------------------------
    # JSON
    # --------------------------------------------------------

    try:

        data = response.json()

    except ValueError:

        print(
            "❌ Market returned invalid JSON"
        )

        return None

    # --------------------------------------------------------
    # API error
    # --------------------------------------------------------

    if isinstance(data, dict):

        if data.get("error"):

            print(
                "❌ Market API error: "
                f"{data.get('error')}"
            )

            return None

        if data.get("status") == "error":

            print(
                "❌ Market API error: "
                f"{data.get('message', 'Unknown')}"
            )

            return None

    # --------------------------------------------------------
    # Bars
    # --------------------------------------------------------

    bars = None

    if isinstance(data, dict):

        bars = data.get(
            "bars"
        )

        if bars is None:

            bars = data.get(
                "data"
            )

    elif isinstance(data, list):

        bars = data

    if not bars:

        print(
            f"❌ No bars | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    return bars


# ============================================================
# BAR PARSER
# ============================================================

def _parse_bars(
    bars
):
    """
    Convert provider response to
    standard pandas OHLCV dataframe.
    """

    if not bars:
        return None

    df = pd.DataFrame(
        bars
    )

    if df.empty:
        return None

    # --------------------------------------------------------
    # Rename possible provider fields
    # --------------------------------------------------------

    rename_map = {
        "time": "datetime",
        "timestamp": "datetime",
        "start": "datetime",
        "openTime": "datetime",

        "o": "open",
        "h": "high",
        "l": "low",
        "c": "close",
        "v": "volume",
    }

    df = df.rename(
        columns=rename_map
    )

    # --------------------------------------------------------
    # Datetime
    # --------------------------------------------------------

    if "datetime" not in df.columns:

        print(
            "❌ Market data has "
            "no datetime column"
        )

        return None

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        errors="coerce",
        utc=True,
    )

    df = df.dropna(
        subset=["datetime"]
    )

    # --------------------------------------------------------
    # OHLC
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
                f"❌ Missing OHLC "
                f"column: {col}"
            )

            return None

        df[col] = pd.to_numeric(
            df[col],
            errors="coerce",
        )

    # --------------------------------------------------------
    # Volume
    # --------------------------------------------------------

    if "volume" not in df.columns:

        df["volume"] = 0.0

    else:

        df["volume"] = pd.to_numeric(
            df["volume"],
            errors="coerce",
        ).fillna(0.0)

    # --------------------------------------------------------
    # Clean
    # --------------------------------------------------------

    df = df.dropna(
        subset=required
    )

    df = df[
        ~df["datetime"].duplicated(
            keep="last"
        )
    ]

    df = df.sort_values(
        "datetime"
    )

    df = df.set_index(
        "datetime"
    )

    # --------------------------------------------------------
    # Make sure index is UTC
    # --------------------------------------------------------

    if df.index.tz is None:

        df.index = df.index.tz_localize(
            "UTC"
        )

    else:

        df.index = df.index.tz_convert(
            "UTC"
        )

    return df


# ============================================================
# GET CANDLES
# ============================================================

def get_candles(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350,
):
    """
    Get XAU/USD candles.

    Returns:
        pandas.DataFrame
    """

    interval = str(
        interval
    ).strip().lower()

    cache_key = (
        f"{_normalize_symbol(symbol)}"
        f"|{interval}"
        f"|{outputsize}"
    )

    now = time.time()

    # --------------------------------------------------------
    # Cache
    # --------------------------------------------------------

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
    # Request
    # --------------------------------------------------------

    bars = _request(
        symbol=symbol,
        interval=interval,
        limit=outputsize,
    )

    if not bars:

        print(
            f"❌ No data | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    # --------------------------------------------------------
    # Parse
    # --------------------------------------------------------

    df = _parse_bars(
        bars
    )

    if df is None or df.empty:

        print(
            f"❌ Empty dataframe | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    # --------------------------------------------------------
    # Keep requested size
    # --------------------------------------------------------

    if len(df) > outputsize:

        df = df.iloc[
            -outputsize:
        ].copy()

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
        f"✅ XAU/USD | "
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
    REQUIRED BY main.py

    Example:

        df5 = get_data(
            "XAU/USD",
            "5min",
            350
        )

        df15 = get_data(
            "XAU/USD",
            "15min",
            350
        )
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
    symbol=SYMBOL
):

    df = get_data(
        symbol,
        "5min",
        10,
    )

    if (
        df is None
        or df.empty
    ):

        return None

    return float(
        df["close"].iloc[-1]
    )


# ============================================================
# CACHE CONTROL
# ============================================================

def clear_cache():

    _CACHE.clear()

    print(
        "🧹 Market cache cleared"
    )


# ============================================================
# TEST
# ============================================================

def test_market():

    print(
        "=" * 55
    )

    print(
        "MEHDI GOLD AI PRO V6"
    )

    print(
        "MARKET DATA TEST"
    )

    print(
        "=" * 55
    )

    if not API_KEY:

        print(
            "❌ GOLDPRICE_API_KEY "
            "is not configured."
        )

        return False

    # --------------------------------------------------------
    # M5
    # --------------------------------------------------------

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

        return False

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

        return False

    print(
        f"✅ M15 OK | "
        f"{len(df15)} candles"
    )

    print(
        df15.tail(3)
    )

    print(
        "=" * 55
    )

    print(
        "✅ MARKET TEST PASSED"
    )

    return True


# ============================================================
# DIRECT EXECUTION
# ============================================================

if __name__ == "__main__":

    test_market()
