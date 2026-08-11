# -*- coding: utf-8 -*-
import os
import time
from datetime import datetime, timezone, timedelta
import pandas as pd
import requests

SYMBOL = "XAU/USD"
API_URL = os.getenv("TWELVE_DATA_URL", "https://api.twelvedata.com/time_series")
API_KEY = os.getenv("API_KEY", "").strip()
REFRESH_TTL = {"5min": 300, "15min": 900}
MAX_CACHE_AGE = {"5min": 20 * 60, "15min": 45 * 60}
OUTPUT_SIZE = 350
REQUEST_TIMEOUT = 15
RATE_LIMIT_COOLDOWN = 15 * 60
_cache = {}
_cooldown_until = 0.0
_daily_limit_until = 0.0

def now_utc():
    return datetime.now(timezone.utc)

def seconds_until_next_utc_day():
    now = now_utc()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))

def fmt_seconds(seconds):
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {sec}s"
    return f"{sec}s"

def parse_time(value):
    try:
        dt = pd.to_datetime(value, utc=True, errors="coerce")
        return None if pd.isna(dt) else dt.to_pydatetime()
    except Exception:
        return None

def _cache_age(timeframe):
    item = _cache.get(timeframe)
    if not item:
        return None
    return max(0.0, time.time() - item[1])

def _get_cached(timeframe, allow_stale=False):
    item = _cache.get(timeframe)
    if not item:
        return None
    df, saved_at = item
    age = max(0.0, time.time() - saved_at)
    if allow_stale:
        return df if age <= MAX_CACHE_AGE.get(timeframe, 1200) else None
    return df if age < REFRESH_TTL.get(timeframe, 300) else None

def _set_rate_limit():
    global _cooldown_until
    _cooldown_until = time.time() + RATE_LIMIT_COOLDOWN
    print(f"⏳ New Twelve Data requests paused for {fmt_seconds(RATE_LIMIT_COOLDOWN)}")

def _set_daily_limit():
    global _daily_limit_until
    _daily_limit_until = time.time() + seconds_until_next_utc_day()
    print("🛑 Twelve Data daily credit limit reached.")
    print(f"⏳ New requests paused until next UTC day | {fmt_seconds(_daily_limit_until - time.time())}")

def _limit_active():
    now = time.time()
    if _daily_limit_until > now:
        return True, _daily_limit_until - now, "daily"
    if _cooldown_until > now:
        return True, _cooldown_until - now, "cooldown"
    return False, 0, None

def _fetch(timeframe):
    if timeframe not in REFRESH_TTL:
        print(f"❌ Unsupported timeframe: {timeframe}")
        return None
    if not API_KEY:
        print("❌ API_KEY is missing")
        return None

    active, remaining, kind = _limit_active()
    if active:
        label = "daily credit limit" if kind == "daily" else "rate-limit cooldown"
        print(f"⏳ Twelve Data {label} active | {fmt_seconds(remaining)} remaining")
        cached = _get_cached(timeframe, allow_stale=True)
        if cached is not None:
            print(f"♻️ Using cached XAU/USD | {timeframe} during API cooldown")
            return cached
        return None

    params = {
        "symbol": SYMBOL,
        "interval": timeframe,
        "outputsize": OUTPUT_SIZE,
        "apikey": API_KEY,
        "format": "JSON",
    }
    try:
        response = requests.get(API_URL, params=params, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        print(f"❌ Twelve Data connection error: {exc}")
        cached = _get_cached(timeframe, allow_stale=True)
        if cached is not None:
            print(f"♻️ Using cached XAU/USD | {timeframe}")
            return cached
        return None

    if response.status_code == 429:
        text = response.text[:500]
        print(f"🚫 Twelve Data HTTP 429 | {text}")
        lower = text.lower()
        if ("run out of api credits" in lower or "credits for the day" in lower
                or "daily limit" in lower or "current limit" in lower):
            _set_daily_limit()
        else:
            _set_rate_limit()
        cached = _get_cached(timeframe, allow_stale=True)
        if cached is not None:
            print(f"♻️ Using cached XAU/USD | {timeframe} after 429")
            return cached
        return None

    if response.status_code != 200:
        print(f"❌ Twelve Data HTTP {response.status_code}: {response.text[:500]}")
        cached = _get_cached(timeframe, allow_stale=True)
        if cached is not None:
            print(f"♻️ Using cached XAU/USD | {timeframe}")
            return cached
        return None

    try:
        payload = response.json()
    except ValueError:
        print("❌ Twelve Data returned invalid JSON")
        return None

    if payload.get("status") == "error" or "code" in payload:
        code = payload.get("code")
        message = payload.get("message", "Unknown API error")
        print(f"❌ Twelve Data API error {code}: {message}")
        lower = str(message).lower()
        if "api credits" in lower or "credits for the day" in lower or "daily limit" in lower:
            _set_daily_limit()
        return None

    values = payload.get("values", [])
    if not values:
        print(f"❌ Twelve Data: no candles | {timeframe}")
        return None

    rows = []
    for item in values:
        try:
            rows.append({
                "time": item["datetime"],
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
                "volume": float(item.get("volume", 0) or 0),
            })
        except (KeyError, TypeError, ValueError):
            continue

    if not rows:
        print(f"❌ Twelve Data: invalid candles | {timeframe}")
        return None

    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    df = df.dropna(subset=["time", "open", "high", "low", "close"])
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    if len(df) < 220:
        print(f"❌ Not enough XAU/USD candles | {timeframe} | {len(df)}")
        return None
    df = df.tail(OUTPUT_SIZE).reset_index(drop=True)
    df["time"] = df["time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    _cache[timeframe] = (df.copy(), time.time())
    print(f"✅ Twelve Data XAU/USD | {timeframe} | {len(df)} candles | Last: {df['time'].iloc[-1]} | Close: {df['close'].iloc[-1]}")
    return df

def get_data(symbol, timeframe="5min"):
    if symbol != SYMBOL:
        print(f"🚫 SYMBOL BLOCKED | {symbol} | XAU/USD only")
        return None
    if timeframe not in REFRESH_TTL:
        print(f"❌ Unsupported timeframe: {timeframe}")
        return None
    cached = _get_cached(timeframe, allow_stale=False)
    if cached is not None:
        age = _cache_age(timeframe) or 0
        print(f"♻️ Cached XAU/USD | {timeframe} | age: {age:.0f}s")
        return cached
    return _fetch(timeframe)

def get_xau_m5():
    return get_data("XAU/USD", "5min")

def get_xau_m15():
    return get_data("XAU/USD", "15min")

if __name__ == "__main__":
    print("=== MEHDI GOLD AI PRO V6 | Twelve Data XAU/USD ===")
    if not API_KEY:
        print("❌ API_KEY is missing")
        raise SystemExit(1)
    m5 = get_xau_m5()
    m15 = get_xau_m15()
    print("M5:", "OK" if m5 is not None else "NO DATA")
    print("M15:", "OK" if m15 is not None else "NO DATA")
    print("=== CACHE TEST ===")
    print("M5 cache:", "OK" if get_xau_m5() is not None else "NO DATA")
    print("M15 cache:", "OK" if get_xau_m15() is not None else "NO DATA")
