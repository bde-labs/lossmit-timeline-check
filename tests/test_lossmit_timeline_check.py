import datetime as dt
import io
import json
import os
import unittest

from lossmit_timeline_check import cli
from lossmit_timeline_check.calendar_rules import (
    DateError, add_business_days, legal_public_holidays, parse_date)
from lossmit_timeline_check.checks import check_timeline
from lossmit_timeline_check.timeline import InputError, load_timeline

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = dt.date.fromisoformat


def make(events, oldest="2025-09-01"):
    return json.dumps({"oldest_unpaid_due_date": oldest, "events": events}).encode("utf-8")


def run(events, oldest="2025-09-01"):
    return check_timeline(load_timeline(make(events, oldest)))


# A protected complete application with a sale date and no hold flag
# always adds this warning under 1024.41(g).
SALE_WARN = ("sale-hold", "warning")


def ids(report):
    return [(f.check_id, f.severity) for f in report.findings]


def row(report, rule):
    for r in report.rows:
        if r.rule == rule:
            return r
    return None


class CalendarTests(unittest.TestCase):
    def test_holidays_2026(self):
        self.assertEqual(sorted(d.isoformat() for d in legal_public_holidays(2026)), [
            "2026-01-01", "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19", "2026-07-04",
            "2026-09-07", "2026-10-12", "2026-11-11", "2026-11-26", "2026-12-25"])

    def test_holidays_2027(self):
        self.assertEqual(sorted(d.isoformat() for d in legal_public_holidays(2027)), [
            "2027-01-01", "2027-01-18", "2027-02-15", "2027-05-31", "2027-06-19", "2027-07-04",
            "2027-09-06", "2027-10-11", "2027-11-11", "2027-11-25", "2027-12-25"])

    def test_business_days_thanksgiving(self):
        self.assertEqual(add_business_days(D("2026-11-20"), 5), D("2026-11-30"))

    def test_business_days_juneteenth(self):
        self.assertEqual(add_business_days(D("2026-06-15"), 5), D("2026-06-23"))

    def test_business_days_christmas(self):
        self.assertEqual(add_business_days(D("2026-12-18"), 5), D("2026-12-28"))

    def test_observed_friday_is_business_day(self):
        self.assertEqual(add_business_days(D("2026-07-01"), 5), D("2026-07-08"))

    def test_parse_date_errors(self):
        for text, msg in [("2026-02-30", "not a real calendar date"),
                          ("2026-2-03", "not a date; write YYYY-MM-DD"),
                          ("2026-02-03T00:00", "not a date; write YYYY-MM-DD"),
                          ("２０２６-02-03", "not a date; write YYYY-MM-DD"),
                          ("2020-12-31", "outside the supported range 2021-01-01 to 2099-12-31"),
                          ("2100-01-01", "outside the supported range 2021-01-01 to 2099-12-31")]:
            with self.assertRaises(DateError) as cm:
                parse_date(text)
            self.assertEqual(cm.exception.message, msg)


class AcknowledgeTests(unittest.TestCase):
    def test_ack_late_one_day(self):
        r = run({"application_received": "2026-11-20", "ack_notice": "2026-12-01"})
        self.assertEqual(ids(r), [("ack-late", "error")])
        self.assertEqual(r.findings[0].message,
                         "acknowledgment 2026-12-01 is 1 day after the deadline 2026-11-30 (5 business days after 2026-11-20)")
        self.assertEqual(r.rows[0].days_off, 1)

    def test_ack_on_deadline_clean(self):
        self.assertEqual(ids(run({"application_received": "2026-06-15", "ack_notice": "2026-06-23"})), [])

    def test_ack_late_juneteenth(self):
        self.assertEqual(ids(run({"application_received": "2026-06-15", "ack_notice": "2026-06-24"})),
                         [("ack-late", "error")])

    def test_ack_rule_45_days_applies(self):
        r = run({"application_received": "2026-05-31", "ack_notice": "2026-06-30", "sale_date": "2026-07-15"})
        self.assertEqual(ids(r), [("ack-late", "error")])

    def test_ack_rule_44_days_skipped(self):
        r = run({"application_received": "2026-06-01", "ack_notice": "2026-06-30", "sale_date": "2026-07-15"})
        self.assertEqual(ids(r), [])
        self.assertIsNone(row(r, "ack-notice"))

    def test_ack_missing_warning(self):
        r = run({"application_received": "2026-11-20", "first_filing": "2026-12-01"}, oldest="2026-01-01")
        self.assertEqual(ids(r), [("ack-missing", "warning")])

    def test_ack_missing_not_yet_due(self):
        self.assertEqual(ids(run({"application_received": "2026-11-20", "first_filing": "2026-11-30"},
                                 oldest="2026-01-01")), [])

    def test_complete_notice_deadline_thursday(self):
        r = run({"application_complete": "2026-03-05", "complete_notice": "2026-03-13"})
        self.assertEqual(row(r, "complete-notice").deadline, D("2026-03-12"))
        self.assertEqual(ids(r), [("complete-notice-late", "error")])

    def test_complete_notice_missing_warning(self):
        r = run({"application_complete": "2026-03-05", "evaluation_notice": "2026-03-20"})
        self.assertEqual(ids(r), [("complete-notice-missing", "warning")])

    def test_complete_notice_skipped_37_days(self):
        r = run({"application_complete": "2026-03-02", "complete_notice": "2026-03-20", "sale_date": "2026-04-08"})
        self.assertEqual(ids(r), [("no-protection", "info")])


class EvaluateTests(unittest.TestCase):
    BASE = {"application_complete": "2026-03-02", "complete_notice": "2026-03-03"}

    def ev(self, **extra):
        e = dict(self.BASE)
        e.update(extra)
        return run(e)

    def test_eval_deadline_and_late(self):
        r = self.ev(evaluation_notice="2026-04-02")
        self.assertEqual(row(r, "evaluation").deadline, D("2026-04-01"))
        self.assertEqual(ids(r), [("eval-late", "error")])

    def test_eval_on_deadline_clean(self):
        self.assertEqual(ids(self.ev(evaluation_notice="2026-04-01")), [])

    def test_response_short_14(self):
        r = self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25", offer_notice="2026-03-25",
                    borrower_response_deadline_stated="2026-04-01")
        self.assertEqual(ids(r), [("response-short", "error"), SALE_WARN])
        self.assertEqual(r.findings[0].message,
                         "stated response deadline 2026-04-01 is 7 days before the earliest allowed 2026-04-08 (14 days after the offer 2026-03-25)")

    def test_response_14_clean(self):
        self.assertEqual(ids(self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25",
                                     offer_notice="2026-03-25", borrower_response_deadline_stated="2026-04-08")),
                         [SALE_WARN])

    def test_appeal_late(self):
        r = self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25", appeal_filed="2026-04-01",
                    appeal_notice="2026-05-02")
        self.assertEqual(ids(r), [("appeal-late", "error"), SALE_WARN])
        self.assertEqual(row(r, "appeal-decision").deadline, D("2026-05-01"))

    def test_response_not_extended(self):
        r = self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25", offer_notice="2026-03-25",
                    borrower_response_deadline_stated="2026-05-14", appeal_filed="2026-04-01",
                    appeal_notice="2026-05-01")
        self.assertEqual(ids(r), [("response-not-extended", "warning"), SALE_WARN])
        self.assertEqual(row(r, "response-after-appeal").deadline, D("2026-05-15"))

    def test_response_extended_clean(self):
        self.assertEqual(ids(self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25",
                                     offer_notice="2026-03-25", borrower_response_deadline_stated="2026-05-15",
                                     appeal_filed="2026-04-01", appeal_notice="2026-05-01")), [SALE_WARN])

    def test_appeal_window_short(self):
        r = self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25", offer_notice="2026-03-25",
                    appeal_deadline_stated="2026-04-07")
        self.assertEqual(ids(r), [("appeal-window-short", "error"), SALE_WARN])

    def windows(self, sale, filing=None):
        e = {"sale_date": sale, "evaluation_notice": "2026-03-25", "offer_notice": "2026-03-25",
             "borrower_response_deadline_stated": "2026-04-01", "appeal_deadline_stated": "2026-04-01"}
        if filing:
            e["first_filing"] = filing
            e["all_options_rejected"] = True
        return self.ev(**e)

    def test_window_56_days_7_no_appeal(self):
        r = self.windows("2026-04-27", filing="2026-02-01")
        p = r.protections
        self.assertEqual((p.days_to_sale, p.response_window, p.appeal_required), (56, 7, False))
        self.assertEqual(row(r, "response-window").deadline, D("2026-04-01"))
        self.assertEqual(ids(r), [])

    def test_response_short_7(self):
        r = self.ev(sale_date="2026-04-27", evaluation_notice="2026-03-25", offer_notice="2026-03-25",
                    borrower_response_deadline_stated="2026-03-31", first_filing="2026-02-01",
                    all_options_rejected=True)
        self.assertEqual(ids(r), [("response-short", "error")])
        self.assertEqual(r.findings[0].message,
                         "stated response deadline 2026-03-31 is 1 day before the earliest allowed 2026-04-01 (7 days after the offer 2026-03-25)")

    def test_appeal_rules_skipped_without_appeal(self):
        r = self.ev(sale_date="2026-05-30", evaluation_notice="2026-03-25", offer_notice="2026-03-25",
                    appeal_deadline_stated="2026-03-26", appeal_filed="2026-04-01", appeal_notice="2026-06-01",
                    first_filing="2026-02-01", all_options_rejected=True)
        self.assertEqual(ids(r), [])
        self.assertEqual([x.rule for x in r.rows], ["complete-notice", "evaluation", "response-window", "first-filing"])

    def test_window_90_days_14_appeal(self):
        r = self.windows("2026-05-31", filing="2026-02-01")
        p = r.protections
        self.assertEqual((p.days_to_sale, p.response_window, p.appeal_required), (90, 14, True))
        self.assertEqual(ids(r), [("response-short", "error"), ("appeal-window-short", "error")])

    def test_window_89_days_7_no_appeal(self):
        r = self.windows("2026-05-30", filing="2026-02-01")
        p = r.protections
        self.assertEqual((p.days_to_sale, p.response_window, p.appeal_required), (89, 7, False))
        self.assertEqual(ids(r), [])

    def test_window_89_days_f_period_appeal(self):
        r = self.windows("2026-05-30")
        self.assertEqual((r.protections.response_window, r.protections.appeal_required), (7, True))
        self.assertEqual(ids(r), [("appeal-window-short", "error"), SALE_WARN])

    def test_appeal_within_37_days_during_f_period(self):
        r = run({
            "application_complete": "2026-03-02",
            "first_filing": "2026-03-10",
            "sale_date": "2026-04-08",
            "offer_notice": "2026-03-12",
            "appeal_deadline_stated": "2026-03-13",
            "appeal_filed": "2026-03-15",
            "appeal_notice": "2026-04-16",
            "borrower_response_deadline_stated": "2026-04-20",
            "all_options_rejected": True,
        }, oldest="2025-10-01")
        p = r.protections
        self.assertEqual((p.days_to_sale, p.eval_rule, p.response_window, p.appeal_required), (37, False, None, True))
        self.assertEqual(ids(r), [
            ("appeal-window-short", "error"),
            ("appeal-late", "error"),
            ("response-not-extended", "warning"),
            ("no-protection", "info"),
        ])
        self.assertEqual(row(r, "appeal-window").deadline, D("2026-03-26"))
        self.assertEqual(row(r, "appeal-decision").deadline, D("2026-04-14"))
        self.assertEqual(row(r, "response-after-appeal").deadline, D("2026-04-30"))

    def test_appeal_within_37_days_after_first_filing_not_required(self):
        r = run({
            "first_filing": "2026-02-01",
            "application_complete": "2026-03-02",
            "sale_date": "2026-04-08",
            "offer_notice": "2026-03-12",
            "appeal_deadline_stated": "2026-03-13",
            "appeal_filed": "2026-03-15",
            "appeal_notice": "2026-04-16",
        }, oldest="2025-09-01")
        self.assertFalse(r.protections.eval_rule)
        self.assertFalse(r.protections.appeal_required)
        self.assertEqual(ids(r), [("no-protection", "info")])

    def test_appeal_within_37_days_after_early_filing_within_120_days(self):
        # Day 120 from 2026-01-01 is 2026-05-01: still within (f)(1) pre-foreclosure review period.
        r = run({
            "first_filing": "2026-04-01",
            "application_complete": "2026-05-01",
            "sale_date": "2026-06-07",
            "offer_notice": "2026-05-05",
            "appeal_deadline_stated": "2026-05-10",
            "appeal_filed": "2026-05-12",
            "appeal_notice": "2026-06-15",
            "borrower_response_deadline_stated": "2026-06-20",
            "all_options_rejected": True,
        }, oldest="2026-01-01")
        p = r.protections
        self.assertEqual((p.days_to_sale, p.eval_rule, p.response_window, p.appeal_required), (37, False, None, True))
        self.assertEqual(ids(r), [
            ("appeal-window-short", "error"),
            ("appeal-late", "error"),
            ("response-not-extended", "warning"),
            ("early-filing", "error"),
            ("no-protection", "info"),
        ])

    def test_appeal_within_37_days_after_early_filing_past_120_days(self):
        # Day 121 from 2026-01-01 is 2026-05-02: outside (f)(1) pre-foreclosure review period.
        r = run({
            "first_filing": "2026-04-01",
            "application_complete": "2026-05-02",
            "sale_date": "2026-06-08",
            "offer_notice": "2026-05-05",
            "appeal_deadline_stated": "2026-05-10",
            "all_options_rejected": True,
        }, oldest="2026-01-01")
        self.assertFalse(r.protections.eval_rule)
        self.assertFalse(r.protections.appeal_required)
        self.assertEqual(ids(r), [("early-filing", "error"), ("no-protection", "info")])

    def test_appeal_within_120_days_exempt_foreclosure_after_filing(self):
        for flag in ("due_on_sale_foreclosure", "joining_lienholder_action"):
            r = run({
                "first_filing": "2026-04-01",
                "application_complete": "2026-05-01",
                "sale_date": "2026-06-07",
                "offer_notice": "2026-05-05",
                "appeal_deadline_stated": "2026-05-10",
                "all_options_rejected": True,
                flag: True,
            }, oldest="2026-01-01")
            self.assertFalse(r.protections.eval_rule, flag)
            self.assertFalse(r.protections.appeal_required, flag)
            self.assertEqual(ids(r), [("no-protection", "info")], flag)

    def test_eval_missing_after_sale(self):
        # Codex r4795933441: no evaluation_notice, and the sale shows day 30 has passed.
        r = self.ev(sale_date="2026-06-01")
        self.assertEqual(ids(r), [("eval-missing", "warning"), SALE_WARN])
        self.assertEqual(r.findings[0].message,
                         "no evaluation_notice; the deadline 2026-04-01 (30 days after 2026-03-02) has passed")
        self.assertEqual(r.findings[0].cite, "12 CFR 1024.41(c)(1)")
        self.assertIsNone(row(r, "evaluation").actual)

    def test_eval_missing_from_last_date(self):
        # The last date in the input is the as-of date; here it is an appeal.
        self.assertEqual(ids(self.ev(appeal_filed="2026-04-02")), [("eval-missing", "warning")])

    def test_eval_missing_not_yet_due(self):
        self.assertEqual(ids(self.ev(appeal_filed="2026-04-01")), [])
        self.assertEqual(ids(self.ev()), [])

    def test_eval_missing_not_when_37_days(self):
        r = self.ev(sale_date="2026-04-08")
        self.assertEqual(ids(r), [("no-protection", "info")])

    def test_eval_missing_cleared_by_hold_flag(self):
        for flag in ("denial_notice_without_appeal", "appeal_period_expired", "appeal_denied",
                     "all_options_rejected", "failed_to_perform"):
            self.assertEqual(ids(self.ev(sale_date="2026-06-01", **{flag: True})), [], flag)

    def test_appeal_missing_after_sale(self):
        # Codex r4795933448: appeal filed, no appeal_notice, the sale shows day 30 has passed.
        r = self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25", appeal_filed="2026-04-01")
        self.assertEqual(ids(r), [("appeal-missing", "warning"), SALE_WARN])
        self.assertEqual(r.findings[0].message,
                         "no appeal_notice; the deadline 2026-05-01 (30 days after the appeal 2026-04-01) has passed")
        self.assertEqual(r.findings[0].cite, "12 CFR 1024.41(h)(4)")
        self.assertEqual(row(r, "appeal-decision").deadline, D("2026-05-01"))

    def test_appeal_missing_on_deadline_not_yet(self):
        r = self.ev(evaluation_notice="2026-03-25", appeal_filed="2026-04-01", judgment_motion="2026-05-01")
        self.assertEqual(ids(r), [("sale-hold", "error")])

    def test_appeal_missing_day_after_deadline(self):
        r = self.ev(evaluation_notice="2026-03-25", appeal_filed="2026-04-01", judgment_motion="2026-05-02")
        self.assertEqual(ids(r), [("appeal-missing", "warning"), ("sale-hold", "error")])

    def test_appeal_missing_cleared_by_appeal_denied(self):
        self.assertEqual(ids(self.ev(sale_date="2026-06-01", evaluation_notice="2026-03-25",
                                     appeal_filed="2026-04-01", appeal_denied=True)), [])

    def test_appeal_missing_skipped_without_appeal_rule(self):
        r = self.ev(sale_date="2026-05-30", evaluation_notice="2026-03-25", appeal_filed="2026-04-01",
                    first_filing="2026-02-01", all_options_rejected=True)
        self.assertEqual(ids(r), [])
        self.assertIsNone(row(r, "appeal-decision"))

    def test_no_sale_counts_as_90(self):
        r = self.ev(evaluation_notice="2026-03-25")
        p = r.protections
        self.assertEqual((p.days_to_sale, p.eval_rule, p.response_window, p.appeal_required), (None, True, 14, True))

    def test_boundary_37_no_protection(self):
        r = self.ev(sale_date="2026-04-08", evaluation_notice="2026-04-06")
        self.assertEqual(ids(r), [("no-protection", "info")])
        self.assertEqual(r.findings[0].message,
                         "complete application came 37 days before the sale; the more-than-37-day protections do not apply")

    def test_boundary_36_no_protection(self):
        self.assertEqual(ids(self.ev(sale_date="2026-04-07", evaluation_notice="2026-04-06")),
                         [("no-protection", "info")])

    def test_boundary_38_protected(self):
        r = self.ev(sale_date="2026-04-09", evaluation_notice="2026-04-06")
        self.assertEqual((r.protections.eval_rule, r.protections.response_window), (True, 7))
        self.assertEqual(ids(r), [("eval-late", "error"), SALE_WARN])


class ForeclosureTests(unittest.TestCase):
    def filing(self, date, **flags):
        e = {"first_filing": date}
        e.update(flags)
        return run(e, oldest="2026-01-01")

    def test_filing_119(self):
        self.assertEqual(ids(self.filing("2026-04-30")), [("early-filing", "error"), ("boundary", "warning")])

    def test_filing_120(self):
        r = self.filing("2026-05-01")
        self.assertEqual(ids(r), [("early-filing", "error"), ("boundary", "warning")])
        self.assertEqual(r.findings[0].message,
                         "first filing 2026-05-01 is 120 days delinquent; it must be more than 120 (earliest 2026-05-02)")

    def test_filing_121(self):
        self.assertEqual(ids(self.filing("2026-05-02")), [("boundary", "warning")])

    def test_filing_122(self):
        self.assertEqual(ids(self.filing("2026-05-03")), [])

    def test_filing_due_on_sale(self):
        r = self.filing("2026-04-11", due_on_sale_foreclosure=True)
        self.assertEqual(ids(r), [])
        self.assertIsNone(row(r, "first-filing"))

    def test_filing_joining_lienholder(self):
        self.assertEqual(ids(self.filing("2026-04-30", joining_lienholder_action=True)), [])

    HOLD = {"first_filing": "2026-02-01", "application_complete": "2026-03-02", "complete_notice": "2026-03-03",
            "evaluation_notice": "2026-03-20", "sale_date": "2026-06-01", "judgment_motion": "2026-04-15"}

    def test_sale_hold(self):
        self.assertEqual(ids(run(self.HOLD)), [("sale-hold", "error"), ("sale-hold", "warning")])

    def test_sale_hold_motion_before_complete(self):
        e = dict(self.HOLD)
        e["judgment_motion"] = "2026-03-01"
        self.assertEqual(ids(run(e)), [("sale-hold", "warning")])

    def test_sale_hold_motion_without_sale(self):
        e = dict(self.HOLD)
        del e["sale_date"]
        r = run(e)
        self.assertEqual(ids(r), [("sale-hold", "error")])
        self.assertEqual(r.findings[0].message,
                         "judgment motion 2026-04-15 follows the complete application 2026-03-02 and no denial, rejection or failure to perform is recorded")

    def test_sale_hold_cleared(self):
        for flag in ("denial_notice_without_appeal", "appeal_period_expired", "appeal_denied",
                     "all_options_rejected", "failed_to_perform"):
            e = dict(self.HOLD)
            e[flag] = True
            self.assertEqual(ids(run(e)), [], flag)

    def test_sale_hold_not_when_37_days(self):
        e = dict(self.HOLD)
        e["sale_date"] = "2026-04-08"
        self.assertEqual(ids(run(e)), [("no-protection", "info")])

    def test_sale_hold_without_first_filing(self):
        # Codex r4795933435: first_filing is optional; the (g) holds still apply.
        e = dict(self.HOLD)
        del e["first_filing"]
        r = run(e)
        self.assertEqual(ids(r), [("sale-hold", "error"), ("sale-hold", "warning")])
        self.assertEqual(r.findings[0].message,
                         "judgment motion 2026-04-15 follows the complete application 2026-03-02 and no denial, rejection or failure to perform is recorded")
        self.assertEqual(r.findings[1].message,
                         "a sale on 2026-06-01 is barred unless a denial, rejection or failure to perform is recorded first")

    def test_sale_hold_without_first_filing_motion_only(self):
        e = dict(self.HOLD)
        del e["first_filing"], e["sale_date"]
        self.assertEqual(ids(run(e)), [("sale-hold", "error")])

    def test_sale_hold_without_first_filing_sale_only(self):
        e = dict(self.HOLD)
        del e["first_filing"], e["judgment_motion"]
        self.assertEqual(ids(run(e)), [("sale-hold", "warning")])

    def test_sale_hold_without_first_filing_cleared(self):
        for flag in ("denial_notice_without_appeal", "appeal_period_expired", "appeal_denied",
                     "all_options_rejected", "failed_to_perform"):
            e = dict(self.HOLD)
            del e["first_filing"]
            e[flag] = True
            self.assertEqual(ids(run(e)), [], flag)

    def test_sale_hold_without_first_filing_not_when_37_days(self):
        e = dict(self.HOLD)
        del e["first_filing"]
        e["sale_date"] = "2026-04-08"
        self.assertEqual(ids(run(e)), [("no-protection", "info")])

    def test_sale_hold_without_first_filing_motion_before_complete(self):
        e = dict(self.HOLD)
        del e["first_filing"]
        e["judgment_motion"] = "2026-03-01"
        self.assertEqual(ids(run(e)), [("sale-hold", "warning")])

    def test_filing_during_review(self):
        r = run({"application_complete": "2026-03-02", "complete_notice": "2026-03-03",
                 "evaluation_notice": "2026-03-20", "first_filing": "2026-03-10"}, oldest="2025-10-01")
        self.assertEqual(ids(r), [("filing-during-review", "error")])

    def test_filing_during_review_still_checks_sale_hold(self):
        r = run({"application_complete": "2026-03-02", "complete_notice": "2026-03-03",
                 "evaluation_notice": "2026-03-20", "first_filing": "2026-03-10",
                 "sale_date": "2026-06-01"}, oldest="2025-10-01")
        self.assertEqual(ids(r), [("filing-during-review", "error"), ("sale-hold", "warning")])

    def test_filing_during_review_still_checks_judgment_motion(self):
        r = run({"application_complete": "2026-03-02", "complete_notice": "2026-03-03",
                 "evaluation_notice": "2026-03-20", "first_filing": "2026-03-10",
                 "judgment_motion": "2026-04-01", "sale_date": "2026-06-01"}, oldest="2025-10-01")
        self.assertEqual(ids(r), [("filing-during-review", "error"), ("sale-hold", "error"),
                                  ("sale-hold", "warning")])

    def test_filing_same_day_as_complete(self):
        r = run({"application_complete": "2026-03-10", "complete_notice": "2026-03-11",
                 "evaluation_notice": "2026-03-20", "first_filing": "2026-03-10"}, oldest="2025-10-01")
        self.assertEqual(ids(r), [("filing-during-review", "error")])

    def test_filing_during_review_cleared(self):
        for flag in ("denial_notice_without_appeal", "appeal_period_expired", "appeal_denied",
                     "all_options_rejected", "failed_to_perform"):
            r = run({"application_complete": "2026-03-02", "complete_notice": "2026-03-03",
                     "evaluation_notice": "2026-03-20", "first_filing": "2026-03-10", flag: True},
                    oldest="2025-10-01")
            self.assertEqual(ids(r), [], flag)


class InputTests(unittest.TestCase):
    def bad(self, data, msg):
        with self.assertRaises(InputError) as cm:
            load_timeline(data)
        self.assertEqual(cm.exception.message, msg)

    def test_input_errors(self):
        self.bad(make({"sale_date": "2026-02-30"}), '"sale_date": not a real calendar date')
        self.bad(make({}, oldest="01/01/2026"), '"oldest_unpaid_due_date": not a date; write YYYY-MM-DD')
        self.bad(make({"sale_date": 20260301}), '"sale_date" must be a date string')
        self.bad(make({"sale": "2026-03-01"}), 'unknown event "sale"')
        self.bad(make({"failed_to_perform": 1}), '"failed_to_perform" must be true or false')
        self.bad(b'{"events": {}}', 'missing "oldest_unpaid_due_date"')
        self.bad(b'{"oldest_unpaid_due_date": "2026-01-01"}', 'missing "events"')
        self.bad(b'{"oldest_unpaid_due_date": "2026-01-01", "events": [], "x": 1}', 'unknown key "x"')
        self.bad(b'{"oldest_unpaid_due_date": "2026-01-01", "events": []}', '"events" must be an object')
        self.bad(b'{"oldest_unpaid_due_date": "2026-01-01", "events": {}, "events": {}}', 'duplicate key "events"')
        self.bad(make({"first_filing": "2025-08-31"}), '"first_filing" is before "oldest_unpaid_due_date"')
        self.bad(make({"application_complete": "2026-03-02", "sale_date": "2026-03-01"}),
                 '"sale_date" is before "application_complete"')
        self.bad(b'[]', "top level must be an object")
        self.bad(b'\xff', "not UTF-8")
        self.bad(b'{"a": NaN}', "NaN and Infinity are not JSON")
        self.bad(b'{"a": 1,}', "not valid JSON")
        self.bad(b"{", "not valid JSON")
        self.bad(b" " * 1_000_001, "larger than 1000000 bytes")
        self.bad(b"[" * 100000 + b"]" * 100000, "nested too deep")
        self.bad(b"[" * 65 + b"]" * 65, "nested too deep")
        self.bad(b"[" * 64 + b"]" * 64, "top level must be an object")
        quoted = json.dumps({
            "oldest_unpaid_due_date": r'\"' + "[" * 200 + r'\\' + "{" * 200,
            "events": {},
        }).encode("utf-8")
        self.bad(quoted, '"oldest_unpaid_due_date": not a date; write YYYY-MM-DD')


class CliTests(unittest.TestCase):
    def call(self, argv, files):
        out, err = io.StringIO(), io.StringIO()

        def reader(path):
            if path not in files:
                raise OSError("missing")
            return files[path]
        code = cli.main(argv, out, err, reader=reader)
        return code, out.getvalue(), err.getvalue()

    def test_exit_codes(self):
        clean = make({"application_received": "2026-06-15", "ack_notice": "2026-06-23"})
        late = make({"application_received": "2026-06-15", "ack_notice": "2026-06-24"})
        bad = make({"sale_date": "2026-13-01"})
        self.assertEqual(self.call(["a.json"], {"a.json": clean})[0], 0)
        self.assertEqual(self.call(["a.json", "b.json"], {"a.json": clean, "b.json": late})[0], 1)
        code, out, err = self.call(["a.json", "c.json"], {"a.json": late, "c.json": bad})
        self.assertEqual(code, 2)
        self.assertEqual(err, 'c.json: input error: "sale_date": not a real calendar date\n')
        self.assertIn("a.json ack-late error:", out)
        code, out, err = self.call(["gone.json"], {})
        self.assertEqual((code, err), (2, "gone.json: input error: cannot read file\n"))

    def test_usage(self):
        for argv in ([], ["--json"], ["-x", "a.json"], ["--json", "--json", "a.json"]):
            code, out, err = self.call(argv, {})
            self.assertEqual((code, out, err), (2, "", cli.USAGE + "\n"), argv)

    def test_footer_last_line(self):
        code, out, _ = self.call(["a.json"], {"a.json": make({})})
        self.assertEqual(out.splitlines()[-1], cli.FOOTER)
        self.assertEqual(code, 0)

    def test_json_output(self):
        code, out, _ = self.call(["--json", "a.json"], {"a.json": make(
            {"application_received": "2026-11-20", "ack_notice": "2026-12-01"})})
        doc = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(doc["not_checked"], cli.FOOTER)
        self.assertEqual(doc["files"], [{
            "file": "a.json",
            "findings": [{"check": "ack-late", "severity": "error", "cite": "12 CFR 1024.41(b)(2)(i)(B)",
                          "message": "acknowledgment 2026-12-01 is 1 day after the deadline 2026-11-30 (5 business days after 2026-11-20)"}],
            "protections": None,
            "deadlines": [{"rule": "ack-notice", "kind": "by", "starts": "2026-11-20", "deadline": "2026-11-30",
                           "actual": "2026-12-01", "days_off": 1}]}])

    def test_clean_sample_has_no_findings(self):
        report = check_timeline(load_timeline(cli.read_file(os.path.join(HERE, "samples", "clean.json"))))
        self.assertEqual(ids(report), [])

    def test_missing_notices_sample(self):
        path = os.path.join(HERE, "samples", "missing-notices.json")
        report = check_timeline(load_timeline(cli.read_file(path)))
        self.assertEqual(ids(report), [("eval-missing", "warning"), ("appeal-missing", "warning"),
                                       ("sale-hold", "error"), ("sale-hold", "warning")])

    def test_sample_eval_and_response_text(self):
        path = os.path.join(HERE, "samples", "eval-and-response.json")
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["samples/eval-and-response.json"], out, err,
                        reader=lambda p: cli.read_file(path))
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), EXPECTED_EVAL_AND_RESPONSE + cli.FOOTER + "\n")


EXPECTED_EVAL_AND_RESPONSE = """\
samples/eval-and-response.json eval-late error: evaluation notice 2026-04-02 is 1 day after the deadline 2026-04-01 (30 days after 2026-03-02) [12 CFR 1024.41(c)(1)]
samples/eval-and-response.json response-short error: stated response deadline 2026-04-01 is 7 days before the earliest allowed 2026-04-08 (14 days after the offer 2026-03-25) [12 CFR 1024.41(e)(1)]
samples/eval-and-response.json appeal-late error: appeal notice 2026-05-02 is 1 day after the deadline 2026-05-01 (30 days after the appeal 2026-04-01) [12 CFR 1024.41(h)(4)]
samples/eval-and-response.json response-not-extended warning: stated response deadline 2026-04-01 is before 2026-05-16 (14 days after the appeal notice 2026-05-02) [12 CFR 1024.41(e)(2)(iii)]
samples/eval-and-response.json sale-hold warning: a sale on 2026-06-01 is barred unless a denial, rejection or failure to perform is recorded first [12 CFR 1024.41(g)]
samples/eval-and-response.json protections: complete=2026-03-02 days_to_sale=91 ack_rule=no eval_rule=yes response_window=14 appeal_required=yes
samples/eval-and-response.json deadline complete-notice by starts=2026-03-02 deadline=2026-03-09 actual=2026-03-04 days_off=0
samples/eval-and-response.json deadline evaluation by starts=2026-03-02 deadline=2026-04-01 actual=2026-04-02 days_off=1
samples/eval-and-response.json deadline response-window not-before starts=2026-03-25 deadline=2026-04-08 actual=2026-04-01 days_off=7
samples/eval-and-response.json deadline appeal-window not-before starts=2026-03-25 deadline=2026-04-08 actual=- days_off=-
samples/eval-and-response.json deadline appeal-decision by starts=2026-04-01 deadline=2026-05-01 actual=2026-05-02 days_off=1
samples/eval-and-response.json deadline response-after-appeal not-before starts=2026-05-02 deadline=2026-05-16 actual=2026-04-01 days_off=45
"""


if __name__ == "__main__":
    unittest.main()
