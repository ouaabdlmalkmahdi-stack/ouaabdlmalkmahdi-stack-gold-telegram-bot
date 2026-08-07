```python
# ============================================================
# MEHDI GOLD AI PRO - NEWS FILTER
# 5-MIN TRADING / UTC NEWS ENGINE
# ============================================================

import requests
import time
from datetime import datetime, timezone

from config import (
    USE_NEWS_FILTER,
    NEWS_MINUTES_BEFORE,
    NEWS_MINUTES_AFTER,
)

# ------------------------------------------------------------
# SETTINGS
# ------------------------------------------------------------

CALENDAR_URL = (
    "https://nfs.faireconomy.media/"
    "ff_calendar_thisweek.json"
)

NEXT_WEEK_URL = (
    "https://nfs.faireconomy.media/"
    "ff_calendar_nextweek.json"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
}

IMPACT_COUNTRIES = {
    "USD",
    "EUR",
    "GBP",
    "CNY",
}

GOLD_KEYWORDS = (
    "gold", "fed", "fomc", "rate", "interest",
    "cpi", "ppi", "nfp", "employment",
    "unemployment", "gdp", "inflation",
    "powell", "treasury", "bond", "yield",
    "tariff", "sanction", "war",
    "retail sales", "durable goods",
    "manufacturing", "pmi",
    "consumer confidence", "jobless",
    "claims", "housing",
)

# Refresh news every 5 minutes
CACHE_TTL = 300

_cached_news = []
_cache_time = 0


# ============================================================
# FETCH CALENDAR
# ============================================================

def fetch_calendar(force_refresh=False):
    global _cached_news, _cache_time

    now = time.time()

    if (
        not force_refresh
        and _cached_news
        and now - _cache_time < CACHE_TTL
    ):
        return _cached_news

    events = []

    for url in (CALENDAR_URL, NEXT_WEEK_URL):
        try:
            r = requests.get(
                url,
                headers=HEADERS,
                timeout=10,
            )

            if r.status_code == 200:
                data = r.json()

                if isinstance(data, list):
                    events.extend(data)

        except Exception as e:
            print(f"News API error: {e}")

    if events:
        # Remove duplicates
        unique = {}

        for item in events:
            key = (
                item.get("title", ""),
                item.get("country", ""),
                item.get("date", ""),
            )
            unique[key] = item

        _cached_news = list(unique.values())
        _cache_time = now

        print(
            f"📰 News updated: "
            f"{len(_cached_news)} events"
        )

    elif _cached_news:
        print("⚠️ News API failed - using last cache")

    return _cached_news


# ============================================================
# DATE PARSER
# ============================================================

def parse_news_date(value):
    if not value:
        return None

    try:
        value = str(value).strip()

        dt = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if dt.tzinfo is None:
            dt = dt.replace(
                tzinfo=timezone.utc
            )

        return dt.astimezone(timezone.utc)

    except Exception:
        return None


# ============================================================
# RELEVANT NEWS
# ============================================================

def get_relevant_news(
    news_list,
    hours_ahead=24,
):
    now = datetime.now(timezone.utc)
    result = []

    for item in news_list:

        impact = str(
            item.get("impact", "")
        ).title()

        country = str(
            item.get("country", "")
        ).upper()

        if impact not in ("High", "Medium"):
            continue

        if country not in IMPACT_COUNTRIES:
            continue

        event_time = parse_news_date(
            item.get("date")
        )

        if event_time is None:
            continue

        minutes = (
            event_time - now
        ).total_seconds() / 60

        # Ignore events older than 3 hours
        if minutes < -180:
            continue

        # Ignore events too far away
        if minutes > hours_ahead * 60:
            continue

        title = str(
            item.get("title", "")
        )

        title_lower = title.lower()

        gold_related = any(
            word in title_lower
            for word in GOLD_KEYWORDS
        )

        result.append({
            "title": title,
            "country": country,
            "impact": impact,
            "date": event_time,
            "forecast": item.get(
                "forecast", ""
            ),
            "previous": item.get(
                "previous", ""
            ),
            "gold_related": gold_related,
            "minutes_until": minutes,
        })

    result.sort(
        key=lambda x: x["date"]
    )

    return result


# ============================================================
# TRADE SAFETY
# ============================================================

def is_safe_to_trade():

    if not USE_NEWS_FILTER:
        return True, "News filter disabled", []

    news = fetch_calendar()

    if not news:
        # Fail-safe:
        # if calendar unavailable, DO NOT blindly trade
        return (
            False,
            "⚠️ News calendar unavailable",
            [],
        )

    relevant = get_relevant_news(
        news,
        hours_ahead=6,
    )

    blocking = []

    for item in relevant:

        minutes = item["minutes_until"]

        # ----------------------------------------
        # HIGH IMPACT
        # ----------------------------------------

        if item["impact"] == "High":

            if (
                -NEWS_MINUTES_AFTER
                <= minutes
                <= NEWS_MINUTES_BEFORE
            ):
                blocking.append(item)

        # ----------------------------------------
        # MEDIUM GOLD NEWS
        # ----------------------------------------

        elif (
            item["impact"] == "Medium"
            and item["gold_related"]
        ):

            if -15 <= minutes <= 15:
                blocking.append(item)

    if blocking:

        reasons = []

        for item in blocking:

            minutes = item[
                "minutes_until"
            ]

            if minutes >= 0:
                text = (
                    f"⏳ {item['title']} "
                    f"بعد {minutes:.0f} دقيقة"
                )
            else:
                text = (
                    f"⏰ {item['title']} "
                    f"منذ {abs(minutes):.0f} دقيقة"
                )

            reasons.append(text)

        return (
            False,
            "\n".join(reasons),
            blocking,
        )

    return (
        True,
        "✅ No blocking news",
        relevant,
    )


# ============================================================
# UPCOMING NEWS
# ============================================================

def get_upcoming_news(hours=12):

    news = fetch_calendar()

    if not news:
        return []

    relevant = get_relevant_news(
        news,
        hours_ahead=hours,
    )

    result = []

    for item in relevant:

        if item["impact"] == "High":
            result.append(item)

        elif (
            item["impact"] == "Medium"
            and item["gold_related"]
        ):
            result.append(item)

    return result[:10]


# ============================================================
# TELEGRAM NEWS ALERT
# ============================================================

def format_news_alert(news_list):

    if not news_list:
        return None

    lines = [
        "📰 <b>تنبيه اقتصادي</b>",
        "━━━━━━━━━━━━━━",
    ]

    for n in news_list:

        icon = (
            "🔴"
            if n["impact"] == "High"
            else "🟡"
        )

        minutes = n["minutes_until"]

        if minutes > 0:
            timing = (
                f"بعد {minutes:.0f} دقيقة"
            )
        elif minutes >= -1:
            timing = "🔥 دابا"
        else:
            timing = (
                f"منذ {abs(minutes):.0f} دقيقة"
            )

        gold = (
            " 🥇"
            if n["gold_related"]
            else ""
        )

        lines.append(
            f"{icon} <b>{n['title']}</b>{gold}"
        )

        lines.append(
            f"🌍 {n['country']} • "
            f"⏱ {timing}"
        )

        if n["forecast"]:
            forecast = str(
                n["forecast"]
            )

            previous = str(
                n["previous"]
            )

            if previous:
                lines.append(
                    f"📊 {forecast} "
                    f"| السابق {previous}"
                )
            else:
                lines.append(
                    f"📊 {forecast}"
                )

        lines.append("")

    lines.append(
        "━━━━━━━━━━━━━━"
    )
    lines.append(
        "🤖 <b>MEHDI GOLD AI PRO</b>"
    )

    return "\n".join(lines)


# ============================================================
# BLOCK MESSAGE
# ============================================================

def format_trade_blocked(reason):

    return (
        "🚫 <b>الصفقة محظورة مؤقتاً</b>\n"
        "━━━━━━━━━━━━━━\n"
        f"📰 {reason}\n"
        "━━━━━━━━━━━━━━\n"
        "🔴 خبر عالي التأثير\n"
        f"🛑 الحظر: "
        f"{NEWS_MINUTES_BEFORE} دقيقة قبل "
        f"/ {NEWS_MINUTES_AFTER} دقيقة بعد\n"
        "━━━━━━━━━━━━━━\n"
        "🤖 MEHDI GOLD AI PRO"
    )


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    print(
        "=== MEHDI GOLD AI PRO NEWS TEST ==="
    )

    news = fetch_calendar(
        force_refresh=True
    )

    print(
        f"Events: {len(news)}"
    )

    relevant = get_relevant_news(
        news,
        hours_ahead=48,
    )

    for n in relevant:

        print(
            f"{n['impact']} | "
            f"{n['country']} | "
            f"{n['title']} | "
            f"{n['minutes_until']:.0f} min"
        )

    safe, reason, blocking = (
        is_safe_to_trade()
    )

    print(
        f"\nSafe: {safe}"
    )

    print(
        f"Reason:\n{reason}"
    )
```
