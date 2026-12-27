from datetime import date, datetime, timedelta, timezone

# India has one time zone and no daylight saving, so a fixed offset is exact. Servers run on UTC.
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


def as_utc(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; everything stored is UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def ist_clock(value: datetime) -> str:
    return as_utc(value).astimezone(IST).strftime("%I:%M %p").lstrip("0")


def next_month(day: date) -> date:
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def month_bounds(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    return first, next_month(first) - timedelta(days=1)
