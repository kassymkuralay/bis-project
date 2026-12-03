"""Calendar helpers for the gym's Almaty-local business dates.

Class timestamps are stored in UTC, while membership and birth dates are
calendar dates. Keeping the conversion in one place avoids comparing a UTC
date with the local date shown to gym users.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


APPLICATION_TIMEZONE = ZoneInfo("Asia/Almaty")


def application_today(now: datetime | None = None) -> date:
    """Return today's calendar date in the application's Almaty timezone."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(APPLICATION_TIMEZONE).date()


def application_date(moment: datetime) -> date:
    """Convert an aware or UTC-naive timestamp to its Almaty calendar date."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(APPLICATION_TIMEZONE).date()


def application_day_utc_bounds(day: date) -> tuple[datetime, datetime]:
    """Return naive UTC bounds for a local calendar day in TIMESTAMP columns."""
    start = datetime.combine(day, time.min, tzinfo=APPLICATION_TIMEZONE)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=APPLICATION_TIMEZONE)
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        end.astimezone(timezone.utc).replace(tzinfo=None),
    )
