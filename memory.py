import json
import os

MEMORY_FILE = "memory.json"


# =====================================================
# Load Memory
# =====================================================

def load_memory():

    if not os.path.exists(MEMORY_FILE):
        return {}

    try:

        with open(MEMORY_FILE, "r") as f:
            return json.load(f)

    except Exception:

        return {}


# =====================================================
# Save Memory
# =====================================================

def save_memory(memory):

    with open(MEMORY_FILE, "w") as f:

        json.dump(memory, f, indent=4)


# =====================================================
# Check Duplicate Signal
# =====================================================

def is_new_signal(symbol, signal, price):

    memory = load_memory()

    new_signal = f"{signal}_{round(float(price),2)}"

    if symbol not in memory:

        memory[symbol] = new_signal

        save_memory(memory)

        return True

    if memory[symbol] != new_signal:

        memory[symbol] = new_signal

        save_memory(memory)

        return True

    return False


# =====================================================
# Reset Memory
# =====================================================

def reset_memory():

    save_memory({})
