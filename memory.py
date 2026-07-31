last_signals = {}


def is_new_signal(symbol, signal, price):

    global last_signals

    key = f"{signal}_{round(float(price), 2)}"

    if symbol not in last_signals:
        last_signals[symbol] = key
        return True

    if last_signals[symbol] != key:
        last_signals[symbol] = key
        return True

    return False
