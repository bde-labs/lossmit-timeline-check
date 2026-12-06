from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional
from .calendar_rules import add_business_days, add_days
from .timeline import Timeline


@dataclass(frozen=True)
class Finding:
    check_id: str
    severity: str
    message: str
    cite: str


@dataclass(frozen=True)
class Row:
    rule: str
    kind: str
    starts: date
    deadline: date
    actual: Optional[date]

    @property
    def days_off(self) -> Optional[int]:
        if self.actual is None:
            return None
        delta = (self.actual - self.deadline).days
        return max(0, delta if self.kind == 'by' else -delta)


@dataclass(frozen=True)
class Protections:
    complete: Optional[date]
    days_to_sale: Optional[int]
    ack_rule: bool
    eval_rule: bool
    response_window: Optional[int]
    appeal_required: bool


@dataclass
class Report:
    findings: List[Finding] = field(default_factory=list)
    rows: List[Row] = field(default_factory=list)
    protections: Optional[Protections] = None

    @property
    def has_error(self) -> bool:
        return any(f.severity == 'error' for f in self.findings)


HOLD_FLAGS = ('denial_notice_without_appeal', 'appeal_period_expired', 'appeal_denied',
              'all_options_rejected', 'failed_to_perform')


def n_days(n: int) -> str:
    return '{} day{}'.format(n, '' if n == 1 else 's')


def protections_for(t: Timeline) -> Protections:
    received, complete, sale, filing = (t.get(k) for k in
        ('application_received', 'application_complete', 'sale_date', 'first_filing'))
    ack = received is not None and (sale is None or (sale - received).days >= 45)
    if complete is None:
        return Protections(None, None, ack, False, None, False)
    distance = None if sale is None else (sale - complete).days
    evaluate = distance is None or distance > 37
    window = 14 if distance is None or distance >= 90 else 7 if distance > 37 else None
    pre_foreclosure_review = (
        not (t.flag('due_on_sale_foreclosure') or t.flag('joining_lienholder_action'))
        and (complete - t.oldest_unpaid_due_date).days <= 120
    )
    appeal = (
        distance is None
        or distance >= 90
        or filing is None
        or complete <= filing
        or pre_foreclosure_review
    )
    return Protections(complete, distance, ack, evaluate, window, appeal)


def check_timeline(t: Timeline) -> Report:
    p = protections_for(t)
    r = Report(protections=p)
    latest = max([t.oldest_unpaid_due_date] + list(t.dates.values()))
    received, complete, filing, sale = (t.get(k) for k in
        ('application_received', 'application_complete', 'first_filing', 'sale_date'))

    held = any(t.flag(k) for k in HOLD_FLAGS)

    def finding(key, severity, message, cite):
        r.findings.append(Finding(key, severity, message, cite))

    def notice(start, key, rule, label, cite):
        due = add_business_days(start, 5)
        actual = t.get(key)
        r.rows.append(Row(rule, 'by', start, due, actual))
        if actual is not None and actual > due:
            finding(rule + '-late' if rule != 'ack-notice' else 'ack-late', 'error',
                    f'{label} {actual} is {n_days((actual - due).days)} after the deadline {due} (5 business days after {start})', cite)
        elif actual is None and due < latest:
            finding(rule + '-missing' if rule != 'ack-notice' else 'ack-missing', 'warning',
                    f'no {key}; the deadline {due} (5 business days after {start}) has passed', cite)

    if received is not None and p.ack_rule:
        notice(received, 'ack_notice', 'ack-notice', 'acknowledgment', '12 CFR 1024.41(b)(2)(i)(B)')
    offer = t.get('offer_notice')
    response = t.get('borrower_response_deadline_stated')
    if complete is not None and p.eval_rule:
        notice(complete, 'complete_notice', 'complete-notice', 'complete-application notice', '12 CFR 1024.41(c)(3)(i)')
        due = add_days(complete, 30)
        actual = t.get('evaluation_notice')
        r.rows.append(Row('evaluation', 'by', complete, due, actual))
        if actual is not None and actual > due:
            finding('eval-late', 'error', f'evaluation notice {actual} is {n_days((actual-due).days)} after the deadline {due} (30 days after {complete})', '12 CFR 1024.41(c)(1)')
        elif actual is None and due < latest and not held:
            finding('eval-missing', 'warning', f'no evaluation_notice; the deadline {due} (30 days after {complete}) has passed', '12 CFR 1024.41(c)(1)')
        if offer is not None and p.response_window is not None:
            earliest = add_days(offer, p.response_window)
            r.rows.append(Row('response-window', 'not-before', offer, earliest, response))
            if response is not None and response < earliest:
                finding('response-short', 'error', f'stated response deadline {response} is {n_days((earliest-response).days)} before the earliest allowed {earliest} ({p.response_window} days after the offer {offer})', '12 CFR 1024.41(e)(1)')
    if complete is not None and p.appeal_required:
        if offer is not None:
            earliest = add_days(offer, 14)
            actual = t.get('appeal_deadline_stated')
            r.rows.append(Row('appeal-window', 'not-before', offer, earliest, actual))
            if actual is not None and actual < earliest:
                finding('appeal-window-short', 'error', f'stated appeal deadline {actual} is {n_days((earliest-actual).days)} before the earliest allowed {earliest} (14 days after the offer {offer})', '12 CFR 1024.41(h)(2)')
        filed, appeal_notice = t.get('appeal_filed'), t.get('appeal_notice')
        if filed is not None:
            due = add_days(filed, 30)
            r.rows.append(Row('appeal-decision', 'by', filed, due, appeal_notice))
            if appeal_notice is not None and appeal_notice > due:
                finding('appeal-late', 'error', f'appeal notice {appeal_notice} is {n_days((appeal_notice-due).days)} after the deadline {due} (30 days after the appeal {filed})', '12 CFR 1024.41(h)(4)')
            elif appeal_notice is None and due < latest and not t.flag('appeal_denied'):
                finding('appeal-missing', 'warning', f'no appeal_notice; the deadline {due} (30 days after the appeal {filed}) has passed', '12 CFR 1024.41(h)(4)')
        if appeal_notice is not None:
            earliest = add_days(appeal_notice, 14)
            r.rows.append(Row('response-after-appeal', 'not-before', appeal_notice, earliest, response))
            if response is not None and response < earliest:
                finding('response-not-extended', 'warning', f'stated response deadline {response} is before {earliest} (14 days after the appeal notice {appeal_notice})', '12 CFR 1024.41(e)(2)(iii)')
    if filing is not None and not (t.flag('due_on_sale_foreclosure') or t.flag('joining_lienholder_action')):
        earliest = add_days(t.oldest_unpaid_due_date, 121)
        r.rows.append(Row('first-filing', 'not-before', t.oldest_unpaid_due_date, earliest, filing))
        delinquent = (filing - t.oldest_unpaid_due_date).days
        if delinquent <= 120:
            finding('early-filing', 'error', f'first filing {filing} is {n_days(delinquent)} delinquent; it must be more than 120 (earliest {earliest})', '12 CFR 1024.41(f)(1)')
        if 119 <= delinquent <= 121:
            finding('boundary', 'warning', f'first filing is {n_days(delinquent)} delinquent, within one day of the 120-day line; check how days are counted', '12 CFR 1024.41(f)(1)')
    if complete is not None and not held:
        if filing is not None and complete <= filing:
            finding('filing-during-review', 'error', f'first filing {filing} follows the complete application {complete} and no denial, rejection or failure to perform is recorded', '12 CFR 1024.41(f)(2)')
        # (f)(2) and (g) are separate rules: a filing made during review does not
        # lift the motion and sale holds, so both are checked.
        if p.eval_rule:
            motion = t.get('judgment_motion')
            if motion is not None and motion >= complete:
                finding('sale-hold', 'error', f'judgment motion {motion} follows the complete application {complete} and no denial, rejection or failure to perform is recorded', '12 CFR 1024.41(g)')
            if sale is not None:
                finding('sale-hold', 'warning', f'a sale on {sale} is barred unless a denial, rejection or failure to perform is recorded first', '12 CFR 1024.41(g)')
    if complete is not None and p.days_to_sale is not None and not p.eval_rule:
        finding('no-protection', 'info', f'complete application came {n_days(p.days_to_sale)} before the sale; the more-than-37-day protections do not apply', '12 CFR 1024.41(c)(1), (g)')
    return r
