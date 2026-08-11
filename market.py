# -*- coding: utf-8 -*-

"""
MEHDI GOLD AI PRO - DUAL API MARKET DATA

PRIMARY:
    Twelve Data
    - XAU/USD
    - M5 + M15 OHLC
    - Uses existing API_KEY

FALLBACK:
    Gold API
    - XAU live spot price
    - No API key required
    - https://api.gold-api.com/price/XAU
    - Builds M5/M15 candles locally from live prices

IMPORTANT:
    Gold API's free real-time endpoint is a PRICE endpoint, not a
    historical M5/M15 OHLC feed. Therefore, when Twelve Data is
    unavailable, this module preserves the last good Twelve Data
    history and extends it with locally-built candles.

If the process starts with BOTH providers unavailable and there is
no local cache, there will not be enough historical candles for the
strategy until the fallback has warmed up.
"""

import json
import os
import time
from datetime import datetime, timezone, timedelta

import pandas as pd
import requests


# ============================================================
# SETTINGS
# ============================================================

SYMBOL = "XAU/USD"

TWELVE_URL = os.getenv(
    "TWELVE_DATA_URL",
    "https://api.twelvedata.com/time_series",
).strip()

GOLD_API_URL = os.getenv(
    "GOLD_API_URL",
    "https://api.gold-api.com/price/XAU",
).strip()

API_KEY = os.getenv("API_KEY", "").strip()

OUTPUT_SIZE = 350
REQUEST_TIMEOUT = 12

# Twelve Data is intentionally queried infrequently.
REFRESH_TTL = {
    "5min": 300,
    "15min": 900,
}

# Gold API live price is sampled at most once per minute.
GOLD_PRICE_TTL = 50

# Local cache survives normal process restarts if the platform keeps
# the application filesystem. It is not a replacement for a database.
CACHE_FILE = os.getenv(
    "MARKET_CACHE_FILE",
    "market_cache.json",
)

# Twelve Data temporary cooldown.
TWELVE_COOLDOWN = 15 * 60

# ============================================================
# RUNTIME STATE
# ============================================================

_cache = {}
_last_api_fetch = {}
_twelve_cooldown_until = 0.0

_last_gold_price = None
_last_gold_price_time = 0.0

_session = requests.Session()


# ============================================================
# TIME
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


def _utc_floor(dt, minutes):
    dt = dt.astimezone(timezone.utc)
    minute = (dt.minute // minutes) * minutes
    return dt.replace(
        minute=minute,
        second=0,
        microsecond=0,
    )


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def _seconds_until_next_day():
    now = now_utc()
    nxt = (now + timedelta(days=1)).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    return max(1, int((nxt - now).total_seconds()))


# ============================================================
# LOCAL CACHE
# ============================================================

def _load_disk_cache():
    global _cache

    try:
        if not os.path.exists(CACHE_FILE):
            return

        with open(
            CACHE_FILE,
            "r",
            encoding="utf-8",
        ) as fh:
            payload = json.load(fh)

        for timeframe in ("5min", "15min"):
            rows = payload.get(timeframe)

            if not rows:
                continue

            df = pd.DataFrame(rows)

            if df.empty:
                continue

            required = [
                "time",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ]

            if not all(
                column in df.columns
                for column in required
            ):
                continue

            df["time"] = pd.to_datetime(
                df["time"],
                utc=True,
                errors="coerce",
            )

            for column in (
                "open",
                "high",
                "low",
                "close",
                "volume",
            ):
                df[column] = pd.to_numeric(
                    df[column],
                    errors="coerce",
                )

            df = (
                df.dropna(
                    subset=[
                        "time",
                        "open",
                        "high",
                        "low",
                        "close",
                    ]
                )
                .sort_values("time")
                .drop_duplicates("time")
                .tail(OUTPUT_SIZE)
                .reset_index(drop=True)
            )

            if len(df) >= 1:
                _cache[timeframe] = (
                    df,
                    time.time(),
                )

        if _cache:
            print("💾 Local market cache loaded")

    except Exception as exc:
        print(f"⚠️ Cache load skipped: {exc}")


def _save_disk_cache():
    try:
        payload = {}

        for timeframe, item in _cache.items():
            df = item[0].copy()

            if df.empty:
                continue

            df = df.tail(OUTPUT_SIZE)

            export = df.copy()
            export["time"] = pd.to_datetime(
                export["time"],
                utc=True,
                errors="coerce",
            ).dt.strftime("%Y-%m-%d %H:%M:%S")

            payload[timeframe] = export.to_dict(
                orient="records"
            )

        tmp = CACHE_FILE + ".tmp"

        with open(
            tmp,
            "w",
            encoding="utf-8",
        ) as fh:
            json.dump(
                payload,
                fh,
                ensure_ascii=False,
            )

        os.replace(tmp, CACHE_FILE)

    except Exception as exc:
        print(f"⚠️ Cache save skipped: {exc}")


_load_disk_cache()


# ============================================================
# VALIDATION
# ============================================================

def _normalise_df(df):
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
                df[column] = 0.0
            else:
                return None

    df = df.copy()

    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce",
    )

    for column in (
        "open",
        "high",
        "low",
        "close",
        "volume",
    ):
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce",
        )

    df = (
        df.dropna(
            subset=[
                "time",
                "open",
                "high",
                "low",
                "close",
            ]
        )
        .sort_values("time")
        .drop_duplicates("time")
        .tail(OUTPUT_SIZE)
        .reset_index(drop=True)
    )

    if df.empty:
        return None

    return df


def _is_recent_enough(df, timeframe):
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
        now_utc() - last.to_pydatetime()
    ).total_seconds()

    # Allow some tolerance around candle boundaries.
    limit = 20 * 60 if timeframe == "5min" else 45 * 60

    return age <= limit


# ============================================================
# TWELVE DATA PRIMARY
# ============================================================

def _twelve_limit_active():
    return time.time() < _twelve_cooldown_until


def _set_twelve_cooldown():
    global _twelve_cooldown_until

    _twelve_cooldown_until = (
        time.time() + TWELVE_COOLDOWN
    )

    print(
        "⏳ Twelve Data paused for "
        f"{TWELVE_COOLDOWN // 60} minutes"
    )


def _twelve_get(timeframe):
    if not API_KEY:
        print("⚠️ Twelve Data API_KEY missing")
        return None

    if _twelve_limit_active():
        return None

    last = _last_api_fetch.get(timeframe, 0.0)
    ttl = REFRESH_TTL.get(timeframe, 300)

    if time.time() - last < ttl:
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
            TWELVE_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        print(f"⚠️ Twelve Data connection error: {exc}")
        _set_twelve_cooldown()
        return None

    _last_api_fetch[timeframe] = time.time()

    if response.status_code == 429:
        print(
            "🚫 Twelve Data HTTP 429 | "
            f"{response.text[:350]}"
        )
        _set_twelve_cooldown()
        return None

    if response.status_code != 200:
        print(
            f"⚠️ Twelve Data HTTP {response.status_code} | "
            f"{response.text[:350]}"
        )
        return None

    try:
        payload = response.json()
    except ValueError:
        print("⚠️ Twelve Data invalid JSON")
        return None

    if payload.get("status") == "error":
        message = payload.get(
            "message",
            "unknown error",
        )

        print(
            f"⚠️ Twelve Data API error | {message}"
        )

        lower = str(message).lower()

        if (
            "credits" in lower
            or "daily limit" in lower
            or "run out" in lower
            or "429" in lower
        ):
            _set_twelve_cooldown()

        return None

    values = payload.get("values", [])

    if not values:
        print(
            f"⚠️ Twelve Data returned no values | {timeframe}"
        )
        return None

    rows = []

    for item in values:
        try:
            rows.append(
                {
                    "time": item["datetime"],
                    "open": float(item["open"]),
                    "high": float(item["high"]),
                    "low": float(item["low"]),
                    "close": float(item["close"]),
                    "volume": float(
                        item.get("volume", 0) or 0
                    ),
                }
            )
        except (
            KeyError,
            TypeError,
            ValueError,
        ):
            continue

    df = _normalise_df(
        pd.DataFrame(rows)
    )

    if df is None or len(df) < 220:
        print(
            f"⚠️ Twelve Data insufficient candles | "
            f"{timeframe} | "
            f"{0 if df is None else len(df)}"
        )
        return None

    _cache[timeframe] = (
        df.copy(),
        time.time(),
    )

    _save_disk_cache()

    print(
        f"✅ Twelve Data PRIMARY | XAU/USD | "
        f"{timeframe} | {len(df)} candles | "
        f"Last: {_iso(pd.to_datetime(df['time'].iloc[-1], utc=True))} | "
        f"Close: {df['close'].iloc[-1]:.5f}"
    )

    return df


# ============================================================
# GOLD API FALLBACK - LIVE PRICE
# ============================================================

def _gold_api_price():
    """
    Fetch live XAU/USD spot price.

    Gold API's free endpoint is a live PRICE endpoint.
    We use it to extend the last known OHLC history locally.
    """

    global _last_gold_price
    global _last_gold_price_time

    if (
        _last_gold_price is not None
        and time.time() - _last_gold_price_time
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
            f"❌ Gold API connection error: {exc}"
        )
        return None

    if response.status_code != 200:
        print(
            f"❌ Gold API HTTP {response.status_code}: "
            f"{response.text[:250]}"
        )
        return None

    try:
        data = response.json()
    except ValueError:
        print("❌ Gold API invalid JSON")
        return None

    try:
        price = float(data["price"])
    except (
        KeyError,
        TypeError,
        ValueError,
    ):
        print(
            "❌ Gold API returned no valid XAU price"
        )
        return None

    if not (500 < price < 10000):
        print(
            f"❌ Gold API suspicious XAU price: {price}"
        )
        return None

    _last_gold_price = price
    _last_gold_price_time = time.time()

    return price


def _append_fallback_candle(timeframe, price):
    """
    Extend cached Twelve Data history using the live XAU price.

    We aggregate the sampled price into the current M5 or M15
    candle. Only completed candles are returned to the strategy.
    """

    minutes = 5 if timeframe == "5min" else 15
    now = now_utc()

    bucket = _utc_floor(
        now,
        minutes,
    )

    item = _cache.get(timeframe)

    if item:
        df = item[0].copy()
    else:
        df = pd.DataFrame(
            columns=[
                "time",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ]
        )

    df = _normalise_df(df)

    if df is None:
        df = pd.DataFrame(
            columns=[
                "time",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ]
        )

    bucket_text = _iso(bucket)

    if not df.empty:
        mask = (
            df["time"].dt.strftime(
                "%Y-%m-%d %H:%M:%S"
            ) == bucket_text
        )
    else:
        mask = pd.Series(
            dtype=bool
        )

    if mask.any():
        idx = df.index[mask][0]

        df.at[idx, "high"] = max(
            float(df.at[idx, "high"]),
            price,
        )

        df.at[idx, "low"] = min(
            float(df.at[idx, "low"]),
            price,
        )

        df.at[idx, "close"] = price

    else:
        row = {
            "time": bucket,
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": 0.0,
        }

        df = pd.concat(
            [
                df,
                pd.DataFrame([row]),
            ],
            ignore_index=True,
        )

    df = _normalise_df(df)

    _cache[timeframe] = (
        df,
        time.time(),
    )

    # Save only occasionally to avoid excessive filesystem writes.
    _save_disk_cache()

    # Do not expose the current incomplete candle.
    completed_before = bucket

    result = df[
        pd.to_datetime(
            df["time"],
            utc=True,
        ) < completed_before
    ].copy()

    result = result.tail(
        OUTPUT_SIZE
    ).reset_index(drop=True)

    if len(result) < 220:
        print(
            f"⚠️ Gold API fallback warming | "
            f"{timeframe} | "
            f"{len(result)}/220 completed candles"
        )
        return None

    print(
        f"🟡 Gold API FALLBACK | XAU/USD | "
        f"{timeframe} | "
        f"{len(result)} candles | "
        f"Last: {_iso(pd.to_datetime(result['time'].iloc[-1], utc=True))} | "
        f"Close: {result['close'].iloc[-1]:.5f}"
    )

    return result


def _gold_fallback(timeframe):
    price = _gold_api_price()

    if price is None:
        return None

    return _append_fallback_candle(
        timeframe,
        price,
    )


# ============================================================
# PUBLIC INTERFACE
# ============================================================

def get_data(symbol, timeframe="5min"):
    """
    Existing project interface.

    Main.py can continue using:
        from market import get_data

        get_data("XAU/USD", "5min")
        get_data("XAU/USD", "15min")
    """

    if symbol != SYMBOL:
        print(
            f"🚫 SYMBOL BLOCKED | {symbol} | "
            "XAU/USD only"
        )
        return None

    if timeframe not in (
        "5min",
        "15min",
    ):
        print(
            f"❌ Unsupported timeframe: {timeframe}"
        )
        return None

    # 1) If the Twelve Data refresh TTL has not expired,
    # return the latest cached history immediately.
    item = _cache.get(timeframe)

    if item:
        df, saved_at = item
        age = time.time() - saved_at
        ttl = REFRESH_TTL[timeframe]

        if age < ttl and len(df) >= 220:
            print(
                f"♻️ Cached PRIMARY/FALLBACK | "
                f"{timeframe} | age {age:.0f}s"
            )
            return df.copy()

    # 2) Try Twelve Data first.
    primary = _twelve_get(timeframe)

    if primary is not None:
        return primary.copy()

    # 3) Twelve Data unavailable -> Gold API fallback.
    fallback = _gold_fallback(timeframe)

    if fallback is not None:
        return fallback.copy()

    # 4) Last-resort recent cache.
    item = _cache.get(timeframe)

    if item:
        df, saved_at = item
        age = time.time() - saved_at

        if age <= 45 * 60 and len(df) >= 220:
            print(
                f"♻️ Emergency cached data | "
                f"{timeframe} | age {age:.0f}s"
            )
            return df.copy()

    return None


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
# SELF TEST
# ============================================================

if __name__ == "__main__":
    print(
        "=== MEHDI GOLD AI PRO | DUAL API TEST ==="
    )

    print("\n--- M5 ---")
    m5 = get_xau_m5()

    print(
        "M5:",
        "OK" if m5 is not None else "NO DATA",
    )

    print("\n--- M15 ---")
    m15 = get_xau_m15()

    print(
        "M15:",
        "OK" if m15 is not None else "NO DATA",
    )

    print("\n--- SECOND CALL / CACHE ---")
    m5b = get_xau_m5()

    print(
        "M5 cached:",
        "OK" if m5b is not None else "NO DATA",
    )

    print("\n=== DUAL API TEST COMPLETE ===")
