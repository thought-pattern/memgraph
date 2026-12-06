import datetime

from mage.date.constants import Units


def to_timedelta(time: int, unit: str) -> datetime.timedelta:
    if unit in Units.MILLISECOND:
        return datetime.timedelta(milliseconds=time)
    elif unit in Units.SECOND:
        return datetime.timedelta(seconds=time)
    elif unit in Units.MINUTE:
        return datetime.timedelta(minutes=time)
    elif unit in Units.HOUR:
        return datetime.timedelta(hours=time)
    elif unit in Units.DAY:
        return datetime.timedelta(days=time)
    else:
        raise TypeError(f"The unit {unit} is not correct.")


MICROSECONDS_PER_MILLISECOND = 1_000
MICROSECONDS_PER_SECOND = 1_000_000
MICROSECONDS_PER_MINUTE = 60_000_000
MICROSECONDS_PER_HOUR = 3_600_000_000
MICROSECONDS_PER_DAY = 86_400_000_000
SECONDS_PER_DAY = 86_400


def truncate_quotient(dividend: int, divisor: int) -> int:
    """Divides two integers with truncation toward zero and no floating-point intermediate."""
    magnitude = abs(dividend) // divisor
    return -magnitude if dividend < 0 else magnitude


def to_int(duration: datetime.timedelta, unit: str) -> int:
    if unit in Units.MILLISECOND:
        divisor = MICROSECONDS_PER_MILLISECOND
    elif unit in Units.SECOND:
        divisor = MICROSECONDS_PER_SECOND
    elif unit in Units.MINUTE:
        divisor = MICROSECONDS_PER_MINUTE
    elif unit in Units.HOUR:
        divisor = MICROSECONDS_PER_HOUR
    elif unit in Units.DAY:
        divisor = MICROSECONDS_PER_DAY
    else:
        raise TypeError(f"The unit {unit} is not correct.")

    total_microseconds = (
        (duration.days * SECONDS_PER_DAY + duration.seconds) * MICROSECONDS_PER_SECOND + duration.microseconds
    )
    return truncate_quotient(total_microseconds, divisor)
