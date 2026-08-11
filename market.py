# -*- coding: utf-8 -*-
"""
MEHDI GOLD AI PRO V5
Dual-API market engine for XAU/USD
M5 + M15

Primary API:
    Twelve Data

Fallback:
    Gold API live price + local cache

Existing project interface:
    get_data("XAU/USD", "5min")
    get_data("XAU/USD", "15min")
"""

import os
import json
import time
from datetime import datetime, timezone

import pandas as pd
import requests


# ============================================================
# CONFIG
# ============================================================

try:
    from config import API_KEY
except Exception:
    API_KEY = os.getenv("API_KEY", "")

API_KEY = (API_KEY or "").strip()

SYMBOL = "XAU/USD"

TWELVE_DATA_URL = "https://api.twelvedata.com/time_series"
GOLD_API_URL = "https://api.gold-api.com/price/XAU"

CACHE_FILE = "market_cache.json"

MIN_CANDLES = 220
MAX_CANDLES = 500

REQUEST_TIMEOUT = 10

# Prevent hammering APIs
REQUEST_COOLDOWN = 30

_last_call = {
    "twelve": 0.0,
    "gold": 0.0,
}


# ============================================================
# TIME
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


# ============================================================
# CACHE
# ============================================================

def load_cache():
    """
    Load local historical cache.

    Structure:
    {
        "5min": [...],
        "15min": [...]
    }
    """

    if not os.path.exists(CACHE_FILE):
        return {
            "5min": [],
            "15min": [],
        }

    try:
        with open(
            CACHE_FILE,
            "r",
            encoding="utf-8",
        ) as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return {
                "5min": [],
                "15min": [],
            }

        return {
            "5min": data.get("5min", []),
            "15min": data.get("15min", []),
        }

    except Exception as exc:
        print(
            f"⚠️ Cache read error: {exc}"
        )

        return {
            "5min": [],
            "15min": [],
        }


def save_cache(cache):
    """
    Save market cache safely.
    """

    try:
        tmp_file = CACHE_FILE + ".tmp"

        with open(
            tmp_file,
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(
                cache,
                f,
                ensure_ascii=False,
            )

        os.replace(
            tmp_file,
            CACHE_FILE,
        )

    except Exception as exc:
        print(
            f"⚠️ Cache save error: {exc}"
        )


# ============================================================
# DATA NORMALIZATION
# ============================================================

def normalize(df):
    """
    Normalize DataFrame to the format expected by strategy.py.
    """

    if df is None or df.empty:
        return None

    required = [
        "time",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]

    for column in required:

        if column not in df.columns:

            if column == "volume":
                df[column] = 0

            else:
                return None

    df = df.copy()

    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce",
    )

    numeric_columns = [
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]

    for column in numeric_columns:

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce",
        )

    df = df.dropna(
        subset=[
            "time",
            "open",
            "high",
            "low",
            "close",
        ]
    )

    df = (
        df
        .sort_values("time")
        .drop_duplicates(
            subset=["time"]
        )
        .reset_index(drop=True)
    )

    return df


# ============================================================
# TWELVE DATA
# ============================================================

def fetch_twelve_data(interval):
    """
    Fetch XAU/USD candles from Twelve Data.

    interval:
        5min
        15min
    """

    if not API_KEY:
        print(
            "⚠️ API_KEY is missing"
        )

        return None

    elapsed = (
        time.time()
        - _last_call["twelve"]
    )

    if elapsed < REQUEST_COOLDOWN:
        return None

    _last_call["twelve"] = time.time()

    params = {
        "symbol": "XAU/USD",
        "interval": interval,
        "outputsize": 350,
        "apikey": API_KEY,
        "format": "JSON",
    }

    try:

        response = requests.get(
            TWELVE_DATA_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException as exc:

        print(
            f"⚠️ Twelve Data connection error: {exc}"
        )

        return None

    if response.status_code != 200:

        print(
            f"⚠️ Twelve Data HTTP "
            f"{response.status_code}: "
            f"{response.text[:250]}"
        )

        return None

    try:

        payload = response.json()

    except ValueError:

        print(
            "⚠️ Twelve Data invalid JSON"
        )

        return None

    # API error
    if payload.get("code"):

        code = payload.get("code")

        message = payload.get(
            "message",
            "",
        )

        if code == 429:

            print(
                "⏳ Twelve Data daily/rate "
                "limit active"
            )

        else:

            print(
                f"⚠️ Twelve Data error "
                f"{code}: {message}"
            )

        return None

    values = payload.get(
        "values"
    )

    if not values:

        print(
            "⚠️ Twelve Data returned "
            "no values"
        )

        return None

    rows = []

    for item in values:

        try:

            rows.append(
                {
                    "time": item["datetime"],

                    "open": float(
                        item["open"]
                    ),

                    "high": float(
                        item["high"]
                    ),

                    "low": float(
                        item["low"]
                    ),

                    "close": float(
                        item["close"]
                    ),

                    "volume": float(
                        item.get(
                            "volume",
                            0,
                        )
                        or 0
                    ),
                }
            )

        except (
            KeyError,
            TypeError,
            ValueError,
        ):

            continue

    if not rows:

        print(
            "⚠️ Twelve Data produced "
            "no valid candles"
        )

        return None

    return normalize(
        pd.DataFrame(rows)
    )


# ============================================================
# GOLD API FALLBACK
# ============================================================

def fetch_gold_price():
    """
    Fetch current XAU/USD gold price.

    This endpoint provides a current price,
    not historical M5/M15 candles.
    """

    elapsed = (
        time.time()
        - _last_call["gold"]
    )

    if elapsed < REQUEST_COOLDOWN:
        return None

    _last_call["gold"] = time.time()

    try:

        response = requests.get(
            GOLD_API_URL,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException as exc:

        print(
            f"⚠️ Gold API connection error: {exc}"
        )

        return None

    if response.status_code != 200:

        print(
            f"⚠️ Gold API HTTP "
            f"{response.status_code}"
        )

        return None

    try:

        payload = response.json()

        price = float(
            payload["price"]
        )

    except (
        ValueError,
        TypeError,
        KeyError,
    ):

        print(
            "⚠️ Gold API returned "
            "invalid price"
        )

        return None

    return price


# ============================================================
# BUILD LIVE M5 CANDLE
# ============================================================

def update_live_m5(cache):
    """
    Add/update the current M5 candle
    using the live Gold API price.

    No fake historical candles are created.
    """

    price = fetch_gold_price()

    if price is None:
        return cache

    current_time = now_utc()

    candle_minute = (
        current_time.minute // 5
    ) * 5

    candle_time = current_time.replace(
        minute=candle_minute,
        second=0,
        microsecond=0,
    )

    candle_key = (
        candle_time.isoformat()
    )

    candles = cache.get(
        "5min",
        [],
    )

    current = None

    for candle in candles:

        if candle.get(
            "time"
        ) == candle_key:

            current = candle
            break

    # New candle
    if current is None:

        candles.append(
            {
                "time": candle_key,

                "open": price,

                "high": price,

                "low": price,

                "close": price,

                "volume": 0,
            }
        )

    # Existing candle
    else:

        current["high"] = max(
            float(
                current["high"]
            ),
            price,
        )

        current["low"] = min(
            float(
                current["low"]
            ),
            price,
        )

        current["close"] = price

    candles.sort(
        key=lambda x: x["time"]
    )

    cache["5min"] = candles[
        -MAX_CANDLES:
    ]

    return cache


# ============================================================
# CACHE -> DATAFRAME
# ============================================================

def get_cached_df(
    cache,
    timeframe,
):
    rows = cache.get(
        timeframe,
        [],
    )

    if not rows:
        return None

    return normalize(
        pd.DataFrame(rows)
    )


# ============================================================
# BUILD M15 FROM M5
# ============================================================

def build_m15_from_m5(df5):
    """
    Safely aggregate M5 candles into M15 candles.
    """

    if df5 is None:
        return None

    if df5.empty:
        return None

    df = df5.copy()

    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce",
    )

    df = df.dropna(
        subset=["time"]
    )

    if df.empty:
        return None

    df = df.set_index(
        "time"
    )

    result = (
        df
        .resample("15min")
        .agg(
            {
                "open": "first",

                "high": "max",

                "low": "min",

                "close": "last",

                "volume": "sum",
            }
        )
        .dropna(
            subset=[
                "open",
                "high",
                "low",
                "close",
            ]
        )
        .reset_index()
    )

    return normalize(
        result
    )


# ============================================================
# STORE DATAFRAME
# ============================================================

def store_dataframe(
    cache,
    timeframe,
    df,
):
    if df is None:
        return

    if df.empty:
        return

    stored = df.tail(
        MAX_CANDLES
    ).copy()

    stored["time"] = (
        stored["time"]
        .dt.strftime(
            "%Y-%m-%dT%H:%M:%S%z"
        )
    )

    cache[timeframe] = (
        stored.to_dict(
            "records"
        )
    )


# ============================================================
# MAIN INTERFACE
# ============================================================

def get_data(
    symbol,
    timeframe="5min",
):
    """
    Main interface used by main.py.

    Returns:
        pandas.DataFrame
        or None
    """

    # --------------------------------------------------------
    # SYMBOL LOCK
    # --------------------------------------------------------

    if symbol != SYMBOL:

        print(
            f"🚫 SYMBOL BLOCKED | "
            f"{symbol} | XAU/USD only"
        )

        return None

    # --------------------------------------------------------
    # TIMEFRAME CHECK
    # --------------------------------------------------------

    if timeframe not in (
        "5min",
        "15min",
    ):

        print(
            f"🚫 Unsupported timeframe: "
            f"{timeframe}"
        )

        return None

    cache = load_cache()

    # ========================================================
    # PRIMARY: TWELVE DATA
    # ========================================================

    df = fetch_twelve_data(
        timeframe
    )

    if (
        df is not None
        and len(df) >= MIN_CANDLES
    ):

        store_dataframe(
            cache,
            timeframe,
            df,
        )

        save_cache(
            cache
        )

        print(
            f"✅ Twelve Data XAU/USD | "
            f"{timeframe} | "
            f"{len(df)} candles | "
            f"Last: "
            f"{df['time'].iloc[-1]} | "
            f"Close: "
            f"{df['close'].iloc[-1]}"
        )

        return (
            df
            .tail(MAX_CANDLES)
            .reset_index(
                drop=True
            )
        )

    # ========================================================
    # FALLBACK: GOLD API
    # ========================================================

    cache = update_live_m5(
        cache
    )

    save_cache(
        cache
    )

    # ========================================================
    # M5
    # ========================================================

    if timeframe == "5min":

        df5 = get_cached_df(
            cache,
            "5min",
        )

        count = (
            0
            if df5 is None
            else len(df5)
        )

        if (
            df5 is not None
            and count >= MIN_CANDLES
        ):

            print(
                f"✅ Gold fallback cache | "
                f"5min | "
                f"{count} candles | "
                f"Close: "
                f"{df5['close'].iloc[-1]}"
            )

            return (
                df5
                .tail(MAX_CANDLES)
                .reset_index(
                    drop=True
                )
            )

        print(
            f"⏳ Gold API fallback warming | "
            f"5min | "
            f"{count}/{MIN_CANDLES} "
            f"completed candles"
        )

        return None

    # ========================================================
    # M15 FROM M5
    # ========================================================

    df5 = get_cached_df(
        cache,
        "5min",
    )

    if df5 is None:

        print(
            "⚠️ Gold API fallback "
            "unavailable | "
            "15min | "
            "No historical cache"
        )

        return None

    df15 = build_m15_from_m5(
        df5
    )

    count = (
        0
        if df15 is None
        else len(df15)
    )

    if (
        df15 is not None
        and count >= MIN_CANDLES
    ):

        store_dataframe(
            cache,
            "15min",
            df15,
        )

        save_cache(
            cache
        )

        print(
            f"✅ Gold fallback M15 | "
            f"{count} candles | "
            f"Close: "
            f"{df15['close'].iloc[-1]}"
        )

        return (
            df15
            .tail(MAX_CANDLES)
            .reset_index(
                drop=True
            )
        )

    print(
        f"⏳ Gold API fallback warming | "
        f"15min | "
        f"{count}/{MIN_CANDLES} "
        f"completed candles"
    )

    return None


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def get_xau_m5():
    return get_data(
        "XAU/USD",
        "5min",
    )


def get_xau_m15():
    return get_data(
        "XAU/USD",
        "15min",
    )


# ============================================================
# DIRECT TEST
# ============================================================

if __name__ == "__main__":

    print(
        "=========================================="
    )

    print(
        "MEHDI GOLD AI PRO V5"
    )

    print(
        "DUAL API XAU/USD MARKET ENGINE"
    )

    print(
        "=========================================="
    )

    m5 = get_xau_m5()

    m15 = get_xau_m15()

    print(
        "M5:",
        "OK"
        if m5 is not None
        else "NO DATA",
    )

    print(
        "M15:",
        "OK"
        if m15 is not None
        else "NO DATA",
    )
