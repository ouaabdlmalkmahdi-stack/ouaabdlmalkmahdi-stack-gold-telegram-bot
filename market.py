import os
from datetime import datetime, timezone

import pandas as pd
import requests

# ============================================================
# MEHDI GOLD AI PRO - XAU/USD ONLY
#
# M5  = entry
# M15 = confirmation
#
# Source: Twelve Data
# ============================================================

INSTRUMENT = "XAU/USD"

TWELVE_DATA_URL = os.getenv(
    "TWELVE_DATA_URL",
    "https://api.twelvedata.com/time_series"
)

# Replit Secret:
# API_KEY = your Twelve Data API key
API_KEY = os.getenv("API_KEY", "").strip()

TF_MAP = {
    "5min": "5min",
    "15min": "15min",
}

MAX_AGE = {
    "5min": 420,     # 7 minutes
    "15min": 1200,   # 20 minutes
}

CACHE_TTL = 5
_cache = {}


# ============================================================
# TIME HELPERS
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


def parse_time(value):
    try:
        dt = pd.to_datetime(value, utc=True, errors="coerce")

        if pd.isna(dt):
            return None

        return dt.to_pydatetime()

    except Exception:
        return None


def is_fresh(df, timeframe):
    if df is None or df.empty:
        return False

    if "time" not in df.columns:
        return False

    last = parse_time(df["time"].iloc[-1])

    if last is None:
        return False

    age = max(
        0,
        (now_utc() - last).total_seconds()
    )

    allowed = MAX_AGE.get(timeframe, 420)

    if age > allowed:
        print(
            f"❌ STALE DATA | {timeframe} | "
            f"{age:.0f}s > {allowed}s"
        )
        return False

    return True


# ============================================================
# TWELVE DATA REQUEST
# ============================================================

def _fetch(timeframe):

    if timeframe not in TF_MAP:
        print(
            f"❌ Unsupported timeframe: {timeframe}"
        )
        return None

    if not API_KEY:
        print(
            "❌ API_KEY is missing"
        )
        return None

    interval = TF_MAP[timeframe]

    params = {
        "symbol": INSTRUMENT,
        "interval": interval,
        "outputsize": 350,
        "apikey": API_KEY,
        "timezone": "UTC",
    }

    try:

        response = requests.get(
            TWELVE_DATA_URL,
            params=params,
            timeout=15,
        )

    except requests.RequestException as e:

        print(
            f"❌ Twelve Data connection error: {e}"
        )

        return None

    if response.status_code != 200:

        print(
            f"❌ Twelve Data HTTP "
            f"{response.status_code}: "
            f"{response.text[:300]}"
        )

        return None

    try:

        payload = response.json()

    except ValueError:

        print(
            "❌ Twelve Data returned invalid JSON"
        )

        return None

    # ========================================================
    # API ERROR HANDLING
    # ========================================================

    if payload.get("status") == "error":

        message = payload.get(
            "message",
            "Unknown Twelve Data error"
        )

        print(
            f"❌ Twelve Data API error: {message}"
        )

        return None

    if "code" in payload and "message" in payload:

        print(
            f"❌ Twelve Data error "
            f"{payload.get('code')}: "
            f"{payload.get('message')}"
        )

        return None

    values = payload.get("values", [])

    if not values:

        print(
            f"❌ Twelve Data: "
            f"no candles | {timeframe}"
        )

        return None

    # ========================================================
    # BUILD DATAFRAME
    # ========================================================

    rows = []

    for candle in values:

        try:

            rows.append({
                "time": candle["datetime"],
                "open": float(candle["open"]),
                "high": float(candle["high"]),
                "low": float(candle["low"]),
                "close": float(candle["close"]),
                "volume": float(
                    candle.get("volume", 0) or 0
                ),
            })

        except (
            KeyError,
            TypeError,
            ValueError
        ):

            continue

    if not rows:

        print(
            f"❌ Twelve Data: "
            f"no valid candles | {timeframe}"
        )

        return None

    df = pd.DataFrame(rows)

    # ========================================================
    # NORMALIZE TIME
    # ========================================================

    df["time"] = pd.to_datetime(
        df["time"],
        utc=True,
        errors="coerce"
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
        .drop_duplicates("time")
        .reset_index(drop=True)
    )

    # ========================================================
    # DATA SIZE CHECK
    # ========================================================

    if len(df) < 220:

        print(
            f"❌ Not enough XAU/USD candles | "
            f"{timeframe} | {len(df)}"
        )

        return None

    # ========================================================
    # PUBLIC FORMAT
    # ========================================================

    df["time"] = df["time"].dt.strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    # ========================================================
    # FRESHNESS CHECK
    # ========================================================

    if not is_fresh(
        df,
        timeframe
    ):

        return None

    print(
        f"✅ Twelve Data XAU/USD | "
        f"{timeframe} | "
        f"{len(df)} candles | "
        f"Last: {df['time'].iloc[-1]} | "
        f"Close: {df['close'].iloc[-1]}"
    )

    return df


# ============================================================
# PUBLIC PROJECT INTERFACE
# ============================================================

def get_data(
    symbol,
    timeframe="5min"
):
    """
    Existing project interface.

    Only XAU/USD is accepted.
    """

    if symbol != "XAU/USD":

        print(
            f"🚫 SYMBOL BLOCKED | "
            f"{symbol} | XAU/USD only"
        )

        return None

    key = (
        symbol,
        timeframe
    )

    cached = _cache.get(key)

    if cached:

        df, saved = cached

        age = (
            now_utc() - saved
        ).total_seconds()

        if (
            age < CACHE_TTL
            and is_fresh(
                df,
                timeframe
            )
        ):

            return df

    df = _fetch(timeframe)

    if df is not None:

        _cache[key] = (
            df,
            now_utc()
        )

    return df


# ============================================================
# XAU/USD M5
# ============================================================

def get_xau_m5():

    return get_data(
        "XAU/USD",
        "5min"
    )


# ============================================================
# XAU/USD M15
# ============================================================

def get_xau_m15():

    return get_data(
        "XAU/USD",
        "15min"
    )


# ============================================================
# DIRECT TEST
# ============================================================

if __name__ == "__main__":

    print(
        "=== MEHDI GOLD AI PRO | "
        "Twelve Data XAU/USD ==="
    )

    if not API_KEY:

        print(
            "❌ Set API_KEY first"
        )

        raise SystemExit(1)

    print(
        "\n🔎 Testing XAU/USD M5..."
    )

    m5 = get_xau_m5()

    print(
        "M5:",
        "OK" if m5 is not None
        else "NO DATA"
    )

    print(
        "\n🔎 Testing XAU/USD M15..."
    )

    m15 = get_xau_m15()

    print(
        "M15:",
        "OK" if m15 is not None
        else "NO DATA"
    )

    print(
        "\n=== TEST FINISHED ==="
    )
