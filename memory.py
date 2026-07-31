import json
import os

MEMORY_FILE = "signals_memory.json"


def load_memory():

    if not os.path.exists(MEMORY_FILE):
        return {}

    try:
        with open(MEMORY_FILE, "r") as f:
            return json.load(f)
    except:
        return {}


def save_memory(memory):

    with open(MEMORY_FILE, "w") as f:
        json.dump(memory, f)


def is_new_signal(symbol, signal, price):

    memory = load_memory()

    key = f"{symbol}"

    current = f"{signal}_{round(float(price),2)}"

    if key not in memory:
        memory[key] = current
        save_memory(memory)
        return True

    if memory[key] != current:
        memory[key] = current
        save_memory(memory)
        return True

    return False
