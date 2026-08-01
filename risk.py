from config import (
    ACCOUNT_BALANCE,
    RISK_PERCENT,
    RISK_REWARD,
    LOT_START,
    LOT_STEP,
    PROFIT_TO_UPGRADE,
    SL_POINTS
)


# =====================================================
# Pip Value (Gold)
# 1 lot = 100 oz | $1 price move = $100 per lot
# 0.01 lot = 1 oz | $1 price move = $1 per 0.01 lot
# =====================================================

PIP_VALUE = 100  # $1 move = $100 per 1.00 lot


# =====================================================
# LOT PROGRESSION SYSTEM
# =====================================================

# Tier 1: $0   profit  → 0.01 lot
# Tier 2: $100 profit  → 0.02 lot
# Tier 3: $200 profit  → 0.03 lot
# Tier 4: $300 profit  → 0.04 lot
# etc...

def get_lot_by_profit(total_profit):
    """
    كيرجع اللوت المناسب حسب الربح الإجمالي
    كل $100 ربح = +0.01 lot
    """
    tier = int(total_profit / PROFIT_TO_UPGRADE)
    lot = LOT_START + (tier * LOT_STEP)

    # حد أقصى 0.10 lot للأمان
    lot = min(lot, 0.10)

    return round(lot, 2)


def get_tier_info(total_profit):
    """كيرجع معلومات الـ tier الحالي"""
    tier = int(total_profit / PROFIT_TO_UPGRADE)
    current_lot = LOT_START + (tier * LOT_STEP)
    next_profit = (tier + 1) * PROFIT_TO_UPGRADE
    profit_needed = next_profit - total_profit

    return {
        "tier": tier + 1,
        "current_lot": round(current_lot, 2),
        "next_lot": round(current_lot + LOT_STEP, 2),
        "profit_to_next_tier": round(profit_needed, 2),
        "total_profit": total_profit,
    }


# =====================================================
# CAPITAL & LOT CALCULATOR
# =====================================================

def calculate_lot(entry, stop_loss, total_profit=0):
    """
    كيحسب اللوت بناءً على:
    1. نظام التصعيد (profit-based)
    2. حدود الأمان (risk %)
    """

    # 1. اللوت حسب نظام التصعيد
    progression_lot = get_lot_by_profit(total_profit)

    # 2. اللوت حسب المخاطرة (2% من رأس المال)
    risk_money = ACCOUNT_BALANCE * (RISK_PERCENT / 100)
    distance = abs(entry - stop_loss)

    if distance > 0:
        risk_lot = risk_money / (distance * PIP_VALUE)
        risk_lot = max(risk_lot, 0.01)
    else:
        risk_lot = 0.01

    # 3. خد الأصغر (الأمان أولاً)
    lot = min(progression_lot, risk_lot)
    lot = max(lot, 0.01)  # أدنى حد 0.01

    return round(lot, 2)


# =====================================================
# RISK REWARD
# =====================================================

def calculate_rr(entry, stop_loss, take_profit):
    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)
    if risk == 0:
        return 0
    return round(reward / risk, 2)


# =====================================================
# TRADE INFORMATION
# =====================================================

def trade_info(signal, total_profit=0):
    entry = float(signal["price"])
    sl = float(signal["sl"])
    tp = float(signal["tp3"])

    lot = calculate_lot(entry, sl, total_profit)
    rr = calculate_rr(entry, sl, tp)

    # معلومات التصعيد
    tier = get_tier_info(total_profit)

    # حساب الربح المتوقع
    sl_money = lot * PIP_VALUE * abs(entry - sl)
    tp3_money = lot * PIP_VALUE * abs(tp - entry)

    return {
        "capital": ACCOUNT_BALANCE,
        "risk": RISK_PERCENT,
        "lot": lot,
        "rr": rr,
        "sl_money": round(sl_money, 2),
        "tp3_money": round(tp3_money, 2),
        "tier": tier["tier"],
        "next_lot": tier["next_lot"],
        "profit_to_next": tier["profit_to_next_tier"],
        "total_profit": total_profit,
    }
