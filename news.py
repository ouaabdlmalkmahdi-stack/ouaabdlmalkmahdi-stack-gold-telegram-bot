"""
 ===========================================
  NEWS FILTER - MEHDI GOLD AI PRO
  Economic Calendar from Forex Factory (Free)
  + Caching (30 min) to avoid rate limits
  + Blocks trades 30min before/after high impact
 ===========================================
"""

import requests
import time as _time
from datetime import datetime, timedelta, timezone
from config import (
    USE_NEWS_FILTER,
    NEWS_MINUTES_BEFORE,
    NEWS_MINUTES_AFTER,
)


# =====================================================
# API Sources (free, no key)
# =====================================================

CALENDAR_URLS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}

# Countries that affect Gold (XAU/USD)
IMPACT_COUNTRIES = ["USD", "EUR", "GBP", "CNY"]

# Gold-specific keywords
GOLD_KEYWORDS = [
    "gold", "fed", "fomc", "rate", "interest", "cpi", "ppi",
    "nfp", "employment", "unemployment", "gdp", "inflation",
    "powell", "trump", "treasury", "bond", "yield",
    "trade war", "tariff", "sanction", "war",
    "oil", "crude", "recession", "consumer price", "personal income",
    "retail sales", "durable goods", "manufacturing", "pmi",
    "consumer confidence", "jobless", "claims", "housing",
    "fomc statement", "press conference", "ismpmi", "pmi",
]


# =====================================================
# CACHE
# =====================================================

_cached_news = None
_cache_time = 0
_CACHE_TTL = 1800  # 30 minutes


# =====================================================
# FETCH ECONOMIC CALENDAR (with caching)
# =====================================================

def fetch_calendar(force_refresh=False):
    """Fetch economic calendar with 30-min caching"""
    global _cached_news, _cache_time

    now_ts = _time.time()

    # Return cache if fresh
    if not force_refresh and _cached_news is not None:
        if now_ts - _cache_time < _CACHE_TTL:
            print(f"News cache hit (age: {(now_ts - _cache_time)/60:.0f}min)")
            return _cached_news

    # Fetch fresh
    all_news = []

    for url in CALENDAR_URLS:
        try:
            response = requests.get(url, headers=HEADERS, timeout=15)
            if response.status_code == 200:
                data = response.json()
                all_news.extend(data)
                print(f"Fetched {len(data)} events from {url.split('/')[-1]}")
            else:
                print(f"API {url}: HTTP {response.status_code}")
        except Exception as e:
            print(f"News fetch error: {e}")

        # Wait between requests to avoid rate limit
        _time.sleep(1)

    if all_news:
        _cached_news = all_news
        _cache_time = now_ts
        print(f"Total cached: {len(all_news)} events")
    elif _cached_news is not None:
        # Return stale cache if API fails
        print("API failed - using stale cache")
        return _cached_news

    return all_news if all_news else (_cached_news or [])


# =====================================================
# PARSE NEWS DATE
# =====================================================

def parse_news_date(date_str):
    """Parse: 2026-07-29T14:00:00-04:00 → UTC datetime"""
    try:
        dt = datetime.fromisoformat(date_str)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except:
        try:
            return datetime.strptime(date_str[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except:
            return None


# =====================================================
# FILTER RELEVANT NEWS
# =====================================================

def get_relevant_news(news_list, hours_ahead=24):
    """Filter: USD/EUR/GBP/CNY, High/Medium impact, within X hours"""
    now = datetime.now(tz=timezone.utc)
    relevant = []

    for item in news_list:
        impact = item.get("impact", "Low")
        country = item.get("country", "")

        if impact not in ("High", "Medium"):
            continue

        if country not in IMPACT_COUNTRIES:
            continue

        news_date = parse_news_date(item.get("date", ""))
        if news_date is None:
            continue

        time_diff = news_date - now
        total_min = time_diff.total_seconds() / 60

        if total_min > hours_ahead * 60:
            continue
        if total_min < -180:  # Skip news >3h old
            continue

        title = item.get("title", "").lower()
        is_gold_related = any(kw in title for kw in GOLD_KEYWORDS)

        relevant.append({
            "title": item["title"],
            "country": country,
            "impact": impact,
            "date": news_date,
            "forecast": item.get("forecast", ""),
            "previous": item.get("previous", ""),
            "gold_related": is_gold_related,
            "minutes_until": total_min,
        })

    relevant.sort(key=lambda x: x["date"])
    return relevant


# =====================================================
# IS IT SAFE TO TRADE?
# =====================================================

def is_safe_to_trade():
    """
    Check if safe to enter trade.
    Returns: (safe, reason, blocking_news)
    """
    if not USE_NEWS_FILTER:
        return True, "News filter disabled", []

    all_news = fetch_calendar()

    if not all_news:
        # Don't block trades if API fails
        return True, "News API unavailable - allowing trade", []

    now = datetime.now(tz=timezone.utc)
    relevant = get_relevant_news(all_news, hours_ahead=6)

    blocking = []

    for news in relevant:
        minutes = news["minutes_until"]

        # High impact: block 30 min before + 30 min after
        if news["impact"] == "High":
            if 0 <= minutes <= NEWS_MINUTES_BEFORE:
                blocking.append(news)
            if -NEWS_MINUTES_AFTER <= minutes < 0:
                blocking.append(news)

        # Medium + gold-related: block 15 min before + 15 min after
        if news["impact"] == "Medium" and news["gold_related"]:
            if 0 <= minutes <= 15:
                blocking.append(news)
            if -15 <= minutes < 0:
                blocking.append(news)

    if blocking:
        reasons = []
        for n in blocking:
            if n["minutes_until"] > 0:
                reasons.append(f"⏳ {n['title']} in {n['minutes_until']:.0f}min ({n['impact']})")
            else:
                reasons.append(f"⏰ {n['title']} {abs(n['minutes_until']):.0f}min ago ({n['impact']})")
        return False, "\n".join(reasons), blocking

    return True, "✅ No blocking news", relevant


# =====================================================
# UPCOMING NEWS FOR ALERTS
# =====================================================

def get_upcoming_news(hours=12):
    """Get upcoming high impact news for notifications"""
    all_news = fetch_calendar()
    if not all_news:
        return []

    relevant = get_relevant_news(all_news, hours_ahead=hours)
    high = [n for n in relevant if n["impact"] == "High" or (n["impact"] == "Medium" and n["gold_related"])]

    return high[:5]


# =====================================================
# FORMAT NEWS ALERT
# =====================================================

def format_news_alert(news_list):
    if not news_list:
        return None

    msg = "📰 <b>تنبيه أخبار اقتصادية</b>\n\n━━━━━━━━━━━━━━━━━━━━\n\n"

    for n in news_list:
        if n["impact"] == "High":
            icon = "🔴"
        elif n["impact"] == "Medium":
            icon = "🟡"
        else:
            icon = "🟢"

        minutes = n["minutes_until"]

        if minutes > 0:
            time_str = f"بعد {minutes:.0f} دقيقة"
        elif minutes == 0:
            time_str = "دابا"
        else:
            time_str = f"منذ {abs(minutes):.0f} دقيقة"

        gold_tag = " 🥇" if n["gold_related"] else ""

        msg += f"{icon} <b>{n['title']}</b>{gold_tag}\n"
        msg += f"   🌍 {n['country']} | ⏱ {time_str}\n"
        if n["forecast"]:
            msg += f"   📊 التوقع: {n['forecast']}"
            if n["previous"]:
                msg += f" | السابق: {n['previous']}"
            msg += "\n"
        msg += "\n"

    msg += "━━━━━━━━━━━━━━━━━━━━\n"
    msg += "🤖 <b>MEHDI GOLD AI PRO</b>"

    return msg


# =====================================================
# FORMAT BLOCKED TRADE
# =====================================================

def format_trade_blocked(reason):
    return f"""
🚫 <b>تم حظر الصفقة - فلتر الأخبار</b>

━━━━━━━━━━━━━━━━━━━━

📰 <b>الخبر المانع:</b>
{reason}

━━━━━━━━━━━━━━━━━━━━

⚠️ <b>خبر عالي التأثير تم رصده</b>
🛑 البوت يحظر الصفقات 30 دقيقة قبل وبعد الأخبار العالية
🛑 البوت يحظر 15 دقيقة للأخبار المتوسطة المتعلقة بالذهب

━━━━━━━━━━━━━━━━━━━━

🤖 <b>MEHDI GOLD AI PRO - السلامة أولاً</b>
"""


# =====================================================
# TEST
# =====================================================

if __name__ == "__main__":
    print("=== MEHDI GOLD AI PRO - NEWS FILTER ===\n")

    print("Fetching economic calendar...")
    news = fetch_calendar(force_refresh=True)

    if news:
        print(f"\nTotal events: {len(news)}")

        relevant = get_relevant_news(news, hours_ahead=48)
        print(f"Relevant (USD/EUR/GBP/CNY, High/Medium): {len(relevant)}")

        print("\n--- Upcoming High Impact (next 48h) ---")
        for n in relevant:
            if n["impact"] == "High":
                gold = " 🥇" if n["gold_related"] else ""
                print(f"🔴 {n['title']}{gold}")
                print(f"   {n['country']} | {n['date'].strftime('%Y-%m-%d %H:%M UTC')}")
                mins = n['minutes_until']
                if mins > 0:
                    print(f"   ⏳ in {mins:.0f} min ({mins/60:.1f}h)")
                else:
                    print(f"   ⏰ {abs(mins):.0f} min ago")
                if n["forecast"]:
                    print(f"   📊 Forecast: {n['forecast']} | Prev: {n['previous']}")
                print()

        safe, reason, blocking = is_safe_to_trade()
        print(f"Safe to trade now: {safe}")
        print(f"Reason: {reason}")
        if blocking:
            print(f"Blocking: {len(blocking)} news")
            alert = format_news_alert(blocking)
            print(alert[:200])
    else:
        print("Failed to fetch - API may be rate limited")
        print("Will work when rate limit resets (~1 hour)")
