"""Platform-time helpers shared by the dashboards (all bucketing uses PlatformSettings.timezone)."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from apps.core.services import get_platform_settings

REAL_REVENUE = 0  # §4.9: no payments app yet → revenue is 0; simulated sales are reported separately


def zone():
    return ZoneInfo(get_platform_settings().timezone)


def today():
    return timezone.now().astimezone(zone()).date()


def start_of(day):
    """Aware datetime for 00:00 platform time on `day`."""
    return datetime.combine(day, time.min, tzinfo=zone())


def month_starts(n):
    """First days of the last `n` months (oldest first), current month included."""
    first = today().replace(day=1)
    out = [first]
    for _ in range(n - 1):
        first = (first - timedelta(days=1)).replace(day=1)
        out.append(first)
    return out[::-1]


def per_month(queryset, field, n):
    """[{month: 'YYYY-MM-01', count}] for the last n months (platform time), zeros included."""
    months = month_starts(n)
    rows = (queryset.filter(**{f"{field}__gte": start_of(months[0])})
            .annotate(m=TruncMonth(field, tzinfo=zone())).values("m").annotate(n=Count("pk")))
    counts = {r["m"].date() if hasattr(r["m"], "date") else r["m"]: r["n"] for r in rows}
    return [{"month": m, "count": counts.get(m, 0)} for m in months]


def per_day(queryset, field, days):
    """{date: count} for the last `days` days (platform time)."""
    first = today() - timedelta(days=days - 1)
    rows = (queryset.filter(**{f"{field}__gte": start_of(first)})
            .annotate(d=TruncDate(field, tzinfo=zone())).values("d").annotate(n=Count("pk")))
    return {r["d"]: r["n"] for r in rows}


def pct(part, whole):
    return round(part * 100 / whole) if whole else 0
