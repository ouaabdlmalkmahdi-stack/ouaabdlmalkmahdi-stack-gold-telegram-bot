import time
from datetime import datetime, timezone

import pandas as pd
import requests

from config import API_KEY, TIMEFRAME

# ============================================================
# SETTINGS
# ============================================================

BASE_URL = "https://api.twelvedata.com/time_series"

YF_SYMBOL_MAP = {
    "XAU/USD": "PAXG-USD",
    "GBP/USD": "GBPUSD=X",
}

TF_MAP = {
    "5min": ("5d", "5m"),
    "15min": ("5d", "15m"),
    "1h": ("1mo", "1h"),
    "1day": ("3mo", "1d"),
}

# Cache قصير جداً باش ما نستعملوش بيانات قديمة
CACHE_TTL = 8

# أقصى عمر مسموح لآخر شمعة مكتملة
MAX_AGE = {
    "5min": 360,
    "15min": 960,
    "1h": 3660,
    "1day": 90000,
}

_cache = {}


# ============================================================
# YAHOO FINANCE
# ============================================================

try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    YF_AVAILABLE = False


# ============================================================
# TIME HELPERS
# ============================================================

def now_utc():
    return datetime.now(timezone.utc)


def parse_time(value):
    try:
        dt = pd.to_datetime(
            value,
            utc=True,
            errors="coerce"
        )

        if pd.isna(dt):
            return None

        return dt.to_pydatetime()

    except Exception:
        return None


def is_fresh(df, timeframe):
    if df is None or df.empty or "time" not in df:
        return False

    last = parse_time(df["time"].iloc[-1])

    if last is None:
        return False

    age = (now_utc() - last).total_seconds()

    if age < 0:
        age = 0

    allowed = MAX_AGE.get(
        timeframe,
        120
    )

    if age > allowed:
        print(
            f"⚠️ OLD DATA | "
            f"{timeframe} | "
            f"{age:.0f}s"
        )
        return False

    return True


# ============================================================
# DATA CLEANING
# ============================================================

def clean_dataframe(df):
    if df is None or df.empty:
        return None

    df = df.copy()

    required = [
        "open",
        "high",
        "low",
        "close",
    ]

    for col in required:
        if col not in df.columns:
            return None

        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

    if "volume" not in df.columns:
        df["volume"] = 0

    df["volume"] = pd.to_numeric(
        df["volume"],
        errors="coerce"
    ).fillna(0)

    df = df.dropna(
        subset=required
    )

    return df.reset_index(drop=True)


# ============================================================
# REMOVE OPEN CANDLE
# ============================================================

def remove_open_candle(df, timeframe):
    """
    الاستراتيجية ما كتستعملش الشمعة اللي مازال كتتشكل.
    5M = آخر شمعة خاصها تكون سالية.
    """

    if df is None or df.empty:
        return df

    if "time" not in df.columns:
        return df

    try:

        df = df.copy()

        df["_dt"] = pd.to_datetime(
            df["time"],
            utc=True,
            errors="coerce"
        )

        df = df.dropna(
            subset=["_dt"]
        )

        if df.empty:
            return None

        seconds = {
            "5min": 300,
            "15min": 900,
            "1h": 3600,
            "1day": 86400,
        }.get(
            timeframe,
            300
        )

        last_time = df["_dt"].iloc[-1]

        candle_end = (
            last_time
            + pd.Timedelta(
                seconds=seconds
            )
        )

        if candle_end.to_pydatetime() > now_utc():

            print(
                f"⏳ OPEN CANDLE "
                f"REMOVED | {timeframe}"
            )

            df = df.iloc[:-1]

        return df.drop(
            columns=["_dt"],
            errors="ignore"
        ).reset_index(drop=True)

    except Exception as e:

        print(
            f"⚠️ Candle check error: {e}"
        )

        return df


# ============================================================
# YAHOO
# ============================================================

def get_data_yahoo(
    symbol,
    timeframe="5min"
):

    if not YF_AVAILABLE:
        return None

    period, interval = TF_MAP.get(
        timeframe,
        ("5d", "5m")
    )

    yf_symbol = YF_SYMBOL_MAP.get(
        symbol,
        symbol.replace("/", "")
    )

    try:

        ticker = yf.Ticker(
            yf_symbol
        )

        hist = ticker.history(
            period=period,
            interval=interval,
            auto_adjust=False,
            prepost=False
        )

        if hist.empty:
            return None

        df = pd.DataFrame({
            "open": hist["Open"],
            "high": hist["High"],
            "low": hist["Low"],
            "close": hist["Close"],
            "volume": hist.get(
                "Volume",
                0
            ),
        })

        # تحويل الوقت إلى UTC
        if hist.index.tz is not None:

            df["time"] = (
                hist.index
                .tz_convert("UTC")
                .strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
            )

        else:

            df["time"] = (
                pd.to_datetime(
                    hist.index,
                    utc=True
                ).strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
            )

        df = clean_dataframe(df)

        if df is None:
            return None

        # نحيدو الشمعة الحالية
        df = remove_open_candle(
            df,
            timeframe
        )

        if df is None or df.empty:
            return None

        # نرفضو البيانات القديمة
        if not is_fresh(
            df,
            timeframe
        ):
            return None

        if len(df) < 220:
            print(
                f"⚠️ Not enough candles: "
                f"{len(df)}"
            )
            return None

        _cache[
            f"yf_{symbol}_{timeframe}"
        ] = (
            df,
            now_utc()
        )

        print(
            f"✅ MARKET | "
            f"{symbol} | "
            f"{timeframe} | "
            f"{df['close'].iloc[-1]}"
        )

        return df

    except Exception as e:

        print(
            f"❌ Yahoo error: {e}"
        )

        return None


# ============================================================
# TWELVE DATA
# ============================================================

def get_data_twelvedata(
    symbol,
    timeframe=TIMEFRAME
):

    cache_key = (
        f"td_{symbol}_{timeframe}"
    )

    # Cache قصير
    if cache_key in _cache:

        df, saved = _cache[
            cache_key
        ]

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

    if not API_KEY or str(API_KEY).strip() in {"", "None"}:
        print("❌ Twelve Data skipped | API_KEY is missing")
        return None

    td_symbol = symbol.replace(
        "/",
        ""
    )

    params = {
        "symbol": td_symbol,
        "interval": timeframe,
        "outputsize": 300,
        "apikey": API_KEY,
    }

    for wait in [2, 5, 10]:

        try:

            response = requests.get(
                BASE_URL,
                params=params,
                timeout=15
            )

            if response.status_code == 429:

                print(
                    "⏳ Twelve Data rate limit"
                )

                time.sleep(wait)
                continue

            if response.status_code != 200:

                print(
                    f"❌ HTTP "
                    f"{response.status_code}"
                )

                time.sleep(wait)
                continue

            data = response.json()

            if "values" not in data:

                print(
                    f"❌ API ERROR: "
                    f"{data}"
                )

                time.sleep(wait)
                continue

            df = pd.DataFrame(
                data["values"]
            )

            df = df.rename(
                columns={
                    "datetime": "time"
                }
            )

            # من الأقدم → الأحدث
            df = df.iloc[::-1]

            df = clean_dataframe(df)

            if df is None:
                continue

            df = remove_open_candle(
                df,
                timeframe
            )

            if df is None or df.empty:
                continue

            if not is_fresh(
                df,
                timeframe
            ):
                continue

            _cache[cache_key] = (
                df,
                now_utc()
            )

            print(
                f"✅ TWELVE DATA | "
                f"{symbol} | "
                f"{timeframe} | "
                f"{df['close'].iloc[-1]}"
            )

            return df

        except Exception as e:

            print(
                f"❌ Twelve Data: {e}"
            )

            time.sleep(wait)

    return None


# ============================================================
# MAIN
# ============================================================

def get_data(
    symbol,
    timeframe=TIMEFRAME
):

    cache_key = (
        f"yf_{symbol}_{timeframe}"
    )

    # Cache فقط 8 ثواني
    if cache_key in _cache:

        df, saved = _cache[
            cache_key
        ]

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

    # Yahoo أولاً
    if YF_AVAILABLE:

        df = get_data_yahoo(
            symbol,
            timeframe
        )

        if df is not None:
            return df

    # Twelve Data fallback
    return get_data_twelvedata(
        symbol,
        timeframe
    )


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    print(
        "MEHDI GOLD AI PRO"
    )

    print(
        "Testing XAU/USD 5M..."
    )

    df = get_data(
        "XAU/USD",
        "5min"
    )

    if df is None:

        print(
            "❌ No fresh 5M data"
        )

    else:

        print(
            f"✅ {len(df)} candles"
        )

        print(
            "Last completed candle:",
            df["time"].iloc[-1]
        )

        print(
            "Last close:",
            df["close"].iloc[-1]
        )
