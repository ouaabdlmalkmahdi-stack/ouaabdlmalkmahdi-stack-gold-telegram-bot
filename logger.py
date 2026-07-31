from datetime import datetime

def save_log(message):

    with open("signals.log", "a", encoding="utf-8") as f:

        f.write(
            f"{datetime.now()} | {message}\n"
        )
