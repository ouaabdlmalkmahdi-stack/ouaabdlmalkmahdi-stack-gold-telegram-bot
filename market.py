import requests
import time

from config import API_KEY, TIMEFRAME

BASE_URL = "https://api.twelvedata.com/time_series"


def get_data(symbol):

    params = {
        "symbol": symbol,
        "interval": TIMEFRAME,
        "outputsize": 300,
        "apikey": API_KEY
    }

    for attempt in range(3):

        try:

            response = requests.get(
                BASE_URL,
                params=params,
                timeout=15
            )

            response.raise_for_status()

            data = response.json()

            if "values" not in data:

                print(f"{symbol} API Error:", data)

                time.sleep(2)

                continue

            values = data["values"]

            values.reverse()

            return values

        except requests.exceptions.RequestException as e:

            print(f"{symbol} Request Error:", e)

            time.sleep(2)

        except Exception as e:

            print(f"{symbol} Unknown Error:", e)

            time.sleep(2)

    return None
