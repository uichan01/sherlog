"""Independent raw/statistic/number guards and an explicit semantic review gate."""
from decimal import Decimal, InvalidOperation
import re

from analysis.ordering import ts_micros
from api.evidence_packet import ref, verify_plan
from api.numeric_models import BaselineNumber, EventNumber, ExecutionNumber, IncidentNumber

NUMBER = re.compile(r'(?<![A-Za-z0-9_./])[-+]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?')
TIMESTAMP = re.compile(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?')


class EvidenceInvalid(ValueError):
    def __init__(self, stage):
        self.stage = stage
        super().__init__('Evidence validation failed: ' + stage)


def fail(stage):
    raise EvidenceInvalid(stage)


def targets(response):
    result = []
    for section in ('observed_facts', 'suspected_points', 'limitations', 'next_checks'):
        for index, item in enumerate(getattr(response, section)):
            result.append(dict(section=section, index=index, text=item.text if hasattr(item, 'text') else item))
    if response.selection_reason is not None:
        result.append(dict(section='selection_reason', index=0, text=response.selection_reason))
    return result


def verify_reviews(response, reviews):
    expected = {(v['section'], v['index']) for v in targets(response)}
    actual = {(v.section, v.index) for v in reviews}
    if (actual != expected or len(reviews) != len(expected)
            or any(v.verdict != 'supported' or v.physical_cause_assertion for v in reviews)):
        fail('claims')


def number(value):
    if type(value) not in (str, int, float, Decimal):
        fail('numbers')
    try:
        result = Decimal(str(value).replace(',', ''))
        if not result.is_finite():
            fail('numbers')
        return result
    except InvalidOperation:
        fail('numbers')


def at_path(value, path):
    parent = None
    try:
        for key in path:
            parent = value
            if isinstance(parent, list) and (type(key) is not int or key < 0):
                fail('numbers')
            if isinstance(parent, dict) and not isinstance(key, str):
                fail('numbers')
            value = parent[key]
        unit = parent.get('unit') if isinstance(parent, dict) else None
        if unit is not None and not isinstance(unit, str):
            fail('numbers')
        return value, unit
    except (KeyError, IndexError, TypeError):
        fail('numbers')


def statistic(context, reference):
    baseline = context.baseline
    if baseline is None or reference.baseline_id != baseline.baseline_id:
        fail('citations')
    item = next((v for v in baseline.items if (v.key, v.occurrence) == (reference.key, reference.occurrence)), None)
    if item is None:
        fail('citations')
    return item


def numeric_claim(context, claim, measurement, raw):
    if isinstance(measurement, EventNumber):
        key = measurement.job_id, measurement.event_id
        if key not in raw or key not in {(v.job_id, v.event_id) for v in claim.evidence_refs}:
            fail('numbers')
        try:
            param = raw[key].params[measurement.parameter_index]
        except IndexError:
            fail('numbers')
        expected, unit = param.value, param.unit
    elif isinstance(measurement, IncidentNumber):
        if not any(v.job_id == context.job_id and (v.job_id, v.event_id) in {ref(r) for r in context.evidence} for v in claim.evidence_refs):
            fail('numbers')
        expected, unit = at_path(context.metrics, measurement.path)
    elif isinstance(measurement, ExecutionNumber):
        execution = next((v for v in (context.execution, context.process) if v is not None and v.execution_id == measurement.execution_id), None)
        if execution is None or measurement.path[0] not in ('metrics', 'duration') or not claim.evidence_refs:
            fail('numbers')
        expected, unit = at_path(execution.model_dump(mode='json'), measurement.path)
        if measurement.path == ['duration', 'value_ms']:
            unit = 'ms'
    elif isinstance(measurement, BaselineNumber):
        if (measurement.baseline_id, measurement.key, measurement.occurrence) not in {
                (v.baseline_id, v.key, v.occurrence) for v in claim.statistic_refs}:
            fail('numbers')
        item = statistic(context, measurement)
        expected, unit = getattr(item, measurement.field), None if measurement.field == 'sample_count' else item.unit
    else:
        fail('numbers')
    if number(expected) != number(measurement.value) or unit != measurement.unit:
        fail('numbers')


def numeric_text(text, values, raw, refs):
    selected = [raw[(v.job_id, v.event_id)] for v in refs if (v.job_id, v.event_id) in raw]
    times = {ts_micros(v.ts) for v in selected if v.ts is not None}
    text = TIMESTAMP.sub(lambda m: '' if ts_micros(m.group().replace(' ', 'T')) in times else m.group(), text)
    for event in selected:
        for identifier in (event.event_id, event.source_file, event.source_root, event.submodule, event.function):
            if identifier and not identifier.isdecimal():
                text = re.sub(r'(?<!\w)' + re.escape(identifier) + r'(?!\w)', '', text)
        text = re.sub(r'\bline\s*#?\s*' + str(event.line_no) + r'\b', '', text, flags=re.IGNORECASE)
        text = re.sub(r'(?<!\d)' + str(event.line_no) + r'\s*행', '', text)
    if any(number(v.group()) not in values for v in NUMBER.finditer(text)):
        fail('numbers')


def verify_response(context, plan, response):
    verify_plan(context, plan, plan.output_tokens)
    raw = {ref(v): v.record.event for v in plan.packet.included_raw}
    incident = {ref(v) for v in context.evidence}
    cited = set()
    conflicts = []
    for citation in response.evidence:
        key = citation.job_id, citation.event_id
        if key not in raw or key in cited:
            fail('citations')
        event = raw[key]
        if ((citation.source_file, citation.line_no) != (event.source_file, event.line_no)
                or ((citation.ts is None) != (event.ts is None))
                or (citation.ts is not None and (ts_micros(citation.ts) is None or ts_micros(citation.ts) != ts_micros(event.ts)))):
            fail('citations')
        if citation.source_root != event.source_root:
            conflicts.append(dict(job_id=citation.job_id, event_id=citation.event_id, field='source_root',
                                  supplied=citation.source_root, actual=event.source_root))
            citation.source_root = event.source_root
        citation.ts = event.ts  # Preserve the authoritative original representation.
        cited.add(key)
    if not cited & incident:
        fail('citations')
    verified_values = set()
    for claim in response.observed_facts + response.suspected_points:
        if any((v.job_id, v.event_id) not in cited for v in claim.evidence_refs):
            fail('citations')
        for reference in claim.statistic_refs:
            statistic(context, reference)
        for state in claim.states:
            execution = next((v for v in (context.execution, context.process) if v is not None and v.execution_id == state.execution_id), None)
            if execution is None or not {(v.job_id, v.event_id) for v in claim.evidence_refs} & incident:
                fail('citations')
            actual = execution.duration.method if state.field == 'duration_method' else getattr(execution, state.field)
            if state.value != actual:
                fail('citations')
        values = set()
        for measurement in claim.measurements:
            numeric_claim(context, claim, measurement, raw)
            values.add(number(measurement.value))
        numeric_text(claim.text, values, raw, claim.evidence_refs)
        if {(v.job_id, v.event_id) for v in claim.evidence_refs} & {(v.job_id, v.event_id) for v in response.selection_evidence_refs}:
            verified_values.update(values)
    selection = {(v.job_id, v.event_id) for v in response.selection_evidence_refs}
    if not selection <= cited:
        fail('citations')
    if context.purpose != 'explanation':
        if response.classification is None or not (response.selection_reason or '').strip() or not selection & incident:
            fail('schema')
        numeric_text(response.selection_reason, verified_values, raw, response.selection_evidence_refs)
    elif response.classification is not None:
        fail('schema')
    # -607: the server counts input with its own tokenizer and accepted the request; only an output over
    # the reserved amount means the reply broke the budget.
    if response.usage.output_tokens is not None and response.usage.output_tokens > plan.output_tokens:
        fail('budget')
    return conflicts
