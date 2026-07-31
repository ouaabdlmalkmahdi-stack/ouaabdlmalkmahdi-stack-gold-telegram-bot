import requests
import pandas as pd
import time

from config import API_KEY, TIMEFRAME

BASE_URL = "https://api.twelvedata.com/time_series"


def get_data(symbol, timeframe=TIMEFRAME):

    url = (
        f"{BASE_URL}"
        f"?symbol={symbol}"
        f"&interval={timeframe}"
        f"&outputsize=300"
        f"&apikey={API_KEY}"
    )

    for attempt in range(3):

        try:

            response = requests.get(url, timeout=15)

            if response.status_code != 200:
                print(f"HTTP ERROR : {response.status_code}")
                time.sleep(2)
                continue

            data = response.json()

            if "values" not in data:
                print("API ERROR :", data)
                time.sleep(2)
                continue

            df = pd.DataFrame(data["values"])

            df = df.rename(
                columns={
                    "datetime": "time"
                }
            )

            df = df.iloc[::-1].reset_index(drop=True)

            numeric = [
                "open",
                "high",
                "low",
                "close",
                "volume"
            ]

            for col in numeric:

                if col in df.columns:

                    df[col] = pd.to_numeric(
                        df[col],
                        errors="coerce"
                    )

            df = df.dropna()

            return df

        except Exception as e:

            print("MARKET ERROR :", e)

            time.sleep(2)

    return None
