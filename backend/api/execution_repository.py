"""Bounded joins of stored evidence; never parse files or perform BE 2 pairing."""
import json
import re
import sys

from analysis.ordering import elapsed_us
from api.errors import ApiError, budget_details
from api.execution_models import Execution
from storage.errors import StorageError

MAX_EVIDENCE = 10000
MAX_DEPTH = 128
PROCESS_KEY_PREFIX = re.compile(r'^(?P<key>(?:(?P<lot>[^/\\\s]+)_)?(?P<pj>PJ\d+)@(?P<at>\d{12}(?:\d{2})?))[/\\]')


def budget_exceeded():
    # ~40 callers share this; the ones inside `except StorageError` translate DB_QUERY_TIMEOUT,
    # the rest hit a row/size cap. Read the cause here instead of threading it through every caller.
    handling = sys.exc_info()[1]
    if isinstance(handling, StorageError) and handling.code == 'DB_QUERY_TIMEOUT':
        raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '결과 조회가 제한 시간 안에 끝나지 않았습니다.',
                       details=budget_details('query_timeout'), retryable=True)
    raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '조회할 결과가 한도보다 많습니다.',
                   details=budget_details('size_limit'), retryable=True)


def invalid_evidence():
    raise ApiError(500, 'EXECUTION_METADATA_INVALID', '저장된 실행 근거의 연결을 확인하세요.')


def array(values):
    return json.dumps(list(values), ensure_ascii=True)


def metadata_event_refs(metrics):
    """Read hierarchy._metadata output and older flat stored references.

    The recorded status is diagnostic only. Attribute values and conflicts are
    still recomputed below from the referenced original events.
    """
    refs = metrics.get('metadata_refs', [])
    if isinstance(refs, dict):
        flattened = []
        for value in refs.values():
            if (not isinstance(value, dict) or value.get('status') not in ('missing', 'confirmed', 'conflict')
                    or not isinstance(value.get('event_ids'), list)):
                invalid_evidence()
            flattened.extend(value['event_ids'])
        refs = flattened
    if not isinstance(refs, list) or any(not isinstance(value, str) or not value for value in refs):
        invalid_evidence()
    return set(refs)


def boundary_event_ref(metrics):
    # hierarchy emits boundary_event_id; older API fixtures used the longer key.
    current, legacy = metrics.get('boundary_event_id'), metrics.get('boundary_end_event_id')
    if current is not None and legacy is not None and current != legacy:
        invalid_evidence()
    value = current if current is not None else legacy
    if value is not None and (not isinstance(value, str) or not value):
        invalid_evidence()
    return value


def ancestors(unit, job_id, ids):
    ids = set(ids)
    if not ids:
        return {}
    if len(ids) > MAX_EVIDENCE:
        budget_exceeded()
    rows = unit.fetchall('''WITH RECURSIVE lineage AS (
        SELECT x.*, x.execution_id AS requested, 0 AS depth FROM execution x
        WHERE job_id=? AND execution_id IN (SELECT value FROM json_each(?))
        UNION ALL
        SELECT p.*, c.requested, c.depth+1 FROM execution p JOIN lineage c
        ON p.job_id=c.job_id AND p.execution_id=c.parent_execution_id WHERE c.depth < ?)
        SELECT * FROM lineage ORDER BY depth LIMIT ?''', (job_id, array(ids), MAX_DEPTH, MAX_EVIDENCE * 2 + 1))
    if len(rows) > MAX_EVIDENCE * 2:
        budget_exceeded()
    result = {}
    for row in rows:
        chain = result.setdefault(row['requested'], [])
        if any(parent['execution_id'] == row['execution_id'] for parent in chain):
            invalid_evidence()
        chain.append(row)
    for key, chain in result.items():
        if chain[-1]['parent_execution_id'] is not None:
            if chain[-1]['depth'] == MAX_DEPTH:
                budget_exceeded()
            invalid_evidence()
    return result


def nearest_process(chain):
    return next((row for row in chain if row['execution_type'] == 'process'), None)


class ExecutionResolver:
    """Hydrate one bounded page in bulk, including nearest process metadata."""
    def __init__(self, unit, job_id, rows):
        self.unit, self.job_id = unit, job_id
        self.chains = ancestors(unit, job_id, [row['execution_id'] for row in rows])
        self.processes = {}
        for chain in self.chains.values():
            process = nearest_process(chain)
            if process:
                self.processes[process['execution_id']] = process
        self.metrics = {row['execution_id']: json.loads(row['metrics_json']) for row in rows}
        process_metrics = {key: json.loads(row['metrics_json']) for key, row in self.processes.items()}
        self.refs = {}
        event_ids = set()
        for chain in self.chains.values():
            for row in chain:
                event_ids.update(value for value in (row['start_event_id'], row['end_event_id']) if value)
        for key, metrics in process_metrics.items():
            refs = metadata_event_refs(metrics)
            self.refs[key] = refs
            event_ids.update(refs)
        for metrics in self.metrics.values():
            boundary = boundary_event_ref(metrics)
            if boundary is not None:
                if not isinstance(boundary, str):
                    invalid_evidence()
                event_ids.add(boundary)
        if len(event_ids) > MAX_EVIDENCE:
            budget_exceeded()
        self.events = {row['event_id']: row for row in unit.fetchall(
            '''SELECT event_id,execution_id,ts,function,status,process_type,attrs_json
               FROM parsed_event WHERE job_id=? AND event_id IN (SELECT value FROM json_each(?))''',
            (job_id, array(event_ids)))}
        if set(self.events) != event_ids:
            invalid_evidence()
        # Use the existing (job, execution, ts) index; no per-execution queries.
        direct = unit.fetchall('''SELECT event_id,execution_id,ts,function,status,process_type,attrs_json
            FROM parsed_event WHERE job_id=? AND execution_id IN (SELECT value FROM json_each(?))
            AND (json_extract(attrs_json,'$.recipe') IS NOT NULL OR json_extract(attrs_json,'$.lot') IS NOT NULL
                 OR json_extract(attrs_json,'$.wafer') IS NOT NULL OR json_extract(attrs_json,'$.slot') IS NOT NULL)
            LIMIT ?''', (job_id, array(self.processes), MAX_EVIDENCE + 1))
        if len(direct) > MAX_EVIDENCE:
            budget_exceeded()
        self.direct = {key: {} for key in self.processes}
        for row in direct:
            self.direct[row['execution_id']][row['event_id']] = row
        foreign_owners = {self.events[ref]['execution_id'] for refs in self.refs.values() for ref in refs
                          if self.events[ref]['execution_id'] is not None}
        owners = ancestors(unit, job_id, foreign_owners)
        for key, process in self.processes.items():
            for ref in self.refs[key]:
                owner = self.events[ref]['execution_id']
                nearest = nearest_process(owners.get(owner, [])) if owner else None
                if owner is not None and (nearest is None or nearest['execution_id'] != key):
                    invalid_evidence()
            for ref in [process['start_event_id'], process['end_event_id'], *self.refs[key]]:
                if ref:
                    self.direct[key][ref] = self.events[ref]
        self.attributes = {key: self._attributes(values.values()) for key, values in self.direct.items()}

    @staticmethod
    def _attributes(events):
        values = {key: {} for key in ('recipe', 'lot', 'wafer', 'slot', 'process_key')}
        for event in events:
            attrs = json.loads(event['attrs_json'])
            pj, at, lot = attrs.get('pj'), attrs.get('job_time'), attrs.get('lot')
            if pj and at:  # -318: the Run PROCESS token [LOT_]PJ@time names one process
                if not all(isinstance(v, str) for v in (pj, at, lot or '')):
                    invalid_evidence()
                attrs['process_key'] = f'{lot}_{pj}@{at}' if lot else f'{pj}@{at}'
            elif isinstance(attrs.get('recipe_reference_prefix'), str):
                # AI profiles may preserve the complete recipe path prefix without
                # separately naming its PJ/time captures. Reuse only the exact
                # process token already present in that parsed attribute.
                match = PROCESS_KEY_PREFIX.match(attrs['recipe_reference_prefix'])
                if match and all(not attrs.get(name) or attrs[name] == value for name, value in
                                 (('lot', match.group('lot')), ('pj', match.group('pj')),
                                  ('job_time', match.group('at')))):
                    attrs['process_key'] = match.group('key')
            for key, mapping in values.items():
                value = attrs.get(key)
                if value is None or value == '':
                    continue
                if not isinstance(value, str):
                    invalid_evidence()
                mapping.setdefault(value, set()).add(event['event_id'])
        return {key: {'state': 'missing' if not mapping else 'confirmed' if len(mapping) == 1 else 'conflict',
                      'value': next(iter(mapping)) if len(mapping) == 1 else None,
                      'candidates': [{'value': value, 'event_ids': sorted(refs)} for value, refs in sorted(mapping.items())]}
                for key, mapping in values.items()}

    def restore(self, row):
        chain = self.chains.get(row['execution_id'])
        if not chain:
            invalid_evidence()
        start = self.events.get(row['start_event_id'])
        end = self.events.get(row['end_event_id'])
        boundaries = [event for event in (start, end) if event]
        process = nearest_process(chain)
        process_boundaries = ([self.events.get(process['start_event_id']), self.events.get(process['end_event_id'])]
                              if process else boundaries)
        types = {event['process_type'] for event in process_boundaries if event and event['process_type']}
        process_type = next(iter(types)) if len(types) == 1 else None
        kind = row['execution_type']
        if kind == 'process':
            name = process_type
        else:
            key = {'step': 'step_name', 'subfunction': 'subfunction'}.get(kind)
            names = {json.loads(event['attrs_json']).get(key) if key else event['function'] for event in boundaries}
            names.discard(None); names.discard('')
            name = next(iter(names)) if len(names) == 1 else None
        method, reason, value = 'unavailable', row['pairing_status'], None
        if row['pairing_status'] == 'paired' and start and end:
            micros, reason = elapsed_us(start['ts'], end['ts'])
            if micros is not None:
                value, method = micros / 1000, 'run_end'
        elif row['pairing_status'] == 'boundary_only' and start and end is None:
            ref = boundary_event_ref(self.metrics[row['execution_id']])
            # A recovery boundary must be the actual end of an ancestor.
            if ref and any(parent['end_event_id'] == ref for parent in chain[1:]):
                micros, reason = elapsed_us(start['ts'], self.events[ref]['ts'])
                if micros is not None:
                    value, method, reason = micros / 1000, 'boundary_only', 'ancestor_end_boundary'
            else:
                reason = 'unverified_boundary'
        attrs = self.attributes[process['execution_id']] if process else self._attributes([])
        fields = {key: row[key] for key in (
            'job_id', 'execution_id', 'parent_execution_id', 'execution_type', 'ordinal', 'step_no',
            'wafer_run_id', 'start_event_id', 'end_event_id', 'pairing_status', 'baseline_id')}
        fields['wafer_run_id'] = process['wafer_run_id'] if process else None
        return Execution(**fields,
            name=name, process_type=process_type, start_ts=start['ts'] if start else None,
            end_ts=end['ts'] if end else None, end_status=end['status'] if end else None,
            attributes=attrs, duration={'value_ms': value, 'method': method, 'reason': reason},
            metrics=self.metrics[row['execution_id']])
