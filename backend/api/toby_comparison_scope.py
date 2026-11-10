"""Bounded comparison scope, independently verified against Toby in the worker.

This does not establish execution ownership or rebuild a corpus at admission.
"""
from analysis.ordering import ts_micros
from api.evidence_repository import execution_scope


def comparison_process(unit, job_id, incident_id):
    anchor = unit.fetchone('''SELECT e.ts,e.pm FROM incident_evidence v JOIN parsed_event e
        ON (e.job_id,e.event_id)=(v.job_id,v.event_id)
        WHERE v.job_id=? AND v.incident_id=? ORDER BY CASE v.role WHEN 'trigger' THEN 0
        WHEN 'boundary' THEN 1 ELSE 2 END,v.event_id LIMIT 1''', (job_id, incident_id))
    if not anchor or not anchor['pm'] or ts_micros(anchor['ts']) is None:
        return None
    rows = unit.fetchall('''SELECT x.execution_id,s.ts AS start_ts,t.ts AS end_ts,
        s.event_type AS start_kind,t.event_type AS end_kind,t.pm AS end_pm
        FROM execution x JOIN parsed_event s ON (s.job_id,s.event_id)=(x.job_id,x.start_event_id)
        LEFT JOIN parsed_event t ON (t.job_id,t.event_id)=(x.job_id,x.end_event_id)
        WHERE x.job_id=? AND x.execution_type='process' AND s.pm=? LIMIT 5001''', (job_id, anchor['pm']))
    if len(rows) > 5000:
        return None
    moment = ts_micros(anchor['ts'])
    matches = []
    for row in rows:
        start, end = ts_micros(row['start_ts']), ts_micros(row['end_ts'])
        if start is not None and start <= moment and (end is None or moment <= end):
            matches.append(row)
    if len(matches) != 1:
        return None  # Includes competing/open Process intervals.
    row = matches[0]
    if (row['start_kind'] != 'process_run' or row['end_kind'] != 'process_end'
            or row['end_pm'] != anchor['pm'] or ts_micros(row['end_ts']) is None):
        return None
    _, process = execution_scope(unit, job_id, row['execution_id'])
    return process
