from config import RISK_PERCENT


def calculate_trade(entry, sl, tp1, tp2, tp3):

    risk = abs(entry - sl)

    reward1 = abs(tp1 - entry)
    reward2 = abs(tp2 - entry)
    reward3 = abs(tp3 - entry)

    rr1 = round(reward1 / risk, 2) if risk else 0
    rr2 = round(reward2 / risk, 2) if risk else 0
    rr3 = round(reward3 / risk, 2) if risk else 0

    return {
        "risk": round(risk, 2),
        "rr1": rr1,
        "rr2": rr2,
        "rr3": rr3
    }


def trade_allowed(confidence):

    try:
        value = int(str(confidence).replace("%", ""))
    except:
        return False

    return value >= 80


def calculate_lot(balance, entry, sl):

    risk_money = balance * (RISK_PERCENT / 100)

    stop_distance = abs(entry - sl)

    if stop_distance == 0:
        return 0

    lot = risk_money / stop_distance

    return round(lot, 2)
