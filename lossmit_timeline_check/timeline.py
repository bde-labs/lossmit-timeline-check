import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional
from .calendar_rules import DateError, parse_date

DATE_KEYS = ('application_received', 'application_complete', 'ack_notice', 'complete_notice',
             'evaluation_notice', 'offer_notice', 'borrower_response_deadline_stated',
             'appeal_deadline_stated', 'appeal_filed', 'appeal_notice', 'first_filing',
             'judgment_motion', 'sale_date')
FLAG_KEYS = ('denial_notice_without_appeal', 'appeal_period_expired', 'appeal_denied',
             'all_options_rejected', 'failed_to_perform', 'due_on_sale_foreclosure',
             'joining_lienholder_action')
MAX_BYTES = 1_000_000
MAX_JSON_DEPTH = 64
_JSON_STRUCT_RE = re.compile(r'["\[\]{}]')


def _exceeds_json_depth(text: str, limit: int = MAX_JSON_DEPTH) -> bool:
    depth = 0
    pos = 0
    n = len(text)
    while pos < n:
        match = _JSON_STRUCT_RE.search(text, pos)
        if match is None:
            return False
        ch = match.group()
        pos = match.end()
        if ch == '"':
            while pos < n:
                end = text.find('"', pos)
                if end == -1:
                    return False
                bs = end - 1
                while bs >= pos and text[bs] == '\\':
                    bs -= 1
                pos = end + 1
                if (end - 1 - bs) % 2 == 0:
                    break
        elif ch in '[{':
            depth += 1
            if depth > limit:
                return True
        elif depth > 0:
            depth -= 1
    return False


class InputError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Timeline:
    oldest_unpaid_due_date: date
    dates: Dict[str, date]
    flags: Dict[str, bool]

    def get(self, key: str) -> Optional[date]:
        return self.dates.get(key)

    def flag(self, key: str) -> bool:
        return self.flags.get(key, False)


def load_timeline(data: bytes) -> Timeline:
    if len(data) > MAX_BYTES:
        raise InputError('larger than 1000000 bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise InputError('not UTF-8')
    if _exceeds_json_depth(text):
        raise InputError('nested too deep')

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise InputError('duplicate key ' + json.dumps(key))
            result[key] = value
        return result

    def constant(value):
        raise InputError('NaN and Infinity are not JSON')

    try:
        # No timeline field accepts an integer, so its value is not needed.
        # Avoid the interpreter's integer digit limit while retaining its type.
        obj = json.loads(text, object_pairs_hook=pairs, parse_constant=constant,
                         parse_int=lambda value: 0)
    except json.JSONDecodeError:
        raise InputError('not valid JSON')
    except RecursionError:
        raise InputError('nested too deep')
    if not isinstance(obj, dict):
        raise InputError('top level must be an object')
    for key in obj:
        if key not in ('oldest_unpaid_due_date', 'events'):
            raise InputError('unknown key ' + json.dumps(key))
    for key in ('oldest_unpaid_due_date', 'events'):
        if key not in obj:
            raise InputError('missing ' + json.dumps(key))

    def read_date(key, value):
        if not isinstance(value, str):
            raise InputError(json.dumps(key) + ' must be a date string')
        try:
            return parse_date(value)
        except DateError as exc:
            raise InputError(json.dumps(key) + ': ' + exc.message)

    oldest = read_date('oldest_unpaid_due_date', obj['oldest_unpaid_due_date'])
    events = obj['events']
    if not isinstance(events, dict):
        raise InputError('"events" must be an object')
    dates = {}
    flags = {}
    for key, value in events.items():
        if key in DATE_KEYS:
            dates[key] = read_date(key, value)
        elif key in FLAG_KEYS:
            if type(value) is not bool:
                raise InputError(json.dumps(key) + ' must be true or false')
            flags[key] = value
        else:
            raise InputError('unknown event ' + json.dumps(key))
    if 'first_filing' in dates and dates['first_filing'] < oldest:
        raise InputError('"first_filing" is before "oldest_unpaid_due_date"')
    if ('sale_date' in dates and 'application_complete' in dates and
            dates['sale_date'] < dates['application_complete']):
        raise InputError('"sale_date" is before "application_complete"')
    return Timeline(oldest, dates, flags)
