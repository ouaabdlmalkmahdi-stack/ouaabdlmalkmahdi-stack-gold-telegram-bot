def calculate_levels(price, atr, signal):

    if signal == "BUY":

        tp1 = round(price + atr * 1.5, 2)
        tp2 = round(price + atr * 3, 2)
        tp3 = round(price + atr * 5, 2)
        sl = round(price - atr * 1.5, 2)

    else:

        tp1 = round(price - atr * 1.5, 2)
        tp2 = round(price - atr * 3, 2)
        tp3 = round(price - atr * 5, 2)
        sl = round(price + atr * 1.5, 2)

    return {
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "sl": sl
    }
