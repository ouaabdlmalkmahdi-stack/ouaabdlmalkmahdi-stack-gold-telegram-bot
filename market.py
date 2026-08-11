# -*- coding: utf-8 -*-

"""
MEHDI GOLD AI PRO V5
MARKET DATA ENGINE

XAU/USD ONLY

PRIMARY:
    Twelve Data
    - Real historical OHLC
    - M5
    - M15
    - 350 candles
    - API_KEY from environment

FALLBACK:
    Gold API
    - Live XAU/USD price
    - Used ONLY when valid historical cache exists
    - NEVER creates fake historical candles

CACHE:
    market_cache.json

IMPORTANT:
    The strategy requires EMA200.
    Therefore this module NEVER returns a short/fake
    dataset as valid trading data.

Public interface:
    from market import get_data

    get_data("XAU/USD", "5min")
    get_data("XAU/USD", "15min")
"""

import json
import os
import time
from datetime import datetime, timezone, timedelta

import pandas as pd
import requests


# ============================================================
# CONFIG
# ============================================================

SYMBOL = "XAU/USD"

TWELVE_DATA_URL = os.getenv(
    "TWELVE_DATA_URL",
    "https://api.twelvedata.com/time_series",
).strip()

GOLD_API_URL = os.getenv(
    "GOLD_API_URL",
    "https://api.gold-api.com/price/XAU",
).strip()

API_KEY = os.getenv("API_KEY", "").strip()

# Strategy needs EMA200.
# We request 350 to leave enough room for indicators.
OUTPUT_SIZE = 350

MIN_CANDLES = 220

REQUEST_TIMEOUT = 15

# ============================================================
# API REQUEST FREQUENCY
# ============================================================

# M5:
# One request every 5 minutes maximum.
#
# M15:
# One request every 15 minutes maximum.
#
# This is critical because the bot itself scans much more
# frequently than the market candles change.
REFRESH_TTL = {
    "5min": 300,
    "15min": 900,
}

# Gold live price is sampled at most once per minute.
GOLD_PRICE_TTL = 60

# Twelve Data cooldown after 429.
# We use a long cooldown because daily limits do not recover
# every few seconds.
TWELVE_COOLDOWN = 15 * 60

# If Twelve Data reports daily limit explicitly,
# don't hammer it repeatedly.
TWELVE_DAILY_COOLDOWN = 60 * 60

# Cache file.
CACHE_FILE = os.getenv(
    "MARKET_CACHE_FILE",
    "market_cache.json",
).strip()


# ============================================================
# RUNTIME STATE
# ============================================================

_cache = {}

# Last successful Twelve Data request time.
_last_api_fetch = {
    "5min": 0.0,
    "15min": 0.0,
}

# Twelve Data cooldown.
_twelve_cooldown_until = 0.0

# Twelve Data daily-limit cooldown.
_twelve_daily_cooldown_until = 0.0

# Gold API cached price.
_last_gold_price = None
_last_gold_price_time = 0.0

# Requests session.
_session = requests.Session()


# ============================================================
# TIME HELPERS
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


def utc_floor(dt, minutes):
    """
    Round datetime down to the current candle bucket.
    """
    dt = dt.astimezone(timezone.utc)

    minute = (dt.minute // minutes) * minutes

    return dt.replace(
        minute=minute,
        second=0,
        microsecond=0,
    )


def iso_time(dt):
    """
    Convert datetime to stable UTC string.
    """
    if not isinstance(dt, datetime):
        dt = pd.to_datetime(
            dt,
            utc=True,
            errors="coerce",
        ).to_pydatetime()

    return dt.astimezone(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def seconds_until_next_utc_day():
    """
    Seconds until 00:00 UTC.
    """
    now = now_utc()

    tomorrow = (
        now + timedelta(days=1)
    ).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )

    return max(
        1,
        int(
            (
                tomorrow - now
            ).total_seconds()
        ),
    )


# ============================================================
# DATAFRAME NORMALIZATION
# ============================================================

def normalize_dataframe(df):
    """
    Normalize OHLC dataframe into the format expected
    by strategy.py.
    """

    if df is None or df.empty:
        return None

    df = df.copy()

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
                df[column] = 0.0

            else:
                return None

    # Datetime.
    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce",
    )

    # Numeric.
    for column in [
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]:
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce",
        )

    # Remove invalid rows.
    df = df.dropna(
        subset=[
            "time",
            "open",
            "high",
            "low",
            "close",
        ]
    )

    # Sort.
    df = (
        df
        .sort_values("time")
        .drop_duplicates("time")
        .reset_index(drop=True)
    )

    # Keep latest 350.
    if len(df) > OUTPUT_SIZE:
        df = df.tail(
            OUTPUT_SIZE
        ).reset_index(drop=True)

    if df.empty:
        return None

    return df


# ============================================================
# VALIDATION
# ============================================================

def has_enough_history(df):
    """
    Strategy uses EMA200.
    We require at least 220 real candles.
    """

    if df is None or df.empty:
        return False

    return len(df) >= MIN_CANDLES


def is_recent(df, timeframe):
    """
    Check that the latest completed candle is not
    excessively old.
    """

    if df is None or df.empty:
        return False

    last = pd.to_datetime(
        df["time"].iloc[-1],
        utc=True,
        errors="coerce",
    )

    if pd.isna(last):
        return False

    age = (
        now_utc()
        - last.to_pydatetime()
    ).total_seconds()

    if timeframe == "5min":
        maximum_age = 20 * 60

    elif timeframe == "15min":
        maximum_age = 45 * 60

    else:
        maximum_age = 60 * 60

    return age <= maximum_age


def is_valid_trading_dataset(
    df,
    timeframe,
):
    """
    Final safety gate.

    We do not allow:
    - empty data
    - less than 220 candles
    - invalid OHLC
    - extremely stale data
    """

    if not has_enough_history(df):
        return False

    if not is_recent(
        df,
        timeframe,
    ):
        return False

    return True


# ============================================================
# DISK CACHE
# ============================================================

def load_cache():
    """
    Load historical market data from disk.
    """

    global _cache

    if not CACHE_FILE:
        return

    if not os.path.exists(
        CACHE_FILE
    ):
        return

    try:

        with open(
            CACHE_FILE,
            "r",
            encoding="utf-8",
        ) as file:

            payload = json.load(file)

        for timeframe in [
            "5min",
            "15min",
        ]:

            rows = payload.get(
                timeframe
            )

            if not rows:
                continue

            df = normalize_dataframe(
                pd.DataFrame(rows)
            )

            if df is None:
                continue

            _cache[timeframe] = (
                df,
                time.time(),
            )

        if _cache:

            print(
                "💾 Market cache loaded | "
                f"{list(_cache.keys())}"
            )

    except Exception as exc:

        print(
            f"⚠️ Market cache load skipped: {exc}"
        )


def save_cache():
    """
    Save latest market history.

    Failure here must NEVER crash the bot.
    """

    if not CACHE_FILE:
        return

    try:

        payload = {}

        for timeframe, item in _cache.items():

            df = item[0]

            if df is None or df.empty:
                continue

            df = normalize_dataframe(df)

            if df is None:
                continue

            export = df.copy()

            export["time"] = (
                pd.to_datetime(
                    export["time"],
                    utc=True,
                    errors="coerce",
                )
                .dt.strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
            )

            payload[timeframe] = (
                export.to_dict(
                    orient="records"
                )
            )

        directory = os.path.dirname(
            CACHE_FILE
        )

        if directory:
            os.makedirs(
                directory,
                exist_ok=True,
            )

        temporary_file = (
            CACHE_FILE + ".tmp"
        )

        with open(
            temporary_file,
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                payload,
                file,
                ensure_ascii=False,
            )

        os.replace(
            temporary_file,
            CACHE_FILE,
        )

    except Exception as exc:

        print(
            f"⚠️ Market cache save skipped: {exc}"
        )


# Load cache at startup.
load_cache()


# ============================================================
# TWELVE DATA COOLDOWN
# ============================================================

def twelve_is_paused():
    return (
        time.time()
        < _twelve_cooldown_until
    )


def twelve_daily_limit_active():
    return (
        time.time()
        < _twelve_daily_cooldown_until
    )


def set_twelve_cooldown(
    seconds=TWELVE_COOLDOWN
):
    global _twelve_cooldown_until

    _twelve_cooldown_until = (
        time.time()
        + seconds
    )

    print(
        "⏳ Twelve Data cooldown | "
        f"{seconds // 60} minutes"
    )


def set_daily_limit_cooldown():
    global _twelve_daily_cooldown_until

    seconds = max(
        60,
        seconds_until_next_utc_day(),
    )

    _twelve_daily_cooldown_until = (
        time.time()
        + seconds
    )

    hours = seconds // 3600
    minutes = (
        seconds % 3600
    ) // 60

    print(
        "🛑 Twelve Data daily limit reached."
    )

    print(
        "⏳ Twelve Data paused until "
        f"next UTC day | "
        f"{hours}h {minutes}m"
    )


# ============================================================
# TWELVE DATA
# ============================================================

def fetch_twelve_data(
    timeframe
):
    """
    Primary historical OHLC provider.

    Returns:
        DataFrame or None
    """

    if not API_KEY:

        print(
            "❌ Twelve Data API_KEY missing"
        )

        return None

    if timeframe not in [
        "5min",
        "15min",
    ]:

        print(
            f"❌ Unsupported timeframe: {timeframe}"
        )

        return None

    # Daily quota cooldown.
    if twelve_daily_limit_active():

        remaining = max(
            0,
            int(
                _twelve_daily_cooldown_until
                - time.time()
            ),
        )

        hours = remaining // 3600
        minutes = (
            remaining % 3600
        ) // 60

        print(
            "⏳ Twelve Data daily limit active | "
            f"{hours}h {minutes}m remaining"
        )

        return None

    # Temporary cooldown.
    if twelve_is_paused():

        remaining = max(
            0,
            int(
                _twelve_cooldown_until
                - time.time()
            ),
        )

        print(
            "⏳ Twelve Data cooldown active | "
            f"{remaining}s remaining"
        )

        return None

    # API frequency protection.
    last_request = (
        _last_api_fetch.get(
            timeframe,
            0.0,
        )
    )

    ttl = REFRESH_TTL.get(
        timeframe,
        300,
    )

    if (
        time.time()
        - last_request
        < ttl
    ):
        return None

    params = {
        "symbol": SYMBOL,
        "interval": timeframe,
        "outputsize": OUTPUT_SIZE,
        "apikey": API_KEY,
        "format": "JSON",
    }

    try:

        response = _session.get(
            TWELVE_DATA_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException as exc:

        print(
            f"⚠️ Twelve Data connection error: {exc}"
        )

        set_twelve_cooldown()

        return None

    # Record request time even when it fails.
    _last_api_fetch[
        timeframe
    ] = time.time()

    # --------------------------------------------------------
    # HTTP 429
    # --------------------------------------------------------

    if response.status_code == 429:

        text = response.text[:500]

        print(
            "🚫 Twelve Data HTTP 429 | "
            f"{text}"
        )

        lower = text.lower()

        if (
            "daily" in lower
            or "day" in lower
            or "800" in lower
            or "run out" in lower
        ):

            set_daily_limit_cooldown()

        else:

            set_twelve_cooldown()

        return None

    # --------------------------------------------------------
    # Other HTTP errors
    # --------------------------------------------------------

    if response.status_code != 200:

        print(
            f"⚠️ Twelve Data HTTP "
            f"{response.status_code} | "
            f"{response.text[:350]}"
        )

        set_twelve_cooldown(
            5 * 60
        )

        return None

    # --------------------------------------------------------
    # JSON
    # --------------------------------------------------------

    try:

        payload = response.json()

    except ValueError:

        print(
            "⚠️ Twelve Data invalid JSON"
        )

        set_twelve_cooldown(
            5 * 60
        )

        return None

    # --------------------------------------------------------
    # API error payload
    # --------------------------------------------------------

    if payload.get("status") == "error":

        message = str(
            payload.get(
                "message",
                "unknown error",
            )
        )

        print(
            "⚠️ Twelve Data API error | "
            f"{message}"
        )

        lower = message.lower()

        if (
            "daily" in lower
            or "800" in lower
            or "run out" in lower
            or "credits" in lower
        ):

            set_daily_limit_cooldown()

        elif (
            "429" in lower
            or "rate" in lower
        ):

            set_twelve_cooldown()

        return None

    values = payload.get(
        "values",
        [],
    )

    if not values:

        print(
            f"⚠️ Twelve Data returned "
            f"no values | {timeframe}"
        )

        return None

    rows = []

    for item in values:

        try:

            rows.append(
                {
                    "time": item[
                        "datetime"
                    ],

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

    df = normalize_dataframe(
        pd.DataFrame(rows)
    )

    if df is None:

        print(
            f"❌ Twelve Data produced "
            f"invalid dataframe | "
            f"{timeframe}"
        )

        return None

    if len(df) < MIN_CANDLES:

        print(
            "⚠️ Twelve Data insufficient "
            f"candles | {timeframe} | "
            f"{len(df)}/{MIN_CANDLES}"
        )

        return None

    # --------------------------------------------------------
    # Store real historical data.
    # --------------------------------------------------------

    _cache[timeframe] = (
        df.copy(),
        time.time(),
    )

    save_cache()

    print(
        "✅ Twelve Data PRIMARY | "
        f"XAU/USD | {timeframe} | "
        f"{len(df)} candles | "
        f"Last: "
        f"{iso_time(df['time'].iloc[-1])} | "
        f"Close: "
        f"{df['close'].iloc[-1]:.5f}"
    )

    return df.copy()


# ============================================================
# GOLD API - LIVE PRICE ONLY
# ============================================================

def get_gold_price():
    """
    Get live XAU/USD spot price.

    IMPORTANT:
    This function does NOT create historical candles.
    """

    global _last_gold_price
    global _last_gold_price_time

    # Local live-price cache.
    if (
        _last_gold_price is not None
        and (
            time.time()
            - _last_gold_price_time
        )
        < GOLD_PRICE_TTL
    ):

        return _last_gold_price

    try:

        response = _session.get(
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
            "⚠️ Gold API HTTP "
            f"{response.status_code} | "
            f"{response.text[:250]}"
        )

        return None

    try:

        payload = response.json()

    except ValueError:

        print(
            "⚠️ Gold API invalid JSON"
        )

        return None

    # Gold API commonly returns:
    # {"price": ...}
    #
    # Keep support for possible nested price.
    price = payload.get(
        "price"
    )

    if price is None:

        data = payload.get(
            "data"
        )

        if isinstance(
            data,
            dict,
        ):

            price = data.get(
                "price"
            )

    try:

        price = float(
            price
        )

    except (
        TypeError,
        ValueError,
    ):

        print(
            "⚠️ Gold API returned "
            "no valid XAU price"
        )

        return None

    # Safety validation.
    if not (
        500 < price < 10000
    ):

        print(
            "⚠️ Suspicious XAU price: "
            f"{price}"
        )

        return None

    _last_gold_price = price
    _last_gold_price_time = (
        time.time()
    )

    return price


# ============================================================
# GOLD API FALLBACK
# ============================================================

def update_current_cached_candle(
    timeframe,
    price,
):
    """
    Update ONLY the current/incomplete candle
    inside an already-valid historical dataset.

    We NEVER manufacture 220 historical candles.

    This function is useful when:
        - Twelve Data is temporarily unavailable
        - We already have 220+ real candles
        - Gold API gives us the latest spot price
    """

    item = _cache.get(
        timeframe
    )

    if not item:
        return None

    df = item[0].copy()

    if not has_enough_history(
        df
    ):
        return None

    minutes = (
        5
        if timeframe == "5min"
        else 15
    )

    current_bucket = utc_floor(
        now_utc(),
        minutes,
    )

    current_bucket_text = iso_time(
        current_bucket
    )

    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce",
    )

    # Find current candle.
    mask = (
        df["time"]
        .dt.strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        == current_bucket_text
    )

    if mask.any():

        index = df.index[
            mask
        ][0]

        old_open = float(
            df.at[
                index,
                "open",
            ]
        )

        old_high = float(
            df.at[
                index,
                "high",
            ]
        )

        old_low = float(
            df.at[
                index,
                "low",
            ]
        )

        df.at[
            index,
            "open",
        ] = old_open

        df.at[
            index,
            "high",
        ] = max(
            old_high,
            price,
        )

        df.at[
            index,
            "low",
        ] = min(
            old_low,
            price,
        )

        df.at[
            index,
            "close",
        ] = price

    else:

        # Only append a NEW current candle
        # if the previous history is real.
        row = {
            "time": current_bucket,

            "open": price,

            "high": price,

            "low": price,

            "close": price,

            "volume": 0.0,
        }

        df = pd.concat(
            [
                df,
                pd.DataFrame(
                    [row]
                ),
            ],
            ignore_index=True,
        )

    df = normalize_dataframe(
        df
    )

    if df is None:
        return None

    # --------------------------------------------------------
    # IMPORTANT:
    #
    # Return only COMPLETED candles.
    # The current candle is still forming.
    # --------------------------------------------------------

    completed = df[
        df["time"]
        < current_bucket
    ].copy()

    completed = (
        completed
        .tail(OUTPUT_SIZE)
        .reset_index(drop=True)
    )

    if not has_enough_history(
        completed
    ):
        return None

    # Update cache with the dataset.
    _cache[timeframe] = (
        df,
        time.time(),
    )

    # Save occasionally.
    save_cache()

    print(
        "🟡 Gold API LIVE FALLBACK | "
        f"{timeframe} | "
        f"{len(completed)} real candles | "
        f"Live: {price:.5f}"
    )

    return completed


def gold_fallback(
    timeframe
):
    """
    Gold API fallback.

    It can only work if we already have
    enough real historical candles.
    """

    # We MUST have valid history.
    cached = _cache.get(
        timeframe
    )

    if not cached:

        print(
            "⚠️ Gold fallback unavailable | "
            f"{timeframe} | "
            "No historical cache"
        )

        return None

    cached_df = cached[0]

    if not has_enough_history(
        cached_df
    ):

        print(
            "⚠️ Gold fallback unavailable | "
            f"{timeframe} | "
            f"history {len(cached_df)}/"
            f"{MIN_CANDLES}"
        )

        return None

    price = get_gold_price()

    if price is None:
        return None

    return update_current_cached_candle(
        timeframe,
        price,
    )


# ============================================================
# CACHE ACCESS
# ============================================================

def get_cached_data(
    timeframe,
    allow_stale=False,
):
    """
    Return cached real historical data.

    allow_stale=True is only used as emergency
    protection when APIs are temporarily down.
    """

    item = _cache.get(
        timeframe
    )

    if not item:
        return None

    df, saved_at = item

    if not has_enough_history(
        df
    ):
        return None

    age = (
        time.time()
        - saved_at
    )

    if allow_stale:

        # Emergency maximum:
        # do not use ancient data.
        if age <= 60 * 60:

            print(
                "♻️ Emergency cached data | "
                f"{timeframe} | "
                f"age {age:.0f}s"
            )

            return df.copy()

        return None

    # Normal cache.
    ttl = REFRESH_TTL.get(
        timeframe,
        300,
    )

    if age < ttl:

        print(
            "♻️ Cached market data | "
            f"{timeframe} | "
            f"age {age:.0f}s"
        )

        return df.copy()

    return None


# ============================================================
# PUBLIC API
# ============================================================

def get_data(
    symbol,
    timeframe="5min",
):
    """
    Main project interface.

    main.py can keep:

        from market import get_data

    and:

        get_data("XAU/USD", "5min")
        get_data("XAU/USD", "15min")
    """

    # --------------------------------------------------------
    # Symbol protection.
    # --------------------------------------------------------

    if symbol != SYMBOL:

        print(
            f"🚫 SYMBOL BLOCKED | "
            f"{symbol} | "
            "XAU/USD only"
        )

        return None

    # --------------------------------------------------------
    # Timeframe protection.
    # --------------------------------------------------------

    if timeframe not in [
        "5min",
        "15min",
    ]:

        print(
            f"❌ Unsupported timeframe: "
            f"{timeframe}"
        )

        return None

    # --------------------------------------------------------
    # 1. Fresh cache.
    #
    # This prevents the bot from making an API call
    # every scan cycle.
    # --------------------------------------------------------

    cached = get_cached_data(
        timeframe,
        allow_stale=False,
    )

    if cached is not None:

        return cached

    # --------------------------------------------------------
    # 2. Twelve Data PRIMARY.
    # --------------------------------------------------------

    primary = fetch_twelve_data(
        timeframe
    )

    if primary is not None:

        return primary

    # --------------------------------------------------------
    # 3. Gold API fallback.
    #
    # ONLY if historical cache exists.
    # --------------------------------------------------------

    fallback = gold_fallback(
        timeframe
    )

    if fallback is not None:

        return fallback

    # --------------------------------------------------------
    # 4. Emergency cache.
    #
    # If Twelve Data is down but we have a recent,
    # valid historical dataset, use it.
    # --------------------------------------------------------

    emergency = get_cached_data(
        timeframe,
        allow_stale=True,
    )

    if emergency is not None:

        return emergency

    # --------------------------------------------------------
    # 5. No safe data.
    # --------------------------------------------------------

    print(
        f"❌ XAU/USD {timeframe}: "
        "No safe historical data"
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
# STATUS
# ============================================================

def market_status():
    """
    Useful diagnostic function.
    """

    result = {}

    for timeframe in [
        "5min",
        "15min",
    ]:

        item = _cache.get(
            timeframe
        )

        if not item:

            result[timeframe] = {
                "available": False,
                "candles": 0,
            }

            continue

        df, saved_at = item

        result[timeframe] = {
            "available": has_enough_history(
                df
            ),

            "candles": len(df),

            "age_seconds": round(
                time.time()
                - saved_at,
                1,
            ),

            "last_candle": (
                iso_time(
                    df["time"].iloc[-1]
                )
                if not df.empty
                else None
            ),
        }

    return result


# ============================================================
# SELF TEST
# ============================================================

if __name__ == "__main__":

    print(
        "=================================================="
    )

    print(
        "MEHDI GOLD AI PRO V5"
    )

    print(
        "MARKET DATA ENGINE TEST"
    )

    print(
        "=================================================="
    )

    print(
        f"Symbol: {SYMBOL}"
    )

    print(
        f"API Key: "
        f"{'SET' if API_KEY else 'MISSING'}"
    )

    print(
        f"Cache: {CACHE_FILE}"
    )

    print(
        "\n--- M5 ---"
    )

    m5 = get_xau_m5()

    print(
        "M5:",
        (
            f"OK ({len(m5)} candles)"
            if m5 is not None
            else "NO DATA"
        ),
    )

    print(
        "\n--- M15 ---"
    )

    m15 = get_xau_m15()

    print(
        "M15:",
        (
            f"OK ({len(m15)} candles)"
            if m15 is not None
            else "NO DATA"
        ),
    )

    print(
        "\n--- STATUS ---"
    )

    print(
        market_status()
    )

    print(
        "\n--- CACHE TEST ---"
    )

    m5_cached = get_xau_m5()

    print(
        "M5 cached:",
        (
            f"OK ({len(m5_cached)} candles)"
            if m5_cached is not None
            else "NO DATA"
        ),
    )

    print(
        "\n=================================================="
    )

    print(
        "TEST COMPLETE"
    )

    print(
        "=================================================="
    )
