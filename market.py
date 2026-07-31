import requests
import time

from config import API_KEY, TIMEFRAME

BASE_URL = "https://api.twelvedata.com/time_series"


def get_data(symbol):

    url = (
        f"{BASE_URL}"
        f"?symbol={symbol}"
        f"&interval={TIMEFRAME}"
        f"&outputsize=250"
        f"&apikey={API_KEY}"
    )

    for attempt in range(3):

        try:

            response = requests.get(url, timeout=15)

            if response.status_code != 200:
                print(f"HTTP Error: {response.status_code}")
                time.sleep(2)
                continue

            data = response.json()

            if "values" not in data:

                print("API Error:", data)
                time.sleep(2)
                continue

            values = data["values"]

            values.reverse()

            return values

        except Exception as e:

            print("Market Error:", e)
            time.sleep(2)

    return None
