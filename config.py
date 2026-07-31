import os

# ==========================
# TELEGRAM
# ==========================

BOT_TOKEN = os.getenv("BOT_TOKEN")

CHAT_ID = os.getenv("CHAT_ID")


# ==========================
# MARKET API
# ==========================

API_KEY = os.getenv("API_KEY")


# ==========================
# SYMBOLS
# ==========================

SYMBOLS = [

    "XAU/USD",

    "BTC/USD",

    "ETH/USD",

    "EUR/USD"

]


# ==========================
# TIMEFRAME
# ==========================

TIMEFRAME = "15min"

SLEEP_TIME = 300


# ==========================
# EMA SETTINGS
# ==========================

EMA_FAST = 20

EMA_MEDIUM = 50

EMA_SLOW = 200


# ==========================
# RSI
# ==========================

RSI_PERIOD = 14

BUY_RSI_MIN = 50

BUY_RSI_MAX = 68

SELL_RSI_MIN = 32

SELL_RSI_MAX = 50


# ==========================
# ATR
# ==========================

ATR_PERIOD = 14

SL_MULTIPLIER = 1.5

TP1_MULTIPLIER = 1.5

TP2_MULTIPLIER = 3.0

TP3_MULTIPLIER = 5.0


# ==========================
# ADX
# ==========================

ADX_MIN = 20


# ==========================
# CONFIDENCE
# ==========================

MIN_CONFIDENCE = 80


# ==========================
# RISK MANAGEMENT
# ==========================

CAPITAL = 1000

RISK_PERCENT = 1

MAX_OPEN_TRADES = 2

MAX_DAILY_TRADES = 10


# ==========================
# LOT
# ==========================

MIN_LOT = 0.01

MAX_LOT = 10


# ==========================
# FILTERS
# ==========================

USE_ADX = True

USE_RSI = True

USE_MACD = True

USE_EMA = True


# ==========================
# TELEGRAM
# ==========================

SEND_START_MESSAGE = True

SEND_DUPLICATE_SIGNALS = False


# ==========================
# LOGGING
# ==========================

SAVE_TRADES = True

SAVE_REPORT = True


# ==========================
# SESSIONS
# ==========================

USE_LONDON_SESSION = True

USE_NEWYORK_SESSION = True

USE_ASIA_SESSION = False


# ==========================
# DEBUG
# ==========================

DEBUG = True
