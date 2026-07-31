import os

# Telegram
BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

# Market API
API_KEY = os.getenv("API_KEY")

# Timeframe
TIMEFRAME = "15min"

# Bot Settings
SLEEP_TIME = 300

# Risk
RISK_PERCENT = 1

# Symbols
SYMBOLS = [
    "XAU/USD",
    "BTC/USD",
    "ETH/USD",
    "EUR/USD"
]
