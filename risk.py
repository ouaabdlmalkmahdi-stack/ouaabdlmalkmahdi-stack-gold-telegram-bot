from config import (
    ACCOUNT_BALANCE,
    RISK_PERCENT,
    RISK_REWARD,
    LOT_START,
    LOT_STEP,
    PROFIT_TO_UPGRADE,
    SL_POINTS,
    TP1_POINTS,
    TP2_POINTS,
    TP3_POINTS,
    DAILY_TARGET_USD,
)


# =====================================================
# Gold Pip Value
# 1 lot = 100 oz | $1 price move = $100 per lot
# 0.01 lot = 1 oz | $1 price move = $1
# =====================================================

PIP_VALUE = 100  # $1 move = $100 per 1.00 lot


# =====================================================
# LOT PROGRESSION SYSTEM
# =====================================================

# Tier 1: $0   profit  → 0.01 lot ($1/point)
# Tier 2: $50  profit  → 0.02 lot ($2/point)
# Tier 3: $100 profit → 0.03 lot ($3/point)
# Tier 4: $150 profit → 0.04 lot ($4/point)
# Tier 5: $200 profit → 0.05 lot ($5/point)

def get_lot_by_profit(total_profit):
    """كيرجع اللوت حسب الربح الإجمالي - كل $50 = +0.01"""
    tier = int(total_profit / PROFIT_TO_UPGRADE)
    lot = LOT_START + (tier * LOT_STEP)
    lot = min(lot, 0.10)  # حد أقصى 0.10
    return round(lot, 2)


def get_tier_info(total_profit):
    """معلومات الـ tier"""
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
        "dollar_per_point": current_lot * 100,  # $/point
    }


# =====================================================
# CAPITAL & LOT CALCULATOR
# =====================================================

def calculate_lot(entry, stop_loss, total_profit=0):
    """كيحسب اللوت: نظام التصعيد + حدود الأمان"""
    progression_lot = get_lot_by_profit(total_profit)

    risk_money = ACCOUNT_BALANCE * (RISK_PERCENT / 100)
    distance = abs(entry - stop_loss)

    if distance > 0:
        risk_lot = risk_money / (distance * PIP_VALUE)
        risk_lot = max(risk_lot, 0.01)
    else:
        risk_lot = 0.01

    lot = progression_lot  # نظام التصعيد يحكم على رأس المال الصغير
    lot = max(lot, 0.01)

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
# TRADE INFORMATION - FULL DETAILS
# =====================================================

def trade_info(signal, total_profit=0):
    entry = float(signal["price"])
    sl = float(signal["sl"])
    tp3 = float(signal["tp3"])

    lot = calculate_lot(entry, sl, total_profit)
    rr = calculate_rr(entry, sl, tp3)

    tier = get_tier_info(total_profit)

    # $/point with current lot
    dollar_per_point = lot * 100  # 0.01 lot = $1/point

    # P&L in USD for each TP level
    sl_money = SL_POINTS * dollar_per_point
    tp1_money = TP1_POINTS * dollar_per_point
    tp2_money = TP2_POINTS * dollar_per_point
    tp3_money = TP3_POINTS * dollar_per_point

    # P&L in MAD (1 USD ≈ 10 MAD)
    mad_rate = 10

    return {
        "capital": ACCOUNT_BALANCE,
        "risk": RISK_PERCENT,
        "lot": lot,
        "rr": rr,
        "dollar_per_point": dollar_per_point,
        # USD
        "sl_money": round(sl_money, 2),
        "tp1_money": round(tp1_money, 2),
        "tp2_money": round(tp2_money, 2),
        "tp3_money": round(tp3_money, 2),
        # MAD
        "sl_mad": round(sl_money * mad_rate, 0),
        "tp1_mad": round(tp1_money * mad_rate, 0),
        "tp2_mad": round(tp2_money * mad_rate, 0),
        "tp3_mad": round(tp3_money * mad_rate, 0),
        # Tier
        "tier": tier["tier"],
        "next_lot": tier["next_lot"],
        "profit_to_next": tier["profit_to_next_tier"],
        "total_profit": total_profit,
        # Daily target
        "daily_target": DAILY_TARGET_USD,
        "trades_for_target": DAILY_TARGET_USD / tp3_money if tp3_money > 0 else 0,
    }
