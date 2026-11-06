"""Recover source-observed bracket alarm frames after bounded model repair.

Only known action roles and fully matched fields are recovered. The generated
rules still pass the ordinary DATA template, field and full-sample checks.
Unknown alarm layouts remain unresolved for model or manual review.
"""
import hashlib
import re

from parsing.profile import MessageRule


TOKEN = r'[^\]\s\r\n]+'
TEXT = r'[^\]\r\n]*'
CORE = rf'\[(?P<alarm_id>{TOKEN})\]\[(?P<module>{TOKEN})\]'
FRAMES = (
    ('act', 'alarm_act', None, rf'\[ACT\]{CORE}\[(?P<alarm_message>{TEXT})\]\[Severity:(?P<severity>\d+)\]'),
    ('clr', 'alarm_clr', None, rf'\[CLR\]{CORE}\[Severity:(?P<severity>\d+)\]'),
    ('clr_plain', 'alarm_clr', None, rf'\[CLR\]{CORE}'),
    ('rcv', 'alarm_rcv', None, rf'\[RCV\]{CORE}\[Severity:(?P<severity>\d+)\]'
     rf'\[By:(?P<rcv_by>[^,\]\r\n]*),[ \t]*RID:(?P<rid>{TOKEN})->(?P<response>{TOKEN})\]'),
)


def _observed_rule(message):
    """Return a rule only when the entire observed message fits one frame."""
    prefixes = ('', r'\[(?P<alarm_source>[^\]\r\n]+)\][ \t]*')
    for prefix in prefixes:
        for name, role, level, frame in FRAMES:
            pattern = '^' + prefix + frame + '$'
            if re.fullmatch(pattern, message):
                key = hashlib.sha256(pattern.encode('utf-8')).hexdigest()[:12]
                return MessageRule(id=f'source_alarm_{name}_{key}', regex=pattern,
                                   template='', event_type=role, level=level)
    return None


def recover_observed_alarm_rules(profile, sample, checked):
    """Add only missing, unambiguous ACT/CLR/RCV frames from actual sample rows."""
    kind = profile.log_types[0]
    if kind.log_type != 'alarm':
        return profile, []
    header = re.compile(kind.header.regex)
    rows = {(row.source_file, row.line_no): row for row in sample.block + sample.lines}
    existing = {rule.regex for rule in kind.rules}
    additions, repairs = [], []
    for issue in checked['issues']:
        if 'no_rule_matched' not in issue.get('problems', ()):
            continue
        row = rows.get((issue.get('source_file'), issue.get('line_no')))
        if row is None:
            continue
        head = header.match(row.text)
        if head is None:
            continue
        rule = _observed_rule(row.text[head.end():])
        if rule is None or rule.regex in existing:
            continue
        existing.add(rule.regex)
        additions.append(rule)
        repairs.append(dict(rule_id=rule.id, repair_kind='source_observed_alarm_frame',
                            source_file=row.source_file, line_no=row.line_no,
                            problems=['no_rule_matched']))
    if not additions:
        return profile, []
    updated = kind.model_copy(update={'rules':additions + kind.rules})
    return profile.model_copy(update={'log_types':[updated]}), repairs
