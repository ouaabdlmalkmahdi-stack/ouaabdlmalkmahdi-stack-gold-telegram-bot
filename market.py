import time
from datetime import datetime, timezone
import pandas as pd
import requests
from config import API_KEY

YAHOO_SYMBOLS = {"XAU/USD": "PAXG-USD", "GBP/USD": "GBPUSD=X"}
TIMEFRAMES = {"5min": ("5m", 7 * 60), "15min": ("15m", 20 * 60)}
CACHE = {}
CACHE_TTL = 30
TWELVE_URL = "https://api.twelvedata.com/time_series"


def _clean(df, timeframe):
    if df is None or df.empty or "time" not in df.columns:
        return None
    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            df[col] = 0
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).copy()
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    df = df.dropna(subset=["time"]).sort_values("time").drop_duplicates("time").reset_index(drop=True)
    if len(df) < 100:
        return None

    minutes = 5 if timeframe == "5min" else 15
    now = pd.Timestamp.now(tz="UTC")
    if df["time"].iloc[-1] + pd.Timedelta(minutes=minutes) > now:
        df = df.iloc[:-1].reset_index(drop=True)
        print(f"⏳ OPEN CANDLE REMOVED | {timeframe}")
    if df.empty:
        return None

    age = (pd.Timestamp.now(tz="UTC") - df["time"].iloc[-1]).total_seconds()
    max_age = TIMEFRAMES[timeframe][1]
    if age > max_age:
        print(f"❌ STALE DATA | {timeframe} | {int(age)}s > {max_age}s")
        return None

    print(f"✅ DATA | {timeframe} | {len(df)} candles | Last: {df['time'].iloc[-1]}")
    return df


def _yahoo(symbol, timeframe):
    try:
        import yfinance as yf
    except ImportError:
        print("❌ yfinance not installed")
        return None

    ticker = YAHOO_SYMBOLS.get(symbol)
    if not ticker:
        return None
    interval = TIMEFRAMES[timeframe][0]
    print(f"📡 Yahoo: {symbol} | {timeframe}")
    try:
        hist = yf.Ticker(ticker).history(period="5d", interval=interval, auto_adjust=False, prepost=False)
        if hist is None or hist.empty:
            return None
        df = pd.DataFrame({
            "time": hist.index,
            "open": hist["Open"].values,
            "high": hist["High"].values,
            "low": hist["Low"].values,
            "close": hist["Close"].values,
            "volume": hist["Volume"].values,
        })
        return _clean(df, timeframe)
    except Exception as e:
        print(f"❌ Yahoo error | {symbol} | {e}")
        return None


def _twelve_data(symbol, timeframe):
    if not API_KEY:
        print("❌ Twelve Data: API_KEY missing")
        return None
    interval = TIMEFRAMES[timeframe][0]
    print(f"📡 Twelve Data: {symbol} | {timeframe}")
    params = {
        "symbol": symbol,
        "interval": interval,
        "outputsize": 300,
        "apikey": API_KEY,
        "format": "JSON",
    }
    try:
        response = requests.get(TWELVE_URL, params=params, timeout=15)
        if response.status_code == 401:
            print("❌ Twelve Data HTTP 401 - invalid API key")
            return None
        if response.status_code == 404:
            print(f"❌ Twelve Data HTTP 404 - symbol unavailable: {symbol}")
            return None
        if response.status_code == 429:
            print("⏳ Twelve Data rate limit")
            return None
        if response.status_code != 200:
            print(f"❌ Twelve Data HTTP {response.status_code}")
            return None
        data = response.json()
        if "values" not in data:
            print(f"❌ Twelve Data: {data.get('message', 'no values')}")
            return None
        df = pd.DataFrame(data["values"]).rename(columns={"datetime": "time"})
        return _clean(df, timeframe)
    except Exception as e:
        print(f"❌ Twelve Data error | {symbol} | {e}")
        return None


def get_data(symbol, timeframe="5min"):
    """Return only fresh, completed candles. Never return stale data."""
    if timeframe not in TIMEFRAMES:
        print(f"❌ Unsupported timeframe: {timeframe}")
        return None

    key = f"{symbol}:{timeframe}"
    cached = CACHE.get(key)
    if cached and time.time() - cached[1] < CACHE_TTL:
        return cached[0]

    df = _yahoo(symbol, timeframe)
    if df is not None:
        CACHE[key] = (df, time.time())
        return df

    df = _twelve_data(symbol, timeframe)
    if df is not None:
        CACHE[key] = (df, time.time())
        return df

    print(f"🚫 NO FRESH DATA | {symbol} | {timeframe}")
    return None
