import requests
import pandas as pd
import time
import os
from datetime import datetime

from config import API_KEY, TIMEFRAME

BASE_URL = "https://api.twelvedata.com/time_series"

# =====================================================
# YAHOO FINANCE - PAXG-USD (Primary - Real Spot Gold Proxy)
# =====================================================
# PAXG (Pax Gold) is a token backed 1:1 by physical gold,
# tracks real spot XAUUSD price much more closely than
# GC=F (COMEX futures, which had a ~$55 premium gap).
YF_SYMBOL = "PAXG-USD"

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
CACHE_TTL = 60  # 1 minute (crypto data, refresh faster)


def get_data_yahoo(symbol, timeframe="5min"):
    """Fetch data from Yahoo Finance PAXG-USD (spot gold proxy, free, no rate limits)."""

    if not YF_AVAILABLE:
        print("yfinance not installed")
        return None

    period, interval = TF_MAP.get(timeframe, ("5d", "5m"))

    try:
        ticker = yf.Ticker(YF_SYMBOL)
        hist = ticker.history(period=period, interval=interval)

        if hist.empty:
            print(f"Yahoo: No data for {YF_SYMBOL} {timeframe}")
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
        print(f"Yahoo Finance Error: {e}")
        return None


def get_data_twelvedata(symbol, timeframe=TIMEFRAME):
    """Fetch data from Twelve Data API (fallback, real XAU/USD spot)."""

    cache_key = f"td_{symbol}_{timeframe}"

    if cache_key in _cache:
        df, ts = _cache[cache_key]
        age = (datetime.now() - ts).total_seconds()
        if age < CACHE_TTL:
            return df

    url = (
        f"{BASE_URL}"
        f"?symbol={symbol}"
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
# MAIN GET DATA - Yahoo (PAXG spot proxy) First, Twelve Data Fallback
# =====================================================
def get_data(symbol, timeframe=TIMEFRAME):
    """Get market data: Yahoo PAXG-USD (real spot proxy) first, Twelve Data fallback."""

    # Check cache first
    cache_key = f"yf_{symbol}_{timeframe}"
    if cache_key in _cache:
        df, ts = _cache[cache_key]
        age = (datetime.now() - ts).total_seconds()
        if age < CACHE_TTL:
            return df

    # Try Yahoo Finance (PAXG spot proxy) first - free, no limits, tracks real spot
    if YF_AVAILABLE:
        df = get_data_yahoo(symbol, timeframe)
        if df is not None and len(df) >= 220:
            return df
        elif df is not None:
            print(f"Yahoo: only {len(df)} candles (need 220+), trying Twelve Data...")
        else:
            print(f"Yahoo Finance failed, trying Twelve Data...")

    # Fallback to Twelve Data (real XAU/USD spot, when it has credits)
    return get_data_twelvedata(symbol, timeframe)
