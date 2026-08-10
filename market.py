```python
# market.py
# MEHDI GOLD AI PRO
# XAU/USD: 5min entry + 15min confirmation

import time
from datetime import datetime, timezone

import pandas as pd

try:
    import yfinance as yf
except ImportError:
    yf = None


# =========================================================
# SETTINGS
# =========================================================

SYMBOL_MAP = {
    "XAU/USD": "GC=F",       # Gold Futures
    "GBP/USD": "GBPUSD=X",
}

TF_MAP = {
    "5min": ("5d", "5m"),
    "15min": ("5d", "15m"),
}

CACHE_TTL = {
    "5min": 45,
    "15min": 90,
}

MIN_CANDLES = 220

_cache = {}


# =========================================================
# HELPERS
# =========================================================

def _now():
    return datetime.now(timezone.utc)


def _clean_data(hist, timeframe):
    if hist is None or hist.empty:
        return None

    # Yahoo may return MultiIndex columns
    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    required = ["Open", "High", "Low", "Close"]

    if not all(col in hist.columns for col in required):
        print("❌ Yahoo: missing OHLC columns")
        return None

    df = pd.DataFrame({
        "open": hist["Open"],
        "high": hist["High"],
        "low": hist["Low"],
        "close": hist["Close"],
    })

    if "Volume" in hist.columns:
        df["volume"] = hist["Volume"]
    else:
        df["volume"] = 0

    # Convert index to UTC
    try:
        idx = pd.to_datetime(hist.index, utc=True)
        df["time"] = idx
    except Exception:
        df["time"] = pd.to_datetime(
            hist.index,
            errors="coerce",
            utc=True
        )

    # Numeric conversion
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

    df = df.dropna(
        subset=["open", "high", "low", "close"]
    )

    df = df.sort_values("time")
    df = df.drop_duplicates("time")
    df = df.reset_index(drop=True)

    # -----------------------------------------------------
    # REMOVE OPEN CANDLE
    # -----------------------------------------------------

    if len(df) > 2:
        last_time = df["time"].iloc[-1]
        now = _now()

        minutes = 5 if timeframe == "5min" else 15

        candle_age = (
            now - last_time
        ).total_seconds()

        # Current candle is normally not complete
        if candle_age < minutes * 60:
            df = df.iloc[:-1].reset_index(drop=True)
            print(
                f"⏳ OPEN CANDLE REMOVED | {timeframe}"
            )

    # -----------------------------------------------------
    # DATA AGE CHECK
    # -----------------------------------------------------

    if not df.empty:
        last_time = df["time"].iloc[-1]

        age = (
            _now() - last_time
        ).total_seconds()

        max_age = (
            10 * 60
            if timeframe == "5min"
            else 25 * 60
        )

        if age > max_age:
            print(
                f"⚠️ OLD DATA | {timeframe} | "
                f"{age:.0f}s"
            )

    return df


# =========================================================
# FETCH YAHOO
# =========================================================

def _fetch_yahoo(symbol, timeframe):
    if yf is None:
        print(
            "❌ yfinance is not installed"
        )
        return None

    ticker = SYMBOL_MAP.get(
        symbol,
        symbol
    )

    period, interval = TF_MAP.get(
        timeframe,
        ("5d", "5m")
    )

    try:
        print(
            f"📡 Yahoo: {symbol} | "
            f"{timeframe}"
        )

        hist = yf.download(
            ticker,
            period=period,
            interval=interval,
            progress=False,
            auto_adjust=False,
            threads=False,
        )

        df = _clean_data(
            hist,
            timeframe
        )

        if df is None:
            return None

        if len(df) < MIN_CANDLES:
            print(
                f"⚠️ {symbol} {timeframe}: "
                f"{len(df)} candles"
            )

        return df

    except Exception as e:
        print(
            f"❌ Yahoo error "
            f"{symbol} {timeframe}: {e}"
        )
        return None


# =========================================================
# MAIN GET DATA
# =========================================================

def get_data(symbol, timeframe="5min"):
    """
    XAU/USD:
        5min  = entry
        15min = confirmation
    """

    if timeframe not in TF_MAP:
        print(
            f"❌ Unsupported timeframe: "
            f"{timeframe}"
        )
        return None

    if symbol not in SYMBOL_MAP:
        print(
            f"❌ Unsupported symbol: {symbol}"
        )
        return None

    cache_key = f"{symbol}_{timeframe}"
    now = time.time()

    # -----------------------------------------------------
    # CACHE
    # -----------------------------------------------------

    if cache_key in _cache:
        df, timestamp = _cache[cache_key]

        age = now - timestamp

        if age < CACHE_TTL[timeframe]:
            return df.copy()

    # -----------------------------------------------------
    # FETCH
    # -----------------------------------------------------

    df = _fetch_yahoo(
        symbol,
        timeframe
    )

    if df is None or df.empty:
        print(
            f"{symbol}: No Data | {timeframe}"
        )
        return None

    # -----------------------------------------------------
    # CACHE
    # -----------------------------------------------------

    _cache[cache_key] = (
        df.copy(),
        now
    )

    print(
        f"✅ {symbol} | {timeframe} | "
        f"{len(df)} candles | "
        f"Last: {df['time'].iloc[-1]}"
    )

    return df


# =========================================================
# TEST
# =========================================================

if __name__ == "__main__":

    print("=" * 50)
    print("MEHDI GOLD AI PRO - MARKET TEST")
    print("=" * 50)

    df5 = get_data(
        "XAU/USD",
        "5min"
    )

    df15 = get_data(
        "XAU/USD",
        "15min"
    )

    if df5 is not None:
        print(
            f"✅ 5min OK: "
            f"{len(df5)} candles"
        )
        print(
            f"💰 Last 5min price: "
            f"{df5['close'].iloc[-1]:.2f}"
        )
    else:
        print("❌ 5min FAILED")

    if df15 is not None:
        print(
            f"✅ 15min OK: "
            f"{len(df15)} candles"
        )
        print(
            f"💰 Last 15min price: "
            f"{df15['close'].iloc[-1]:.2f}"
        )
    else:
        print("❌ 15min FAILED")

    print("=" * 50)
```
