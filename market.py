# -*- coding: utf-8 -*-

import time
import requests
import pandas as pd

SYMBOL = "XAU/USD"

BASE_URL = "https://xaus.com/api/v1/intraday"

REQUEST_TIMEOUT = 20

# XAUS provides up to 48h of intraday data.
HOURS = 48

CACHE_SECONDS = 60

_RAW_CACHE = None
_RAW_CACHE_TIME = 0.0


def _parse_timestamp(value):

    try:

        # Numeric timestamp
        if isinstance(value, (int, float)):

            ts = float(value)

            if ts >= 1e18:
                dt = pd.to_datetime(
                    ts,
                    unit="ns",
                    utc=True
                )

            elif ts >= 1e15:
                dt = pd.to_datetime(
                    ts,
                    unit="us",
                    utc=True
                )

            elif ts >= 1e12:
                dt = pd.to_datetime(
                    ts,
                    unit="ms",
                    utc=True
                )

            elif ts >= 1e9:
                dt = pd.to_datetime(
                    ts,
                    unit="s",
                    utc=True
                )

            else:
                return None

        else:

            text = str(value).strip()

            # Numeric string
            try:

                ts = float(text)

                if ts >= 1e18:
                    dt = pd.to_datetime(
                        ts,
                        unit="ns",
                        utc=True
                    )

                elif ts >= 1e15:
                    dt = pd.to_datetime(
                        ts,
                        unit="us",
                        utc=True
                    )

                elif ts >= 1e12:
                    dt = pd.to_datetime(
                        ts,
                        unit="ms",
                        utc=True
                    )

                elif ts >= 1e9:
                    dt = pd.to_datetime(
                        ts,
                        unit="s",
                        utc=True
                    )

                else:
                    return None

            except ValueError:

                dt = pd.to_datetime(
                    text,
                    utc=True,
                    errors="coerce"
                )

        if pd.isna(dt):
            return None

        # Never accept obviously invalid old dates.
        if dt.year < 2020:
            return None

        return dt

    except Exception:

        return None


def _fetch_raw():

    global _RAW_CACHE
    global _RAW_CACHE_TIME

    now = time.time()

    if (
        _RAW_CACHE is not None
        and now - _RAW_CACHE_TIME < CACHE_SECONDS
    ):

        return _RAW_CACHE.copy()

    params = {
        "symbol": "xau",
        "hours": HOURS
    }

    try:

        response = requests.get(
            BASE_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
            headers={
                "Accept": "application/json",
                "User-Agent":
                    "MEHDI-GOLD-AI-PRO-V6"
            }
        )

    except requests.RequestException as exc:

        print(
            f"❌ XAUS request error: {exc}"
        )

        return _RAW_CACHE.copy() \
            if _RAW_CACHE is not None \
            else None

    if response.status_code != 200:

        print(
            f"❌ XAUS HTTP "
            f"{response.status_code}"
        )

        return _RAW_CACHE.copy() \
            if _RAW_CACHE is not None \
            else None

    try:

        data = response.json()

    except ValueError:

        print(
            "❌ XAUS invalid JSON"
        )

        return None

    points = data.get("points")

    if not points:

        print(
            "❌ XAUS returned no points"
        )

        return None

    rows = []

    for point in points:

        if not isinstance(point, dict):
            continue

        timestamp = (
            point.get("t")
            if point.get("t") is not None
            else point.get("time")
        )

        price = (
            point.get("p")
            if point.get("p") is not None
            else point.get("price")
        )

        if timestamp is None:
            continue

        if price is None:
            continue

        try:

            price = float(price)

        except (
            TypeError,
            ValueError
        ):

            continue

        dt = _parse_timestamp(
            timestamp
        )

        if dt is None:
            continue

        rows.append({
            "datetime": dt,
            "price": price
        })

    if not rows:

        print(
            "❌ Could not parse XAUS points"
        )

        return None

    df = pd.DataFrame(rows)

    df = df.dropna(
        subset=[
            "datetime",
            "price"
        ]
    )

    df = df.sort_values(
        "datetime"
    )

    df = df.drop_duplicates(
        subset=["datetime"],
        keep="last"
    )

    df = df.set_index(
        "datetime"
    )

    # Final safety check.
    df = df[
        df.index.year >= 2020
    ]

    if df.empty:

        print(
            "❌ All XAUS timestamps invalid"
        )

        return None

    _RAW_CACHE = df.copy()
    _RAW_CACHE_TIME = now

    print(
        f"✅ XAUS XAU/USD | "
        f"{len(df)} raw points | "
        f"Last: {df.index[-1]} | "
        f"Price: "
        f"{df['price'].iloc[-1]:.2f}"
    )

    return df


def _make_candles(
    raw,
    interval
):

    if raw is None or raw.empty:
        return None

    if interval in (
        "5min",
        "5m"
    ):

        rule = "5min"

    elif interval in (
        "15min",
        "15m"
    ):

        rule = "15min"

    else:

        print(
            f"❌ Unsupported interval: "
            f"{interval}"
        )

        return None

    df = raw["price"].resample(
        rule,
        label="right",
        closed="right"
    ).ohlc()

    df = df.dropna(
        subset=[
            "open",
            "high",
            "low",
            "close"
        ]
    )

    # V6 expects volume.
    # XAUS spot feed does not provide
    # exchange volume.
    df["volume"] = 0.0

    df = df.sort_index()

    return df


def get_data(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350
):

    if str(symbol).upper() not in (
        "XAU/USD",
        "XAUUSD"
    ):

        print(
            f"❌ Unsupported symbol: "
            f"{symbol}"
        )

        return None

    raw = _fetch_raw()

    if raw is None:

        print(
            f"❌ No data | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    df = _make_candles(
        raw,
        interval
    )

    if df is None or df.empty:

        print(
            f"❌ No candles | "
            f"{symbol} | "
            f"{interval}"
        )

        return None

    try:

        outputsize = int(
            outputsize
        )

    except Exception:

        outputsize = 350

    if len(df) > outputsize:

        df = df.iloc[
            -outputsize:
        ].copy()

    print(
        f"✅ XAUS XAU/USD | "
        f"{interval} | "
        f"{len(df)} candles | "
        f"Last: {df.index[-1]} | "
        f"Close: "
        f"{df['close'].iloc[-1]:.2f}"
    )

    return df


def get_candles(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350
):

    return get_data(
        symbol,
        interval,
        outputsize
    )


def get_market_data(
    symbol=SYMBOL,
    interval="5min",
    outputsize=350
):

    return get_data(
        symbol,
        interval,
        outputsize
    )


def get_price(
    symbol=SYMBOL
):

    df = get_data(
        symbol,
        "5min",
        10
    )

    if df is None or df.empty:
        return None

    return float(
        df["close"].iloc[-1]
    )


def clear_cache():

    global _RAW_CACHE
    global _RAW_CACHE_TIME

    _RAW_CACHE = None
    _RAW_CACHE_TIME = 0.0

    print(
        "🧹 XAUS cache cleared"
    )


if __name__ == "__main__":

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

    if df5 is not None:

        print(
            f"✅ M5: "
            f"{len(df5)} candles"
        )

    else:

        print(
            "❌ M5 FAILED"
        )

    if df15 is not None:

        print(
            f"✅ M15: "
            f"{len(df15)} candles"
        )

    else:

        print(
            "❌ M15 FAILED"
        )

    print(
        "=" * 60
    )
