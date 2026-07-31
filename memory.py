last_signals = {}

def is_new_signal(symbol, signal):

    global last_signals

    if symbol not in last_signals:
        last_signals[symbol] = signal
        return True

    if last_signals[symbol] != signal:
        last_signals[symbol] = signal
        return True

    return False
