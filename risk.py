from config import (
    ACCOUNT_BALANCE,
    RISK_PERCENT,
    RISK_REWARD
)


# =====================================================
# Pip Value (Gold)
# =====================================================

PIP_VALUE = 100


# =====================================================
# Lot Calculator
# =====================================================

def calculate_lot(entry, stop_loss):

    risk_money = ACCOUNT_BALANCE * (RISK_PERCENT / 100)

    distance = abs(entry - stop_loss)

    if distance <= 0:
        return 0.01

    lot = risk_money / (distance * PIP_VALUE)

    if lot < 0.01:
        lot = 0.01

    return round(lot, 2)


# =====================================================
# Risk Reward
# =====================================================

def calculate_rr(entry, stop_loss, take_profit):

    risk = abs(entry - stop_loss)

    reward = abs(take_profit - entry)

    if risk == 0:
        return 0

    return round(reward / risk, 2)


# =====================================================
# Trade Information
# =====================================================

def trade_info(signal):

    entry = float(signal["price"])
    sl = float(signal["sl"])
    tp = float(signal["tp3"])

    lot = calculate_lot(entry, sl)

    rr = calculate_rr(entry, sl, tp)

    return {

        "capital": ACCOUNT_BALANCE,

        "risk": RISK_PERCENT,

        "lot": lot,

        "rr": rr

    }
