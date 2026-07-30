import requests
import os

API_KEY = os.getenv("API_KEY")

BASE_URL = "https://api.twelvedata.com/time_series"


def get_data(symbol="XAU/USD", interval="15min"):

    url = f"{BASE_URL}?symbol={symbol}&interval={interval}&outputsize=200&apikey={API_KEY}"

    response = requests.get(url)

    data = response.json()

    return data
