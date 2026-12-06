import re
from datetime import date, timedelta
from typing import Set

MIN_DATE = date(2021, 1, 1)
MAX_DATE = date(2099, 12, 31)


class DateError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def parse_date(text: str) -> date:
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', text):
        raise DateError('not a date; write YYYY-MM-DD')
    try:
        result = date(int(text[:4]), int(text[5:7]), int(text[8:]))
    except ValueError:
        raise DateError('not a real calendar date')
    if not MIN_DATE <= result <= MAX_DATE:
        raise DateError('outside the supported range 2021-01-01 to 2099-12-31')
    return result


def legal_public_holidays(year: int) -> Set[date]:
    def nth(month: int, weekday: int, number: int) -> date:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (number - 1))
    last_may = date(year, 5, 31)
    return {date(year, 1, 1), nth(1, 0, 3), nth(2, 0, 3),
            last_may - timedelta(days=last_may.weekday()), date(year, 6, 19),
            date(year, 7, 4), nth(9, 0, 1), nth(10, 0, 2),
            date(year, 11, 11), nth(11, 3, 4), date(year, 12, 25)}


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in legal_public_holidays(d.year)


def add_days(start: date, n: int) -> date:
    return start + timedelta(days=n)


def add_business_days(start: date, n: int) -> date:
    while n > 0:
        start = add_days(start, 1)
        if is_business_day(start):
            n -= 1
    return start
