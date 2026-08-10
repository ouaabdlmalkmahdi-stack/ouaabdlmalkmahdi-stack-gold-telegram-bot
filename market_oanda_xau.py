import os
from datetime import datetime, timezone

import pandas as pd
import requests

# ============================================================
# MEHDI GOLD AI PRO - XAU/USD ONLY
# M5 = entry | M15 = confirmation
# Source: OANDA v20 candles
# ============================================================

INSTRUMENT = "XAU_USD"
OANDA_URL = os.getenv(
    "OANDA_URL",
    "https://api-fxtrade.oanda.com"
)

# For demo/sandbox use:
# OANDA_URL=https://api-fxpractice.oanda.com

TOKEN = os.getenv("OANDA_TOKEN", "").strip()
ACCOUNT_ID = os.getenv("OANDA_ACCOUNT_ID", "").strip()

TF_MAP = {
    "5min": "M5",
    "15min": "M15",
}

MAX_AGE = {
    "5min": 420,    # 7 min max for completed M5 candle
    "15min": 1200,  # 20 min max for completed M15 candle
}

CACHE_TTL = 5
_cache = {}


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

    last = parse_time(df["time"].iloc[-1])
    if last is None:
        return False

    age = max(0, (now_utc() - last).total_seconds())
    allowed = MAX_AGE.get(timeframe, 420)

    if age > allowed:
        print(
            f"❌ STALE DATA | {timeframe} | "
            f"{age:.0f}s > {allowed}s"
        )
        return False

    return True


def _headers():
    return {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/json",
    }


def _fetch(timeframe):
    if timeframe not in TF_MAP:
        print(f"❌ Unsupported timeframe: {timeframe}")
        return None

    if not TOKEN:
        print("❌ OANDA_TOKEN is missing")
        return None

    granularity = TF_MAP[timeframe]
    url = f"{OANDA_URL}/v3/instruments/{INSTRUMENT}/candles"

    params = {
        "granularity": granularity,
        "count": 350,
        "price": "M",
    }

    try:
        response = requests.get(
            url,
            headers=_headers(),
            params=params,
            timeout=15,
        )
    except requests.RequestException as e:
        print(f"❌ OANDA connection error: {e}")
        return None

    if response.status_code != 200:
        print(
            f"❌ OANDA HTTP {response.status_code}: "
            f"{response.text[:250]}"
        )
        return None

    try:
        payload = response.json()
    except ValueError:
        print("❌ OANDA returned invalid JSON")
        return None

    candles = payload.get("candles", [])
    if not candles:
        print(f"❌ OANDA: no candles | {timeframe}")
        return None

    rows = []

    for candle in candles:
        # OANDA tells us directly whether a candle is complete.
        if not candle.get("complete", False):
            continue

        mid = candle.get("mid")
        if not mid:
            continue

        try:
            rows.append({
                "time": candle["time"],
                "open": float(mid["o"]),
                "high": float(mid["h"]),
                "low": float(mid["l"]),
                "close": float(mid["c"]),
                "volume": float(candle.get("volume", 0)),
            })
        except (KeyError, TypeError, ValueError):
            continue

    if not rows:
        print(f"❌ OANDA: no completed candles | {timeframe}")
        return None

    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(
        df["time"], utc=True, errors="coerce"
    )
    df = df.dropna(subset=[
        "time", "open", "high", "low", "close"
    ])
    df = df.sort_values("time").drop_duplicates(
        "time"
    ).reset_index(drop=True)

    if len(df) < 220:
        print(
            f"❌ Not enough XAU/USD candles | "
            f"{timeframe} | {len(df)}"
        )
        return None

    # Keep the public format used by the existing strategy.
    df["time"] = df["time"].dt.strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    if not is_fresh(df, timeframe):
        return None

    print(
        f"✅ OANDA XAU/USD | {timeframe} | "
        f"{len(df)} candles | "
        f"Last: {df['time'].iloc[-1]} | "
        f"Close: {df['close'].iloc[-1]}"
    )

    return df


def get_data(symbol, timeframe="5min"):
    """
    Existing project interface.
    Only XAU/USD is accepted.
    """
    if symbol != "XAU/USD":
        print(f"🚫 SYMBOL BLOCKED | {symbol} | XAU/USD only")
        return None

    key = (symbol, timeframe)
    cached = _cache.get(key)

    if cached:
        df, saved = cached
        age = (now_utc() - saved).total_seconds()
        if age < CACHE_TTL and is_fresh(df, timeframe):
            return df

    df = _fetch(timeframe)

    if df is not None:
        _cache[key] = (df, now_utc())

    return df


def get_xau_m5():
    return get_data("XAU/USD", "5min")


def get_xau_m15():
    return get_data("XAU/USD", "15min")


if __name__ == "__main__":
    print("=== MEHDI GOLD AI PRO | OANDA XAU/USD ===")

    if not TOKEN:
        print("❌ Set OANDA_TOKEN first")
        raise SystemExit(1)

    m5 = get_xau_m5()
    m15 = get_xau_m15()

    print(
        "M5:",
        "OK" if m5 is not None else "NO DATA"
    )
    print(
        "M15:",
        "OK" if m15 is not None else "NO DATA"
    )
