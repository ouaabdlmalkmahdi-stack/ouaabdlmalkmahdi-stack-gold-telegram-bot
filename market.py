import requests
import pandas as pd
import time
import os
from datetime import datetime

from config import API_KEY, TIMEFRAME

BASE_URL = "https://api.twelvedata.com/time_series"

# =====================================================
# YAHOO FINANCE - Symbol Mapping
# =====================================================
# PAXG (Pax Gold) = spot gold proxy (XAU/USD)
# GBPUSD=X = GBP/USD forex pair

YF_SYMBOL_MAP = {
    "XAU/USD": "PAXG-USD",
    "GBP/USD": "GBPUSD=X",
}

# Timeframe mapping: Yahoo (period, interval)
TF_MAP = {
    "5min": ("5d", "5m"),
    "15min": ("5d", "15m"),
    "1h": ("1mo", "1h"),
    "1day": ("3mo", "1d"),
}

try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    YF_AVAILABLE = False


# =====================================================
# CACHE - Reduce API calls
# =====================================================
_cache = {}
CACHE_TTL = 60  # 1 minute


def get_data_yahoo(symbol, timeframe="5min"):
    """Fetch data from Yahoo Finance for the appropriate symbol."""

    if not YF_AVAILABLE:
        print("yfinance not installed")
        return None

    period, interval = TF_MAP.get(timeframe, ("5d", "5m"))

    # Map our symbol to Yahoo ticker
    yf_symbol = YF_SYMBOL_MAP.get(symbol, symbol.replace("/", ""))

    try:
        ticker = yf.Ticker(yf_symbol)
        hist = ticker.history(period=period, interval=interval)

        if hist.empty:
            print(f"Yahoo: No data for {yf_symbol} {timeframe}")
            return None

        # Convert to our format (lowercase columns)
        df = pd.DataFrame()
        df["open"] = hist["Open"]
        df["high"] = hist["High"]
        df["low"] = hist["Low"]
        df["close"] = hist["Close"]
        df["volume"] = hist["Volume"]
        df["time"] = hist.index.strftime("%Y-%m-%d %H:%M:%S")

        df = df.reset_index(drop=True)
        df = df.dropna()

        # Save to cache
        cache_key = f"yf_{symbol}_{timeframe}"
        _cache[cache_key] = (df, datetime.now())

        return df

    except Exception as e:
        print(f"Yahoo Finance Error ({symbol}): {e}")
        return None


def get_data_twelvedata(symbol, timeframe=TIMEFRAME):
    """Fetch data from Twelve Data API (fallback)."""

    cache_key = f"td_{symbol}_{timeframe}"

    if cache_key in _cache:
        df, ts = _cache[cache_key]
        age = (datetime.now() - ts).total_seconds()
        if age < CACHE_TTL:
            return df

    # Twelve Data uses different symbol format
    td_symbol = symbol.replace("/", "")  # XAU/USD -> XAUUSD, GBP/USD -> GBPUSD

    url = (
        f"{BASE_URL}"
        f"?symbol={td_symbol}"
        f"&interval={timeframe}"
        f"&outputsize=300"
        f"&apikey={API_KEY}"
    )

    wait_times = [2, 5, 15]

    for attempt, wait in enumerate(wait_times):
        try:
            response = requests.get(url, timeout=15)

            if response.status_code == 429:
                print(f"⏳ Twelve Data rate limited (429)")
                time.sleep(wait)
                continue

            if response.status_code != 200:
                print(f"HTTP ERROR: {response.status_code}")
                time.sleep(wait)
                continue

            data = response.json()

            if "values" not in data:
                print(f"API ERROR: {data}")
                time.sleep(wait)
                continue

            df = pd.DataFrame(data["values"])
            df = df.rename(columns={"datetime": "time"})
            df = df.iloc[::-1].reset_index(drop=True)

            numeric = ["open", "high", "low", "close", "volume"]
            for col in numeric:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            df = df.dropna()

            _cache[cache_key] = (df, datetime.now())

            return df

        except Exception as e:
            print(f"Twelve Data Error: {e}")
            time.sleep(wait)

    # Return cached data if available
    if cache_key in _cache:
        print(f"⚠️ Using stale cached data for {symbol}")
        return _cache[cache_key][0]

    return None


# =====================================================
# MAIN GET DATA
# =====================================================
def get_data(symbol, timeframe=TIMEFRAME):
    """Get market data: Yahoo Finance first, Twelve Data fallback."""

    # Check cache first
    cache_key = f"yf_{symbol}_{timeframe}"
    if cache_key in _cache:
        df, ts = _cache[cache_key]
        age = (datetime.now() - ts).total_seconds()
        if age < CACHE_TTL:
            return df

    # Try Yahoo Finance first
    if YF_AVAILABLE:
        df = get_data_yahoo(symbol, timeframe)
        if df is not None and len(df) >= 220:
            return df
        elif df is not None:
            print(f"Yahoo: only {len(df)} candles (need 220+), trying Twelve Data...")
        else:
            print(f"Yahoo Finance failed for {symbol}, trying Twelve Data...")

    # Fallback to Twelve Data
    return get_data_twelvedata(symbol, timeframe)
