from datetime import date, timedelta


def d(text):
    return date.fromisoformat(text)


def working_days(start, end):
    """Monday to Friday days from start to end, both included. 0 if end is before start."""
    if end < start:
        return 0
    n = 0
    day = start
    while day <= end:
        if day.weekday() < 5:
            n += 1
        day += timedelta(days=1)
    return n


def working_days_between(start, end):
    """Whole working days that passed after start, up to and including end."""
    if end <= start:
        return 0
    return working_days(start + timedelta(days=1), end)
