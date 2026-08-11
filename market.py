```python
# -*- coding: utf-8 -*-

"""
MEHDI GOLD AI PRO V5
LSE PRIMARY + TWELVE DATA BACKUP + GOLD API LAST FALLBACK

XAU/USD ONLY
M5 ENTRY
M15 CONFIRMATION

MAIN INTERFACE:
    get_data("XAU/USD", "5min")
    get_data("XAU/USD", "15min")
"""

import os
import json
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests


# ============================================================
# CONFIG
# ============================================================

SYMBOL = "XAU/USD"

LSE_API_KEY = os.getenv("LSE_API_KEY", "").strip()
TWELVE_API_KEY = os.getenv("API_KEY", "").strip()

CACHE_FILE = "market_cache.json"

MIN_CANDLES = 220
MAX_CANDLES = 500

REQUEST_TIMEOUT = 15

# Do not hammer APIs
LSE_COOLDOWN = 20
TWELVE_COOLDOWN = 60
GOLD_COOLDOWN = 20

_last_call = {
    "lse_5m": 0.0,
    "lse_15m": 0.0,
    "twelve_5m": 0.0,
    "twelve_15m": 0.0,
    "gold": 0.0,
}


# ============================================================
# TIME
# ============================================================

def utc_now():
    return datetime.now(timezone.utc)


# ============================================================
# CACHE
# ============================================================

def load_cache():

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

        return {
            "5min": data.get("5min", []),
            "15min": data.get("15min", []),
        }

    except Exception as e:

        print(
            f"⚠️ Cache read error: {e}"
        )

        return {
            "5min": [],
            "15min": [],
        }


def save_cache(cache):

    try:

        temp = CACHE_FILE + ".tmp"

        with open(
            temp,
            "w",
            encoding="utf-8",
        ) as f:

            json.dump(
                cache,
                f,
                ensure_ascii=False,
            )

        os.replace(
            temp,
            CACHE_FILE,
        )

    except Exception as e:

        print(
            f"⚠️ Cache save error: {e}"
        )


# ============================================================
# NORMALIZE DATA
# ============================================================

def normalize(df):

    if df is None:
        return None

    if df.empty:
        return None

    df = df.copy()

    # -----------------------------
    # Find time column
    # -----------------------------

    if "time" not in df.columns:

        for candidate in [
            "datetime",
            "date",
            "timestamp",
            "t",
        ]:

            if candidate in df.columns:

                df["time"] = df[candidate]

                break

    if "time" not in df.columns:

        return None

    # -----------------------------
    # Standard OHLC names
    # -----------------------------

    rename_map = {
        "o": "open",
        "h": "high",
        "l": "low",
        "c": "close",
        "v": "volume",
    }

    for old, new in rename_map.items():

        if (
            old in df.columns
            and new not in df.columns
        ):

            df[new] = df[old]

    required = [
        "open",
        "high",
        "low",
        "close",
    ]

    for column in required:

        if column not in df.columns:

            return None

    if "volume" not in df.columns:

        df["volume"] = 0

    # -----------------------------
    # Convert
    # -----------------------------

    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce",
    )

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

    df = df.dropna(
        subset=[
            "time",
            "open",
            "high",
            "low",
            "close",
        ]
    )

    if df.empty:

        return None

    df = (
        df
        .sort_values("time")
        .drop_duplicates(
            subset=["time"]
        )
        .reset_index(drop=True)
    )

    return df[
        [
            "time",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ]
    ]


# ============================================================
# SAVE DATAFRAME TO CACHE
# ============================================================

def save_dataframe(
    cache,
    timeframe,
    df,
):

    if df is None:
        return

    if df.empty:
        return

    df = df.tail(
        MAX_CANDLES
    ).copy()

    records = []

    for _, row in df.iterrows():

        records.append(
            {
                "time": row["time"].isoformat(),

                "open": float(
                    row["open"]
                ),

                "high": float(
                    row["high"]
                ),

                "low": float(
                    row["low"]
                ),

                "close": float(
                    row["close"]
                ),

                "volume": float(
                    row["volume"]
                ),
            }
        )

    cache[timeframe] = records


# ============================================================
# LOAD DATAFRAME FROM CACHE
# ============================================================

def cached_dataframe(
    cache,
    timeframe,
):

    rows = cache.get(
        timeframe,
        [],
    )

    if not rows:
        return None

    try:

        return normalize(
            pd.DataFrame(rows)
        )

    except Exception:

        return None


# ============================================================
# LSE PRIMARY API
# ============================================================

def fetch_lse(interval):

    if not LSE_API_KEY:

        print(
            "⚠️ LSE_API_KEY missing"
        )

        return None

    if interval == "5min":
        lse_tf = "5m"

    elif interval == "15min":
        lse_tf = "15m"

    else:

        return None

    key_name = (
        f"lse_{interval}"
    )

    if (
        time.time()
        - _last_call[key_name]
        < LSE_COOLDOWN
    ):

        return None

    _last_call[key_name] = time.time()

    # Need enough history for:
    # EMA200 + strategy calculations.
    #
    # 5m  -> 3 days gives plenty
    # 15m -> 4 days gives plenty

    days = 4

    start = (
        utc_now()
        - timedelta(days=days)
    )

    start_string = start.strftime(
        "%Y-%m-%d"
    )

    try:

        # Official LSE Python client.
        #
        # Package:
        #     lse-data
        #
        # Import:
        #     from lse import LSE

        from lse import LSE

    except ImportError:

        print(
            "❌ Missing LSE package."
        )

        print(
            "👉 Add this to requirements.txt:"
        )

        print(
            "lse-data"
        )

        return None

    try:

        client = LSE(
            api_key=LSE_API_KEY
        )

        df = client.candles(
            SYMBOL,
            lse_tf,
            start=start_string,
        )

        if df is None:

            return None

        # LSE normally returns pandas
        # DataFrame, but handle lists too.

        if not isinstance(
            df,
            pd.DataFrame,
        ):

            df = pd.DataFrame(df)

        df = normalize(df)

        if df is None:

            print(
                f"⚠️ LSE returned no "
                f"usable {interval} data"
            )

            return None

        if len(df) < MIN_CANDLES:

            print(
                f"⚠️ LSE {interval} "
                f"only {len(df)}/"
                f"{MIN_CANDLES} candles"
            )

            return df

        print(
            f"✅ LSE XAU/USD | "
            f"{interval} | "
            f"{len(df)} candles | "
            f"Last: "
            f"{df['time'].iloc[-1]} | "
            f"Close: "
            f"{df['close'].iloc[-1]}"
        )

        return df.tail(
            MAX_CANDLES
        ).reset_index(
            drop=True
        )

    except Exception as e:

        print(
            f"⚠️ LSE {interval} error: "
            f"{e}"
        )

        return None


# ============================================================
# TWELVE DATA BACKUP
# ============================================================

def fetch_twelve(interval):

    if not TWELVE_API_KEY:

        return None

    key_name = (
        f"twelve_{interval}"
    )

    if (
        time.time()
        - _last_call[key_name]
        < TWELVE_COOLDOWN
    ):

        return None

    _last_call[key_name] = time.time()

    url = (
        "https://api.twelvedata.com/"
        "time_series"
    )

    params = {
        "symbol": SYMBOL,
        "interval": interval,
        "outputsize": 350,
        "apikey": TWELVE_API_KEY,
        "format": "JSON",
    }

    try:

        response = requests.get(
            url,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException as e:

        print(
            f"⚠️ Twelve Data connection "
            f"error: {e}"
        )

        return None

    if response.status_code != 200:

        print(
            f"⚠️ Twelve Data HTTP "
            f"{response.status_code}"
        )

        return None

    try:

        payload = response.json()

    except Exception:

        return None

    if payload.get("code"):

        code = payload.get(
            "code"
        )

        if code == 429:

            print(
                "⏳ Twelve Data 429 "
                "ignored — LSE is primary."
            )

        else:

            print(
                f"⚠️ Twelve Data error "
                f"{code}"
            )

        return None

    values = payload.get(
        "values"
    )

    if not values:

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

        except Exception:

            continue

    if not rows:

        return None

    df = normalize(
        pd.DataFrame(rows)
    )

    if df is not None:

        print(
            f"🔁 Twelve Data backup | "
            f"{interval} | "
            f"{len(df)} candles"
        )

    return df


# ============================================================
# GOLD API LIVE PRICE
# ============================================================

def fetch_gold_price():

    if (
        time.time()
        - _last_call["gold"]
        < GOLD_COOLDOWN
    ):

        return None

    _last_call["gold"] = time.time()

    url = (
        "https://api.gold-api.com/"
        "price/XAU"
    )

    try:

        response = requests.get(
            url,
            timeout=REQUEST_TIMEOUT,
        )

    except requests.RequestException:

        return None

    if response.status_code != 200:

        return None

    try:

        data = response.json()

        return float(
            data["price"]
        )

    except Exception:

        return None


# ============================================================
# GET DATA
# ============================================================

def get_data(
    symbol,
    timeframe="5min",
):

    if symbol != SYMBOL:

        print(
            f"🚫 Unsupported symbol: "
            f"{symbol}"
        )

        return None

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
    # 1 — LSE PRIMARY
    # ========================================================

    df = fetch_lse(
        timeframe
    )

    if (
        df is not None
        and len(df) >= MIN_CANDLES
    ):

        save_dataframe(
            cache,
            timeframe,
            df,
        )

        save_cache(
            cache
        )

        return df

    # ========================================================
    # 2 — TWELVE DATA BACKUP
    # ========================================================

    df = fetch_twelve(
        timeframe
    )

    if (
        df is not None
        and len(df) >= MIN_CANDLES
    ):

        save_dataframe(
            cache,
            timeframe,
            df,
        )

        save_cache(
            cache
        )

        return df.tail(
            MAX_CANDLES
        ).reset_index(
            drop=True
        )

    # ========================================================
    # 3 — CACHE
    # ========================================================

    cached = cached_dataframe(
        cache,
        timeframe,
    )

    if (
        cached is not None
        and len(cached) >= MIN_CANDLES
    ):

        print(
            f"♻️ Local cache | "
            f"{timeframe} | "
            f"{len(cached)} candles"
        )

        return cached.tail(
            MAX_CANDLES
        ).reset_index(
            drop=True
        )

    # ========================================================
    # 4 — GOLD LIVE PRICE
    # ========================================================
    #
    # IMPORTANT:
    # We do NOT manufacture 220
    # historical candles.
    #
    # Gold API is live-price backup only.
    #

    price = fetch_gold_price()

    if price is not None:

        print(
            f"⚠️ Gold live fallback | "
            f"{timeframe} | "
            f"Price: {price}"
        )

    count = (
        0
        if cached is None
        else len(cached)
    )

    print(
        f"⏳ XAU/USD {timeframe}: "
        f"{count}/{MIN_CANDLES} "
        f"historical candles"
    )

    return None


# ============================================================
# SHORTCUTS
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
# TEST
# ============================================================

if __name__ == "__main__":

    print(
        "=========================================="
    )

    print(
        "MEHDI GOLD AI PRO V5"
    )

    print(
        "LSE PRIMARY MARKET DATA"
    )

    print(
        "XAU/USD M5 + M15"
    )

    print(
        "=========================================="
    )

    m5 = get_xau_m5()

    print()

    m15 = get_xau_m15()

    print()

    print(
        "M5:",
        "READY"
        if m5 is not None
        else "NO DATA",
    )

    print(
        "M15:",
        "READY"
        if m15 is not None
        else "NO DATA",
    )
```
