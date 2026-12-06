# lossmit-timeline-check

Check mortgage servicing dates against Regulation X loss-mitigation timing rules.

[![Checks](https://github.com/bde-labs/lossmit-timeline-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/lossmit-timeline-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/lossmit-timeline-check lossmit-timeline-check path/to/timeline.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/lossmit-timeline-check
lossmit-timeline-check path/to/timeline.json

# Or clone the repository and run the module
git clone https://github.com/bde-labs/lossmit-timeline-check.git && cd lossmit-timeline-check
python3 -B -m lossmit_timeline_check samples/clean.json
```

A clean run of the bundled sample prints:

```
samples/clean.json protections: complete=2026-03-02 days_to_sale=91 ack_rule=yes eval_rule=yes response_window=14 appeal_required=yes
samples/clean.json deadline ack-notice by starts=2026-02-20 deadline=2026-02-27 actual=2026-02-24 days_off=0
samples/clean.json deadline complete-notice by starts=2026-03-02 deadline=2026-03-09 actual=2026-03-05 days_off=0
samples/clean.json deadline evaluation by starts=2026-03-02 deadline=2026-04-01 actual=2026-03-25 days_off=0
samples/clean.json deadline response-window not-before starts=2026-03-25 deadline=2026-04-08 actual=2026-04-08 days_off=0
samples/clean.json deadline appeal-window not-before starts=2026-03-25 deadline=2026-04-08 actual=2026-04-08 days_off=0
not checked: whether an application is complete in fact, transferee-servicer rules in (k), small servicers, the (c)(3)(ii)(A) and (C) and (c)(4) exceptions, state law, Official Interpretations, Servicemembers rules
```

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/lossmit-timeline-check/issues) or start a [discussion](https://github.com/bde-labs/lossmit-timeline-check/discussions). Run `bash check` from the repository root to verify all tests offline.

An offline checker for **made-up** mortgage servicing timelines against the loss-mitigation timing rules in Regulation X, 12 CFR 1024.41 (eCFR text for 2025-07-15).

**Engineering demo on made-up dates. Not legal advice.** The Official Interpretations (Supplement I to part 1024) and state law can change the answer. Never put a real borrower, loan or servicer in an input file.

## Run

    python3 -B -m lossmit_timeline_check [--json] FILE.json...

Exit 0 when clean, 1 when any finding is an `error`, 2 for an unreadable or invalid file or a usage error.

## Input

One JSON object with exactly two keys: `oldest_unpaid_due_date` (`YYYY-MM-DD`) and `events`. `events` may hold these dates: `application_received`, `application_complete`, `ack_notice`, `complete_notice`, `evaluation_notice`, `offer_notice`, `borrower_response_deadline_stated`, `appeal_deadline_stated`, `appeal_filed`, `appeal_notice`, `first_filing`, `judgment_motion`, `sale_date`; and these `true`/`false` flags: `denial_notice_without_appeal`, `appeal_period_expired`, `appeal_denied`, `all_options_rejected`, `failed_to_perform`, `due_on_sale_foreclosure`, `joining_lienholder_action`. Anything else is rejected. Dates must lie in 2021-01-01 to 2099-12-31.

## What it checks

- (b)(2)(i)(B) acknowledgment and (c)(3)(i) complete-application notice: 5 business days.
- (c)(1) decision within 30 days; (e)(1) 14- or 7-day response window; (h) appeal window, 30-day appeal decision; (e)(2)(iii) response deadline after an appeal.
- (f)(1) first filing only when more than 120 days delinquent; (f)(2) and (g) holds after a complete application. The (g) holds on a `judgment_motion` or `sale_date` apply with or without a `first_filing` date.
- (b)(3) protections fixed as of the date the complete application arrives; no sale date counts as 90 or more days.

## Choices this tool makes

- Business days skip Saturdays, Sundays and the 11 legal public holidays of 5 U.S.C. 6103(a) on their calendar dates. An observed weekday (for example Friday 2026-07-03) is treated as a business day.
- Days delinquent = first filing date minus the oldest unpaid due date (the due date is day 0). A warning is printed within one day of 120.
- "The period set forth in paragraph (f)" is read as "before the first notice or filing", so a complete application on or before the first filing (same day included) counts as received in that period.
- `offer_notice` starts both the response window and the appeal window. With no `offer_notice` there is no window row.
- The hold flags carry no date; the tool does not check that a denial, rejection or failure to perform came before the filing or motion.
- A missing notice is a warning once its deadline is before the latest date in the input. This applies to the acknowledgment, the complete-application notice, the evaluation notice and the appeal notice. The latest date is the as-of date.
- Any hold flag shows that an evaluation was sent, so a missing `evaluation_notice` gives no warning then. `appeal_denied` does the same for a missing `appeal_notice`.
- A protected complete application with a `sale_date` and no hold flag always gives a `sale-hold` warning.
- `filing-during-review` (paragraph (f)(2)) and `sale-hold` (paragraph (g)) are separate checks. A filing made during review does not stop the motion and sale checks.
- The (c)(3)(ii)(A) exception is not modelled, so a missing complete-application notice can be a false warning when the acknowledgment already said the application was complete.

## Not checked

Whether an application is complete in fact, transferee-servicer rules in (k), small servicers, the (c)(3)(ii)(A) and (C) and (c)(4) exceptions, state law, Official Interpretations, Servicemembers rules.
