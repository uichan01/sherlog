"""Validation feedback for generated profiles. Never used as a new parsing engine.

Uses DATA's parser and row/template checks; must be called in a bounded worker.
No reference profile, scenario names or expected sensor values are supplied.
"""
from collections import Counter, defaultdict
from pathlib import PurePosixPath
import re

from parsing.engine import match_file, parse_sample_lines
from parsing.models import PROCESS_EVENTS
from parsing.validator import _judge, _parts, _summarize


def check_sample(sample, profile, protected=None):
    kind = profile.log_types[0]
    protected = protected or {}
    rows = {(row.source_file, row.line_no): row for row in sample.block + sample.lines}
    by_file = defaultdict(list)
    for (source, number), row in sorted(rows.items()):
        by_file[source].append((number, row.text))
    rules = [(rule, re.compile(rule.regex), _parts(rule.template)) for rule in kind.rules]
    checks, events, file_problems, results = {}, {}, {}, []
    for source, numbered in by_file.items():
        name = PurePosixPath(source).name
        file_problems[source] = [] if match_file(kind, name) is not None else ['file_pattern_mismatch']
        parsed = parse_sample_lines(numbered, source_file=source, log_profile=kind, profile_version=profile.version_id)
        timing = {rule.id: [0.0, 0.0] for rule in kind.rules}
        judged = [_judge(event, rules, timing, None) for event in parsed]
        results.append((source, (judged, timing), None))
        for event, line in zip(parsed, judged):
            key = f'{source}:{event.line_no}'
            events[key] = event
            checks[key] = line
    report = _summarize(kind, results)
    rule_problems = {r.rule_id: ['broad_slot'] for r in report.rules if 'broad_slot' in r.review}
    issues, examples, facts, counts = [], [], {}, Counter()
    observed_rules = set()
    for key, event in events.items():
        line = checks[key]
        raw = rows[(event.source_file, event.line_no)].text
        problems = list(line.problems) + file_problems[event.source_file] + rule_problems.get(line.rule_id, [])
        if not line.rule_id and not problems:
            problems.append('no_rule_matched')
        if event.event_type in PROCESS_EVENTS and not any(
                re.match(pattern, PurePosixPath(event.source_file).name) for pattern in kind.process_file_patterns):
            problems.append('missing_process_file_pattern')
        # Identifier fields denote the complete identifier, not a numeric suffix.
        # Do not infer a "correct" identifier from a specific device naming scheme.
        if line.rule_id:
            rule = next(r for r in kind.rules if r.id == line.rule_id)
            matches = [re.match(kind.header.regex, raw), re.match(rule.regex, event.message)]
            for found in matches:
                if found is None:
                    continue
                for field in ('submodule', 'function'):
                    if field not in found.re.groupindex or found.start(field) < 0:
                        continue
                    start, end = found.span(field)
                    text = found.string
                    if ((start and (text[start - 1].isalnum() or text[start - 1] == '_')) or
                            (end < len(text) and (text[end].isalnum() or text[end] == '_'))):
                        problems.append(f'identifier_fragment:{field}')
        captured = event.model_dump(mode='json', include={
            'ts', 'submodule', 'function', 'args', 'status', 'event_type', 'process_type', 'level', 'params', 'attrs', 'pm'})
        old = protected.get(key)
        if old:
            # Keep previously validated event roles and captured values. New attrs
            # are allowed; removing/changing old evidence is a reviewable regression.
            for field, value in old.items():
                if field == 'attrs':
                    if any(captured['attrs'].get(k) != v for k, v in value.items()):
                        problems.append('regression:attrs')
                elif field in ('event_type', 'level') and old.get('event_type') == 'info' and captured['event_type'] != 'info':
                    continue  # Refining information into an explicit boundary/parameter is allowed.
                elif value not in (None, [], {}) and captured[field] != value:
                    problems.append(f'regression:{field}')
        detail = dict(source_file=event.source_file, line_no=event.line_no, raw=raw, message=event.message,
                      rule_id=line.rule_id, problems=sorted(set(problems)), captured=captured)
        if problems:
            rule = next((r for r in kind.rules if r.id == line.rule_id), None)
            detail['matched_rule'] = None if rule is None else dict(regex=rule.regex, template=rule.template,
                event_type=rule.event_type.value, named_groups=sorted(re.compile(rule.regex).groupindex))
            detail['header_named_groups'] = sorted(re.compile(kind.header.regex).groupindex)
            detail['required_fixes'] = []
            for problem in detail['problems']:
                if problem.startswith('missing:'):
                    field = problem.split(':', 1)[1]
                    groups = ['param_name', 'param_value'] if field == 'params' else ['module' if field == 'pm' else field]
                    detail['required_fixes'].append(dict(field=field, named_groups_needed=groups,
                        instruction='원문 값에 대응하는 이름 있는 그룹 (?P<필드명>...)으로 실제 추출해야 한다. 리터럴 매칭은 필드를 채우지 않는다.'))
            if old:
                detail['previous_validated_values'] = old
            issues.append(detail)
            counts.update(set(problems))
        else:
            facts[key] = captured
            if line.rule_id not in observed_rules:
                examples.append(detail)
                observed_rules.add(line.rule_id)
    # Previously validated events must not disappear into continuation. Truly
    # multiline samples remain reviewable; approval still needs the original file.
    continued = sum(e.message.count('\n') for e in events.values())
    for key, old in protected.items():
        if key not in events:
            source, number = key.rsplit(':', 1)
            issues.append(dict(source_file=source, line_no=int(number), raw=rows[(source, int(number))].text,
                               rule_id=None, problems=['regression:missing_event'], captured={},
                               previous_validated_values=old))
            counts['regression:missing_event'] += 1
    # Complete raw lines, including continuations, must be accounted for.
    complete = bool(events) and not issues and len(events) + continued == len(rows)
    return dict(complete=complete, total=len(rows), events=len(events), passed=len(facts), continued=continued,
                problem_counts=dict(counts), issues=issues, examples=examples, protected=facts,
                event_counts=report.event_counts,
                limitation='Field completeness and parser consistency do not prove semantic correctness.')
