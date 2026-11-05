"""Validation feedback for generated profiles. Never used as a new parsing engine.

Uses DATA's parser and row/template checks; must be called in a bounded worker.
No reference profile, scenario names or expected sensor values are supplied.
"""
from collections import Counter, defaultdict
from pathlib import PurePosixPath
import re

from parsing.engine import match_file, parse_sample_lines
from parsing.models import PROCESS_EVENTS
from parsing.error_signals import error_signal
from parsing.proposal_fields import inspect_fields, run_probe, assignment_capture_mismatches, NUMBER
from parsing.validator import _judge, _parts, _summarize
from parsing.proposal_file_ownership import file_owner_evidence, file_owner_problems


def check_sample(sample, profile, protected=None, *, context=None):
    kind = profile.log_types[0]
    protected = protected or {}
    context = context or {}
    ownership = file_owner_evidence(sample, context)
    owner_problems = file_owner_problems(kind, ownership)
    rows = {(row.source_file, row.line_no): row for row in sample.block + sample.lines}
    by_file = defaultdict(list)
    for (source, number), row in sorted(rows.items()):
        by_file[source].append((number, row.text))
    rules = [(rule, re.compile(rule.regex), _parts(rule.template)) for rule in kind.rules]
    checks, events, file_problems, results = {}, {}, {}, []
    for source, numbered in by_file.items():
        name = PurePosixPath(source).name
        file_problems[source] = ([] if match_file(kind, name) is not None else ['file_pattern_mismatch']) + owner_problems.get(source, [])
        parsed = parse_sample_lines(numbered, source_file=source, log_profile=kind, profile_version=profile.version_id,
            pm=None if kind.log_type=='alarm' else context.get('selected_pm'), pm_aliases=context.get('pm_aliases'))
        timing = {rule.id: [0.0, 0.0] for rule in kind.rules}
        judged = [_judge(event, rules, timing, context.get('target_date')) for event in parsed]
        results.append((source, (judged, timing), None))
        for event, line in zip(parsed, judged):
            key = f'{source}:{event.line_no}'
            events[key] = event
            checks[key] = line
    report = _summarize(kind, results)
    rule_problems = {r.rule_id: ['broad_slot'] for r in report.rules if 'broad_slot' in r.review}
    issues, examples, facts, counts, review = [], [], {}, Counter(), Counter()
    observed_rules = set()
    probed, probe_total, probe_passed = set(), 0, 0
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
        if error_signal(event.message, event_type=event.event_type, attrs=event.attrs):
            review['error_marker_outside_error_rule'] += 1
        if event.attrs.get('code_level') and not kind.level_group:
            review['unmapped_source_level'] += 1
        fields = inspect_fields(raw, event, kind, context)
        owner = ownership.get(event.source_file, {})
        if owner.get('status') == 'verified':
            # Check the runtime DATA value too: a message/header capture could
            # accidentally overwrite the verified default from the filename.
            if event.submodule != owner['owner']:
                problems.append('wrong_file_owner:submodule')
            elif fields['provenance'].get('submodule', {}).get('source') == 'file':
                fields['anchors']['submodule'] = event.submodule
                fields['expected']['submodule'] = dict(value=event.submodule,source='verified_filename')
        problems.extend(fields['problems'])
        for field in ('submodule','function'):
            if captured[field] and field not in fields['anchors']:
                review['unverified_'+field+'_role'] += 1
        if event.params and 'params' not in fields['anchors']:
            review['unverified_parameter_binding'] += 1
        if event.attrs.get('recipe'):
            review['unverified_recipe_semantics'] += 1
        if len(re.findall(r'(?<![\w])\w+[ \t]*[:=][ \t]*'+NUMBER.pattern+r'(?![\w.])',event.message))>1:
            review['multiple_numeric_assignments'] += 1
        old = protected.get(key)
        if old:
            # Only source-backed anchors are protected. Arbitrary old model attrs
            # and field values must never become truth just by passing a schema.
            for field, value in old.items():
                if field not in ('pm','submodule','function','event_type','status','params'):
                    continue
                if field in fields['anchors'] and fields['anchors'][field] == captured[field]:
                    continue  # Current raw evidence may legitimately correct a former value.
                if value not in (None, [], {}) and captured[field] != value:
                    problems.append(f'regression:{field}')
        probe_results = []
        if not problems:
            for item in fields['probes']:
                signature = (line.rule_id, item['field'])
                if signature in probed or probe_total >= 24:
                    continue
                probed.add(signature)
                probe_total += 1
                result = run_probe(raw, event, kind, profile.version_id, item, rules, context)
                probe_results.append(result)
                if result['problems']:
                    problems.append('identifier_probe:'+item['field'])
                else:
                    probe_passed += 1
        detail = dict(source_file=event.source_file, line_no=event.line_no, raw=raw, message=event.message,
                      rule_id=line.rule_id, problems=sorted(set(problems)), captured=captured,
                      verified_anchors=fields['anchors'], source_fields=fields['expected'],
                      capture_provenance=fields['provenance'], identifier_probes=probe_results)
        if problems:
            if not line.rule_id:
                detail['capture_value_mismatches']=assignment_capture_mismatches(raw,kind.rules)
            rule = next((r for r in kind.rules if r.id == line.rule_id), None)
            detail['matched_rule'] = None if rule is None else dict(regex=rule.regex, template=rule.template,
                event_type=rule.event_type.value, named_groups=sorted(re.compile(rule.regex).groupindex))
            detail['header_named_groups'] = sorted(re.compile(kind.header.regex).groupindex)
            detail['required_fixes'] = []
            for problem in detail['problems']:
                if problem.startswith(('missing:', 'missing_capture:', 'missing_or_wrong_capture:', 'wrong_capture:')):
                    field = problem.split(':', 1)[1]
                    groups = ['param_name', 'param_value'] if field == 'params' else ['module' if field == 'pm' else field]
                    detail['required_fixes'].append(dict(field=field, named_groups_needed=groups,
                        instruction='원문 값에 대응하는 이름 있는 그룹 (?P<필드명>...)으로 실제 추출해야 한다. 리터럴 매칭은 필드를 채우지 않는다.'))
            if old:
                detail['previous_verified_anchors'] = old
            issues.append(detail)
            counts.update(set(problems))
        else:
            facts[key] = fields['anchors']
            if line.rule_id not in observed_rules:
                examples.append(detail)
                observed_rules.add(line.rule_id)
    # Previously validated events must not disappear into continuation. Truly
    # multiline samples remain reviewable; approval still needs the original file.
    continued = sum(e.message.count('\n') for e in events.values())
    for key, old in protected.items():
        if old and key not in events:
            source, number = key.rsplit(':', 1)
            issues.append(dict(source_file=source, line_no=int(number), raw=rows[(source, int(number))].text,
                               rule_id=None, problems=['regression:missing_event'], captured={},
                               previous_verified_anchors=old))
            counts['regression:missing_event'] += 1
    # Complete raw lines, including continuations, must be accounted for.
    complete = bool(events) and not issues and len(events) + continued == len(rows)
    review['file_ownership_review'] = sum(v['status']=='verified' for v in ownership.values())
    if not review['file_ownership_review']:
        del review['file_ownership_review']
    return dict(complete=complete, total=len(rows), events=len(events), passed=len(facts), continued=continued,
                problem_counts=dict(counts), issues=issues, examples=examples, protected=facts,
                probe_total=probe_total, probe_passed=probe_passed,
                review_required=dict(review),
                event_counts=report.event_counts,
                limitation='Field completeness and parser consistency do not prove semantic correctness.')
