from pathlib import Path

code = r'''# -*- coding: utf-8 -*-
"""
MARKET DATA - MEHDI GOLD AI PRO
XAU/USD ONLY
M5 = entry | M15 = confirmation

Important:
- Yahoo Finance is the primary source (PAXG-USD proxy for XAU/USD).
- Twelve Data is the fallback and uses the real XAU/USD symbol.
- The freshness check is calculated from candle CLOSE time, not candle OPEN time.
"""

import time
from datetime import datetime, timezone, timedelta

import pandas as pd
import requests

try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    yf = None
    YF_AVAILABLE = False

try:
    from config import API_KEY
except Exception:
    API_KEY = ""

BASE_URL = "https://api.twelvedata.com/time_series"

SYMBOL = "XAU/USD"
YF_SYMBOL = "PAXG-USD"

TF_CONFIG = {
    "5min": {
        "yf_period": "5d",
        "yf_interval": "5m",
        "td_interval": "5min",
        "min_candles": 220,
        "max_stale_seconds": 420,      # 7 min after candle CLOSE
    },
    "15min": {
        "yf_period": "1mo",
        "yf_interval": "15m",
        "td_interval": "15min",
        "min_candles": 220,
        "max_stale_seconds": 1200,     # 20 min after candle CLOSE
    },
}

_cache = {}
CACHE_TTL = 45

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
}


def _log(message):
    print(message, flush=True)


def _now_utc():
    return datetime.now(timezone.utc)


def _normalize(df):
    """Return standard OHLCV dataframe sorted oldest -> newest."""
    if df is None or df.empty:
        return None

    out = df.copy()

    rename = {
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Volume": "volume",
    }
    out.rename(columns=rename, inplace=True)

    required = ["open", "high", "low", "close"]
    if not all(c in out.columns for c in required):
        return None

    if "volume" not in out.columns:
        out["volume"] = 0

    # Normalize index to UTC.
    try:
        idx = pd.to_datetime(out.index, utc=True)
    except Exception:
        return None

    out.index = idx

    for col in ["open", "high", "low", "close", "volume"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    out = out[required + ["volume"]].dropna(subset=required)
    out = out[~out.index.duplicated(keep="last")]
    out = out.sort_index()

    return out.reset_index(names="time")


def _remove_open_candle(df, timeframe):
    """Remove the candle that is still forming."""
    if df is None or df.empty:
        return df

    minutes = 5 if timeframe == "5min" else 15
    now = _now_utc()
    last_time = pd.Timestamp(df.iloc[-1]["time"]).to_pydatetime()

    # Candle timestamps represent the candle OPEN time.
    current_bucket = now.replace(second=0, microsecond=0)
    bucket_minute = (current_bucket.minute // minutes) * minutes
    current_open = current_bucket.replace(minute=bucket_minute)

    if last_time >= current_open:
        df = df.iloc[:-1].copy()
        if not df.empty:
            _log(f"⏳ OPEN CANDLE REMOVED | {timeframe}")

    return df.reset_index(drop=True)


def _freshness(df, timeframe):
    """
    Check freshness using candle CLOSE time.
    This avoids falsely marking a valid closed candle as stale.
    """
    if df is None or df.empty:
        return False, None

    minutes = 5 if timeframe == "5min" else 15
    last_open = pd.Timestamp(df.iloc[-1]["time"]).to_pydatetime()
    close_time = last_open + timedelta(minutes=minutes)
    age = (_now_utc() - close_time).total_seconds()

    max_age = TF_CONFIG[timeframe]["max_stale_seconds"]

    if age < 0:
        age = 0

    if age > max_age:
        _log(
            f"❌ STALE DATA | {timeframe} | "
            f"{int(age)}s > {max_age}s"
        )
        return False, age

    return True, age


def _finalize(df, timeframe, source):
    if df is None or df.empty:
        return None

    df = _remove_open_candle(df, timeframe)

    if df is None or df.empty:
        return None

    ok, age = _freshness(df, timeframe)
    if not ok:
        return None

    minimum = TF_CONFIG[timeframe]["min_candles"]
    if len(df) < minimum:
        _log(
            f"⚠️ NOT ENOUGH DATA | {timeframe} | "
            f"{len(df)} < {minimum}"
        )
        return None

    _log(
        f"✅ DATA | {timeframe} | {len(df)} candles | "
        f"Last: {df.iloc[-1]['time']} | "
        f"Age: {int(age)}s | {source}"
    )

    return df.reset_index(drop=True)


def _get_yahoo(timeframe):
    if not YF_AVAILABLE:
        _log("❌ yfinance is not installed")
        return None

    cfg = TF_CONFIG[timeframe]

    try:
        _log(f"📡 Yahoo: XAU/USD | {timeframe}")

        ticker = yf.Ticker(YF_SYMBOL)
        hist = ticker.history(
            period=cfg["yf_period"],
            interval=cfg["yf_interval"],
            auto_adjust=False,
            prepost=False,
        )

        if hist is None or hist.empty:
            _log(f"❌ Yahoo: no data | {timeframe}")
            return None

        df = _normalize(hist)
        return _finalize(df, timeframe, "Yahoo")

    except Exception as e:
        _log(f"❌ Yahoo error | {timeframe} | {e}")
        return None


def _get_twelve_data(timeframe):
    if not API_KEY:
        _log("⚠️ Twelve Data API_KEY missing")
        return None

    cfg = TF_CONFIG[timeframe]

    # IMPORTANT: XAU/USD is intentionally NOT changed to XAUUSD.
    params = {
        "symbol": "XAU/USD",
        "interval": cfg["td_interval"],
        "outputsize": 500,
        "order": "asc",
        "timezone": "UTC",
        "apikey": API_KEY,
    }

    try:
        _log(f"📡 Twelve Data: XAU/USD | {timeframe}")

        response = requests.get(
            BASE_URL,
            params=params,
            headers=HEADERS,
            timeout=15,
        )

        if response.status_code != 200:
            _log(f"❌ Twelve Data HTTP {response.status_code}")
            try:
                body = response.json()
                if isinstance(body, dict) and body.get("message"):
                    _log(f"⚠️ Twelve Data: {body['message']}")
            except Exception:
                pass
            return None

        data = response.json()

        if "values" not in data:
            _log(
                f"❌ Twelve Data API error: "
                f"{data.get('message', data)}"
            )
            return None

        df = pd.DataFrame(data["values"])
        if df.empty:
            return None

        df.rename(columns={"datetime": "time"}, inplace=True)

        df["time"] = pd.to_datetime(
            df["time"],
            utc=True,
            errors="coerce",
        )

        for col in ["open", "high", "low", "close", "volume"]:
            if col in df.columns:
                df[col] = pd.to_numeric(
                    df[col],
                    errors="coerce",
                )

        if "volume" not in df.columns:
            df["volume"] = 0

        df = df[
            ["time", "open", "high", "low", "close", "volume"]
        ].dropna(subset=["time", "open", "high", "low", "close"])

        df = df.sort_values("time")
        df = df.drop_duplicates("time")

        return _finalize(df, timeframe, "Twelve Data")

    except requests.RequestException as e:
        _log(f"❌ Twelve Data request error | {e}")
        return None
    except Exception as e:
        _log(f"❌ Twelve Data error | {e}")
        return None


def get_data(symbol=SYMBOL, timeframe="5min"):
    """
    Main function used by main.py.

    Supported:
        get_data("XAU/USD", "5min")
        get_data("XAU/USD", "15min")

    Returns:
        pandas.DataFrame or None
    """
    if symbol != SYMBOL:
        _log(f"🚫 XAU-only market.py | ignored: {symbol}")
        return None

    if timeframe not in TF_CONFIG:
        _log(f"❌ Unsupported timeframe: {timeframe}")
        return None

    cache_key = (symbol, timeframe)
    now_ts = time.time()

    cached = _cache.get(cache_key)
    if cached:
        df, saved_at = cached
        if now_ts - saved_at < CACHE_TTL:
            ok, _ = _freshness(df, timeframe)
            if ok:
                return df.copy()

    # Primary: Yahoo/PAXG proxy.
    df = _get_yahoo(timeframe)
    if df is not None:
        _cache[cache_key] = (df.copy(), now_ts)
        return df

    # Fallback: real XAU/USD through Twelve Data.
    df = _get_twelve_data(timeframe)
    if df is not None:
        _cache[cache_key] = (df.copy(), now_ts)
        return df

    _log(f"🚫 NO FRESH DATA | XAU/USD | {timeframe}")
    return None


def clear_cache():
    _cache.clear()
    _log("🧹 Market cache cleared")


if __name__ == "__main__":
    print("=== MEHDI GOLD AI PRO | XAU/USD MARKET TEST ===")
    for tf in ("5min", "15min"):
        data = get_data("XAU/USD", tf)
        if data is not None:
            last = data.iloc[-1]
            print(
                f"XAU/USD {tf}: "
                f"{len(data)} candles | "
                f"Close={last['close']}"
            )
        else:
            print(f"XAU/USD {tf}: NO DATA")
'''
path = Path("/mnt/data/market.py")
path.write_text(code, encoding="utf-8")
print(f"تم إنشاء: {path}")
print(f"الحجم: {path.stat().st_size} bytes")
