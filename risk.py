from config import CAPITAL, RISK_PERCENT


def calculate_lot(balance, entry, stoploss):

    risk_money = balance * (RISK_PERCENT / 100)

    distance = abs(entry - stoploss)

    if distance <= 0:
        return 0.01

    lot = risk_money / distance

    if lot < 0.01:
        lot = 0.01

    return round(lot, 2)


def calculate_rr(entry, tp, sl):

    reward = abs(tp - entry)
    risk = abs(entry - sl)

    if risk == 0:
        return 0

    return round(reward / risk, 2)


def valid_trade(entry, tp1, sl):

    rr = calculate_rr(entry, tp1, sl)

    return rr >= 2


def trade_info(signal):

    entry = float(signal["price"])
    sl = float(signal["sl"])
    tp1 = float(signal["tp1"])

    lot = calculate_lot(
        CAPITAL,
        entry,
        sl
    )

    rr = calculate_rr(
        entry,
        tp1,
        sl
    )

    return {

        "lot": lot,

        "capital": CAPITAL,

        "risk": RISK_PERCENT,

        "rr": rr

    }
