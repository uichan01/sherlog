"""Source-backed filename ownership, used only inside the regex worker.

Filename membership alone is not ownership. Require repeated explicit source
tags, an execution boundary, a single owner and the complete owner in the name.
Save the capture in the profile; do not carry a last-seen module between rows.
"""
from collections import defaultdict
from pathlib import PurePosixPath
import re

from parsing.proposal_fields import IDENTIFIER, function_boundary, source_observations


def file_owner_evidence(sample, context):
    if sample.log_type != 'submodule':
        return {}
    context = {**context, 'log_type': sample.log_type}
    rows = {(r.source_file, r.line_no): r for r in sample.block + sample.lines}
    grouped = defaultdict(list)
    for row in rows.values():
        grouped[row.source_file].append(row)
    result = {}
    for source, lines in grouped.items():
        anchors = []
        has_boundary = False
        for row in lines:
            fields = source_observations(row.text, context)
            value = fields.get('submodule', {}).get('value')
            if not value or value == context.get('selected_pm'):
                continue
            anchors.append(dict(line_no=row.line_no, value=value))
            has_boundary |= bool(function_boundary(row.text) or re.search(
                r'\]\s*(?:===>\s*)?(?:Run|End)\s+PROCESS\b', row.text))
        owners = sorted({a['value'] for a in anchors})
        entry = dict(owners=owners, status='unverified', source_file=source)
        result[source] = entry
        if len(owners) > 1:
            entry['status'] = 'mixed'
            continue
        if len(owners) != 1 or len(anchors) < 2 or not has_boundary:
            continue
        owner = owners[0]
        name = PurePosixPath(source).name
        # Underscores may delimit a rotation suffix or be part of the complete
        # observed identifier. A numeric prefix match is never sufficient.
        spans = [(m.start(), m.end()) for m in re.finditer(re.escape(owner), name)
                 if (m.start() == 0 or not name[m.start()-1].isalnum())
                 and (m.end() == len(name) or not name[m.end()].isalnum())]
        if len(spans) != 1:
            continue
        entry.update(status='verified', owner=owner, span=list(spans[0]),
                     evidence_lines=sorted(a['line_no'] for a in anchors)[:8])
    return result


def _match(patterns, name):
    return next((m for p in patterns if (m := re.match(p, name)) is not None), None)


def file_owner_problems(settings, evidence):
    """Validate first-match precedence, full identifiers and mixed files."""
    issues = {}
    for source, fact in evidence.items():
        name = PurePosixPath(source).name
        found = _match(settings.file_patterns, name)
        if found is None:
            continue  # The regular file-coverage check reports this separately.
        captured = found.groupdict().get('submodule')
        problems = []
        if fact['status'] == 'mixed' and captured is not None:
            problems.append('ambiguous_file_submodule')
        elif fact['status'] == 'verified':
            if captured != fact['owner'] or list(found.span('submodule')) != fact['span']:
                problems.append('missing_or_wrong_file_capture:submodule')
        if problems:
            issues[source] = problems
    return issues


def _capture_pattern(name, fact, matched):
    # Preserve supported existing filename metadata rather than silently losing
    # the rotation/date groups which the backend uses to separate streams.
    slots = [(fact['span'][0], fact['span'][1], '(?P<submodule>'+IDENTIFIER.pattern+')')]
    if matched is None or 'submodule' in matched.re.groupindex:
        return None
    for field, value in matched.groupdict().items():
        if field == 'submodule' or value is None:
            continue
        if field == 'hour' and re.fullmatch(r'\d{1,2}', value):
            pattern = r'\d{1,2}'
        elif field == 'date' and re.fullmatch(r'\d{8}', value):
            pattern = r'\d{8}'
        else:
            return None  # Other metadata layouts require model/user repair.
        slots.append((*matched.span(field), pattern))
    # The original regex guards the filename domain and retains date/hour
    # captures. Adding an owner must not make a Sequence/Alarm filename match
    # this kind merely because its spelling resembles a module filename.
    chunks, last = ['(?='+matched.re.pattern+')^'], 0
    for start, end, pattern in sorted(slots):
        if start < last:
            return None
        chunks.extend((re.escape(name[last:start]), pattern))
        last = end
    return ''.join(chunks)+re.escape(name[last:])+'$'


def complete_file_ownership(settings, sample, context):
    """Return saved regex repairs only if all selected files remain consistent."""
    evidence = file_owner_evidence(sample, context)
    problems = file_owner_problems(settings, evidence)
    patterns, repairs = list(settings.file_patterns), []
    for source, fact in evidence.items():
        if fact['status'] != 'verified' or source not in problems:
            continue
        name = PurePosixPath(source).name
        candidate = _capture_pattern(name, fact, _match(patterns, name))
        if candidate is None or candidate in patterns:
            continue
        matched_files = []
        for other, observation in evidence.items():
            filename = PurePosixPath(other).name
            changed = re.match(candidate, filename)
            if changed is None:
                continue
            old = _match(patterns, filename)
            if (observation['status'] != 'verified'
                    or changed.groupdict().get('submodule') != observation['owner']
                    or old is None
                    or {k:v for k,v in changed.groupdict().items() if k != 'submodule' and v is not None}
                       != {k:v for k,v in old.groupdict().items() if k != 'submodule' and v is not None}):
                break
            matched_files.append(other)
        else:
            if source not in matched_files:
                continue
            patterns.insert(0, candidate)
            repairs.append(dict(repair_kind='file_submodule_capture', pattern=candidate,
                source_files=matched_files, evidence=[evidence[f] for f in matched_files]))
    return settings.model_copy(update={'file_patterns':patterns}), repairs
