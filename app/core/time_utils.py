from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

IST_FALLBACK = timezone(timedelta(hours=5, minutes=30), name="IST")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Ensure a datetime is timezone-aware in UTC (handles SQLite naive values)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_display_tz(tz_name: str = "Asia/Kolkata") -> tzinfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name == "Asia/Kolkata":
            return IST_FALLBACK
        return timezone.utc


def _fmt_time_12h(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def format_event_time_display(
    start_at: datetime,
    end_at: datetime | None = None,
    tz_name: str = "Asia/Kolkata",
) -> str:
    """Format event start/end into a bold-ready display string (default IST for VIT Vellore)."""
    tz = get_display_tz(tz_name)
    start_local = ensure_utc(start_at).astimezone(tz)
    tz_label = "IST" if tz_name == "Asia/Kolkata" else (start_local.tzname() or "UTC")

    date_part = start_local.strftime("%a, %d %b %Y")
    start_time = _fmt_time_12h(start_local)

    if end_at is None:
        return f"{date_part} · {start_time} {tz_label}"

    end_local = ensure_utc(end_at).astimezone(tz)
    end_time = _fmt_time_12h(end_local)
    if start_local.date() == end_local.date():
        return f"{date_part} · {start_time} – {end_time} {tz_label}"

    end_date_part = end_local.strftime("%a, %d %b %Y")
    return f"{date_part}, {start_time} – {end_date_part}, {end_time} {tz_label}"
