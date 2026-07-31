import requests
import time

from config import API_KEY, TIMEFRAME

BASE_URL = "https://api.twelvedata.com/time_series"


def get_data(symbol):

    url = (
        f"{BASE_URL}"
        f"?symbol={symbol}"
        f"&interval={TIMEFRAME}"
        f"&outputsize=300"
        f"&apikey={API_KEY}"
    )

    for attempt in range(3):

        try:

            response = requests.get(
                url,
                timeout=20
            )

            if response.status_code != 200:
                print("HTTP ERROR", response.status_code)
                time.sleep(2)
                continue

            data = response.json()

            if "values" not in data:
                print("API ERROR:", data)
                time.sleep(2)
                continue

            candles = data["values"]

            candles.reverse()

            clean = []

            for candle in candles:

                clean.append({

                    "datetime": candle["datetime"],

                    "open": float(candle["open"]),

                    "high": float(candle["high"]),

                    "low": float(candle["low"]),

                    "close": float(candle["close"]),

                    "volume": float(candle.get("volume", 0))

                })

            return clean

        except Exception as e:

            print("Market Error:", e)

            time.sleep(2)

    return None
