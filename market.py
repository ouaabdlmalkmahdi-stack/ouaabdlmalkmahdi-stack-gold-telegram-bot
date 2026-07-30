import requests
from config import API_KEY

BASE_URL = "https://api.twelvedata.com/time_series"


def get_data(symbol="XAU/USD", interval="5min", outputsize=100):
    url = (
        f"{BASE_URL}"
        f"?symbol={symbol}"
        f"&interval={interval}"
        f"&outputsize={outputsize}"
        f"&apikey={API_KEY}"
    )

    try:
        response = requests.get(url, timeout=15)
        data = response.json()

        if "values" not in data:
            print("API Error:", data)
            return None

        return data["values"]

    except Exception as e:
        print("Error:", e)
        return None
