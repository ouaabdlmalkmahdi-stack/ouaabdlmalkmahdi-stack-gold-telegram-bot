wins = 0
losses = 0

def add_win():
    global wins
    wins += 1

def add_loss():
    global losses
    losses += 1

def get_report():

    total = wins + losses

    if total == 0:
        rate = 0
    else:
        rate = round((wins / total) * 100, 2)

    return f"""
📊 DAILY REPORT

✅ Wins : {wins}

❌ Losses : {losses}

📈 Win Rate : {rate}%
"""
