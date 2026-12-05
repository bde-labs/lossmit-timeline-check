import json
import sys

from .checks import check_timeline
from .timeline import InputError, MAX_BYTES, load_timeline

USAGE = 'usage: python3 -B -m lossmit_timeline_check [--json] FILE.json...'
FOOTER = 'not checked: whether an application is complete in fact, transferee-servicer rules in (k), small servicers, the (c)(3)(ii)(A) and (C) and (c)(4) exceptions, state law, Official Interpretations, Servicemembers rules'


def read_file(path):
    with open(path, 'rb') as source:
        return source.read(MAX_BYTES + 1)


def to_json(name, report):
    p = report.protections
    protections = None if p is None or p.complete is None else {
        'complete': p.complete.isoformat(), 'days_to_sale': p.days_to_sale,
        'ack_rule': p.ack_rule, 'eval_rule': p.eval_rule,
        'response_window': p.response_window, 'appeal_required': p.appeal_required}
    return {'file': name, 'findings': [
        {'check': f.check_id, 'severity': f.severity, 'message': f.message, 'cite': f.cite}
        for f in report.findings], 'protections': protections,
        'deadlines': [{'rule': row.rule, 'kind': row.kind, 'starts': row.starts.isoformat(),
                       'deadline': row.deadline.isoformat(),
                       'actual': None if row.actual is None else row.actual.isoformat(),
                       'days_off': row.days_off} for row in report.rows]}


def render(name, report):
    lines = [f'{name} {f.check_id} {f.severity}: {f.message} [{f.cite}]' for f in report.findings]
    p = report.protections
    if p is None or p.complete is None:
        lines.append(f'{name} protections: no application_complete date')
    else:
        yesno = lambda value: 'yes' if value else 'no'
        distance = 'none' if p.days_to_sale is None else str(p.days_to_sale)
        window = 'none' if p.response_window is None else str(p.response_window)
        lines.append(f'{name} protections: complete={p.complete} days_to_sale={distance} ack_rule={yesno(p.ack_rule)} eval_rule={yesno(p.eval_rule)} response_window={window} appeal_required={yesno(p.appeal_required)}')
    for row in report.rows:
        actual = '-' if row.actual is None else row.actual.isoformat()
        off = '-' if row.days_off is None else str(row.days_off)
        lines.append(f'{name} deadline {row.rule} {row.kind} starts={row.starts} deadline={row.deadline} actual={actual} days_off={off}')
    return '\n'.join(lines) + '\n'


def main(argv, stdout, stderr, reader=read_file):
    json_mode = False
    files = []
    for arg in argv:
        if arg == '--json' and not json_mode:
            json_mode = True
        elif arg.startswith('-'):
            stderr.write(USAGE + '\n')
            return 2
        else:
            files.append(arg)
    if not files:
        stderr.write(USAGE + '\n')
        return 2
    results = []
    status = 0
    for name in files:
        try:
            timeline = load_timeline(reader(name))
        except OSError:
            stderr.write(f'{name}: input error: cannot read file\n')
            status = 2
            continue
        except InputError as exc:
            stderr.write(f'{name}: input error: {exc.message}\n')
            status = 2
            continue
        report = check_timeline(timeline)
        if report.has_error and status == 0:
            status = 1
        if json_mode:
            results.append(to_json(name, report))
        else:
            stdout.write(render(name, report))
    if json_mode:
        stdout.write(json.dumps({'files': results, 'not_checked': FOOTER}, indent=2, sort_keys=True) + '\n')
    else:
        stdout.write(FOOTER + '\n')
    return status


def main_cli():
    return main(sys.argv[1:], sys.stdout, sys.stderr)
