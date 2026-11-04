"""Source-backed checks for profile proposals, executed only in the regex worker.

Known PMs come from settings. Bracket layout checks apply only when a registered
PM is followed directly by another identifier tag. No device/sensor names or
normal values are embedded here. Other layouts are not assigned guessed roles.
"""
import re
from pathlib import PurePosixPath

from parsing.engine import parse_sample_lines
from parsing.models import PROCESS_EVENTS
from parsing.validator import _judge

TAG = re.compile(r'\[(?P<value>[^\]\r\n]+)\]')
IDENTIFIER = re.compile(r'[A-Za-z_][\w.:-]*')
NUMBER = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?')
UNIT = re.compile(r'^\s*(?:\[(?P<bracket>[A-Za-z%°µμΩ][\w%°µμΩ/*^+-]{0,23})\]|(?P<plain>[A-Za-z%°µμΩ][\w%°µμΩ/*^+-]{0,23}))')
BOUNDARY = re.compile(r'\b(?P<verb>Run|End)\s+(?P<name>[A-Za-z_][\w.:-]*)')
SCALAR = re.compile(r'(?P<name>[\wµμΩ][\w ./-]*?)\s*[:=]\s*(?P<value>'+NUMBER.pattern+r')'
    r'\s*(?:\[(?P<bracket_unit>[A-Za-z%°µμΩ][\w%°µμΩ/*^+-]{0,23})\]|(?P<unit>[A-Za-z%°µμΩ][\w%°µμΩ/*^+-]{0,23}))?\s*[.;]?')
SOURCE_LOCATION=re.compile(r'^\s*\(\s*\d+\s*-\s*[A-Za-z]\s*-[^()\r\n]+\)\s*')


def without_source_location(prefix):
    """Only the structured (line-level-file) prefix, never arbitrary prose."""
    return SOURCE_LOCATION.sub('',prefix,count=1)


def function_boundary(raw):
    boundary = BOUNDARY.search(raw)
    if (boundary and boundary['name'] != 'PROCESS'
            and re.fullmatch(r'[\s=>:\-]*', without_source_location(TAG.sub('', raw[:boundary.start()])))
            and re.search(r'\s+mode(?:\.|\s*\[)', raw[boundary.end():])):
        return boundary
    return None


def source_observations(raw, context):
    """Static source evidence for the initial prompt; no generated regex runs here.

    Identifies only the registered-PM bracket layout and explicit mode boundaries.
    It supplies observed spans, never a completed profile or inferred HW meaning.
    """
    known = {context.get('selected_pm')} | {key for key,value in context.get('pm_aliases', {}).items()
                                           if value == context.get('selected_pm')}
    known.discard(None)
    tags = list(TAG.finditer(raw))
    fields, body_start = {}, None
    for index, tag in enumerate(tags):
        if tag['value'] not in known:
            continue
        fields['module'] = dict(value=tag['value'], span=list(tag.span('value')))
        body_start = tag.end()
        if context.get('log_type')!='alarm' and index+1 < len(tags):
            following = tags[index+1]
            if (not re.search(r'[\w\[\]]',without_source_location(raw[tag.end():following.start()]))
                    and IDENTIFIER.fullmatch(following['value'])):
                fields['submodule'] = dict(value=following['value'], span=list(following.span('value')))
                body_start = following.end()
        break
    boundary = function_boundary(raw)
    if boundary:
        fields['function'] = dict(value=boundary['name'], span=list(boundary.span('name')))
        status = re.search(r'\[(?P<value>[A-Za-z_][\w.-]*)\]\s*$',raw)
        if boundary['verb']=='End' and status:
            fields['status'] = dict(value=status['value'],span=list(status.span('value')))
    if body_start is not None:
        body = raw[body_start:]
        location=SOURCE_LOCATION.match(body)
        if location:
            body_start+=location.end()
            body=raw[body_start:]
        stripped = len(body)-len(body.lstrip())
        scalar = SCALAR.fullmatch(body.strip())
        if scalar:
            for target, group in (('param_name','name'),('param_value','value'),
                                  ('param_unit','bracket_unit' if scalar['bracket_unit'] else 'unit')):
                if scalar[group] is not None:
                    start,end = scalar.span(group)
                    fields[target] = dict(value=scalar[group].strip(),span=[body_start+stripped+start,body_start+stripped+end])
    return fields


def provenance(raw, event, kind):
    """Return actual named capture spans; file groups are defaults, rules override."""
    groups = {}
    for pattern in kind.file_patterns:
        found = re.match(pattern, PurePosixPath(event.source_file).name)
        if found:
            groups.update({k: dict(value=v, source='file', span=None) for k,v in found.groupdict().items() if v is not None})
            break
    header = re.match(kind.header.regex, raw)
    if header:
        _captures(groups, header, 0, 'header')
        message = raw[header.end():]
        for rule in kind.rules:
            found = re.match(rule.regex, message)
            if found:
                _captures(groups, found, header.end(), 'message')
                break
    return groups, header


def _captures(groups, found, offset, source):
    for name, value in found.groupdict().items():
        if value is not None:
            start, end = found.span(name)
            groups[name] = dict(value=value, source=source, span=[start+offset, end+offset])


def inspect_fields(raw, event, kind, context):
    groups, header = provenance(raw, event, kind)
    problems, anchors, expected, probes = [], {}, {}, []
    selected_pm = context.get('selected_pm')
    aliases = context.get('pm_aliases') or {}
    known = {selected_pm} | {key for key,value in aliases.items() if value == selected_pm}
    known.discard(None)
    if kind.log_type != 'alarm' and selected_pm and event.pm == selected_pm:
        anchors['pm'] = selected_pm  # Root ownership is known even if the row omits PM.
    tags = list(TAG.finditer(raw))
    module_tag = next((tag for tag in tags if tag['value'] in known), None)
    if module_tag:
        span = list(module_tag.span('value'))
        expected['module'] = dict(value=module_tag['value'], span=span, source='registered_pm')
        if groups.get('module', {}).get('span') != span:
            problems.append('missing_capture:module')
        if groups.get('submodule', {}).get('span') == span:
            problems.append('role_conflict:submodule_is_pm')
        if event.pm == selected_pm:
            anchors['pm'] = selected_pm
        # Only recognize the concrete [known PM] [identifier] layout. Words
        # between tags mean this isn't an immediate structural relationship.
        index = tags.index(module_tag)
        if kind.log_type!='alarm' and index+1 < len(tags):
            tag = tags[index+1]
            between = raw[module_tag.end():tag.start()]
            if not re.search(r'[\w\[\]]', without_source_location(between)) and IDENTIFIER.fullmatch(tag['value']):
                expected['submodule'] = dict(value=tag['value'], span=list(tag.span('value')),
                                             source='tag_after_registered_pm')
                if (event.submodule != tag['value'] or groups.get('submodule', {}).get('span') != list(tag.span('value'))):
                    problems.append('missing_or_wrong_capture:submodule')
                else:
                    anchors['submodule'] = tag['value']
    boundary = function_boundary(raw)
    if boundary:
        role = 'function_run' if boundary['verb']=='Run' else 'function_end'
        if event.event_type is None or event.event_type.value != role:
            problems.append('wrong_role:function_boundary')
        expected['function'] = dict(value=boundary['name'], span=list(boundary.span('name')), source='execution_verb')
        if event.function != boundary['name'] or groups.get('function', {}).get('span') != list(boundary.span('name')):
            problems.append('wrong_capture:function')
        else:
            anchors.update(function=boundary['name'], event_type=role)
        status = re.search(r'\[(?P<value>[A-Za-z_][\w.-]*)\]\s*$', raw)
        if boundary['verb']=='End' and status:
            if event.status != status['value']:
                problems.append('wrong_capture:status')
            else:
                anchors['status'] = status['value']
    # Explicit ERROR marker corroborates the event role, unlike a former model
    # prediction alone. Unknown free-text statements do not acquire a role here.
    if re.search(r'(?:^|\]\s*)ERROR\s*:', raw) or re.match(r'ERROR\s*:',without_source_location(event.message)):
        anchors['event_type'] = 'error'
        if event.event_type is None or event.event_type.value != 'error':
            problems.append('wrong_role:explicit_error')
    # A standalone key=numeric-value record is observable independently of the
    # proposed event type, so relabelling it INFO cannot hide lost measurements.
    body_start = expected.get('submodule', {}).get('span', [0, -1])[1]+1 if 'submodule' in expected else (header.end() if header else 0)
    body = without_source_location(raw[body_start:]).strip()
    scalar = SCALAR.fullmatch(body)
    if scalar:
        unit_value = scalar['bracket_unit'] or scalar['unit']
        expected['scalar'] = dict(name=scalar['name'].strip(), value=float(scalar['value']), unit=unit_value,
                                  source='standalone_numeric_assignment')
        actual = None if not event.params else event.params[0]
        if actual is None:
            problems.append('missing_capture:param_value')
        else:
            if actual.name != expected['scalar']['name']: problems.append('wrong_capture:param_name')
            if actual.value != expected['scalar']['value']: problems.append('wrong_capture:param_value')
            if actual.unit != unit_value: problems.append('missing_or_wrong_capture:param_unit')
    value_group = groups.get('param_value', {})
    if event.params and value_group.get('span'):
        start, end = value_group['span']
        number = NUMBER.match(raw, start)
        numeric_complete = number is not None and number.end() == end
        if number is not None and number.end() > end:
            problems.append('numeric_truncated')
        unit = UNIT.match(raw[end:]) if numeric_complete else None
        if unit:
            name = 'bracket' if unit['bracket'] is not None else 'plain'
            expected_unit = unit[name]
            after = raw[end+unit.end():].lstrip()
            if after.startswith(('=', ':')):
                unit = None  # Next key/value field, not a unit token.
            else:
                expected['param_unit'] = dict(value=expected_unit, span=[end+unit.start(name),end+unit.end(name)],
                                               source='token_adjacent_to_numeric_value')
                if event.params[0].unit != expected_unit or groups.get('param_unit', {}).get('span') != expected['param_unit']['span']:
                    problems.append('missing_or_wrong_capture:param_unit')
        label = re.search(r'(?P<name>[\wµμΩ][\w ./-]*?)\s*[:=]\s*$', raw[:start])
        if label and event.params[0].name != label['name'].strip():
            problems.append('wrong_capture:param_name')
            expected['param_name'] = dict(value=label['name'].strip(), source='label_before_assignment')
        if numeric_complete and (label or scalar) and not any(p.startswith(('missing_or_wrong_capture:param_unit','wrong_capture:param_name','wrong_capture:param_value','numeric_truncated')) for p in problems):
            anchors['params'] = [p.model_dump(mode='json') for p in event.params]
            if scalar and event.event_type.value in ('param','runtime'):
                anchors['event_type'] = event.event_type.value
    # Check changed identifiers at actual source locations. Process submodule
    # names intentionally key PROC/POST maps and aren't renamed blindly.
    for field in ('module','submodule','function'):
        item = expected.get(field) or groups.get(field)
        if (not item or not item.get('span') or not IDENTIFIER.fullmatch(item['value'])
                or field=='submodule' and event.event_type in PROCESS_EVENTS):
            continue
        if field in expected and groups.get(field, {}).get('span') != item['span']:
            continue
        probes.append(dict(field=field, **item))
    return dict(problems=problems, anchors=anchors, expected=expected, provenance=groups, probes=probes)


def _renamed(value):
    """Deterministic same-width/case identifier variation, not a device name."""
    def shift(char):
        if '0' <= char <= '9': return str((int(char)+1)%10)
        if 'a' <= char <= 'z': return chr((ord(char)-97+1)%26+97)
        if 'A' <= char <= 'Z': return chr((ord(char)-65+1)%26+65)
        return char
    return ''.join(shift(char) for char in value)


def run_probe(raw, event, kind, version, item, rules, context):
    field, start, end = item['field'], *item['span']
    replacement = _renamed(item['value'])
    changed = raw[:start]+replacement+raw[end:]
    pm = None if kind.log_type=='alarm' else context.get('selected_pm')
    if field=='module' and pm is not None:
        pm = replacement
    parsed = parse_sample_lines([(event.line_no, changed)], source_file=event.source_file,
        log_profile=kind, profile_version=version, pm=pm, pm_aliases=context.get('pm_aliases'))
    actual, problems = None, ['no_event']
    if parsed:
        result = parsed[0]
        timing = {rule.id:[0.0,0.0] for rule in kind.rules}
        checked = _judge(result, rules, timing, context.get('target_date'))
        problems = list(checked.problems)
        if not checked.rule_id:
            problems.append('no_rule_matched')
        actual = result.pm if field=='module' else getattr(result, field)
        if actual != replacement:
            problems.append('identifier_not_preserved')
        if result.event_type != event.event_type:
            problems.append('event_role_changed')
    return dict(kind='identifier_probe', field=field, synthetic=True, modified_raw=changed,
                expected_value=replacement, actual_value=actual, problems=sorted(set(problems)))
