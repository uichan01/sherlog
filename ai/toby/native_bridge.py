"""Rebuild Toby's native input from BE messages, independent of BE's tree.

No evaluation labels or selected-answer positions enter this module. Original
BE identities are retained only for selecting an incident and returning links.
"""
from datetime import datetime
from pathlib import Path
import json

from .backend_bridge import TobySnapshot, _rows, _single
from .log_pipeline import connect, insert_event, reconstruct
from .normal_baseline import from_databases, load
from .rule_detector import detect

VERSION = 'toby-native-input-v1'


def build_corpus(unit, job_id, *, max_events):
    rows = _rows(unit, """SELECT e.*,f.source_file,f.source_root FROM parsed_event e
        JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
        WHERE e.job_id=? LIMIT ?""", (job_id, max_events + 1))
    if len(rows) > max_events:
        raise ValueError('Toby native input event budget exceeded')
    # Native ingest traverses sorted Paths, then physical line order. IDs and
    # timestamp tie ordering must not depend on BE's SQL result order.
    rows.sort(key=lambda r: (Path(r['source_file']), int(r['event_id'].rsplit(':', 1)[1])))
    roots = {}
    db = connect(Path(':memory:'))
    event_ids, source_roots, reverse = {}, {}, {}
    try:
        for row in rows:
            path = str(Path(row['source_file']))
            prior = roots.setdefault(path, row['source_root'])
            if prior != row['source_root']:
                raise ValueError('Native source paths collide across backend roots')
            if row['ts'] is None or row['pm'] is None:
                raise ValueError('Native input requires lossless timestamp and original PM fields')
            stamp = datetime.fromisoformat(row['ts'])
            if stamp.microsecond % 1000:
                raise ValueError('Native Toby currently requires millisecond timestamps')
            eid = insert_event(db, ts=stamp.isoformat(timespec='milliseconds'), pm=row['pm'],
                               message=row['message'], source_file=path,
                               source_line=int(row['event_id'].rsplit(':', 1)[1]))
            if eid is None:
                raise ValueError('Duplicate native source identity')
            event_ids[eid], source_roots[eid] = row['event_id'], row['source_root']
            reverse[row['event_id']] = eid
        db.commit()
        reconstruct(db)
        db.execute('CREATE INDEX IF NOT EXISTS native_execution_start ON executions(kind,start_event_id)')
        # BE may contain many more execution rows than native Toby. Mapping
        # each boundary must not rescan every event in the day's corpus.
        # Message equality is still checked by equivalents; no identity or
        # causal relationship is inferred from sharing a timestamp.
        db.execute('CREATE INDEX IF NOT EXISTS native_event_identity ON events(ts,pm,module,kind)')
        return db, event_ids, source_roots, reverse
    except BaseException:
        db.close()
        raise


def equivalents(db, eid):
    """Same recorded event duplicated in Sequence and module files."""
    row = db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone()
    if row is None:
        return set()
    return {x[0] for x in db.execute("""SELECT id FROM events WHERE
        ts=? AND pm=? AND module=? AND message=? AND kind=?""",
        tuple(row[key] for key in ('ts', 'pm', 'module', 'message', 'kind')))}


def native_execution(db, backend, reverse):
    start = reverse.get(backend['start_event_id'])
    if start is None:
        raise ValueError('Backend execution start missing from native corpus')
    starts = equivalents(db, start)
    ids = [x[0] for x in db.execute('''SELECT id FROM executions WHERE kind=?
        AND start_event_id IN (SELECT value FROM json_each(?))''',
        (backend['execution_type'], json.dumps(sorted(starts))))]
    if len(ids) != 1:
        raise ValueError('Backend execution does not map uniquely to native Toby input')
    return ids[0]


def build_snapshot(unit, job_id, incident_id, *, max_events):
    backend = _single(unit, 'SELECT * FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
    if backend is None:
        raise ValueError('Unknown backend incident')
    evidence = _rows(unit, """SELECT event_id,role FROM incident_evidence
        WHERE job_id=? AND incident_id=? ORDER BY CASE role WHEN 'trigger' THEN 0
        WHEN 'boundary' THEN 1 ELSE 2 END,event_id""", (job_id, incident_id))
    if not evidence:
        raise ValueError('Backend incident requires original evidence')
    db, event_ids, roots, reverse = build_corpus(unit, job_id, max_events=max_events)
    try:
        anchor_ids = equivalents(db, reverse[evidence[0]['event_id']])
        candidates = [i for i in detect(db) if i['anchor_event_id'] in anchor_ids]
        backend_run = _single(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                              (job_id, backend['execution_id']))
        if backend_run is not None:
            try:
                run_id = native_execution(db, backend_run, reverse)
            except ValueError:
                run_id = None
            exact = [i for i in candidates if i['execution_id'] == run_id] if run_id is not None else []
            if exact:
                candidates = exact
        # Same event may satisfy both an explicit error and an ABORT rule;
        # prefer the execution rule only when BE selected that boundary.
        boundary = [i for i in candidates if i['kind'] in
                    ('ABORTED_EXECUTION', 'END_NOT_RECORDED', 'OPEN_AT_CAPTURE_END')]
        if boundary:
            candidates = boundary
        if len(candidates) != 1:
            raise ValueError('Backend incident has no unique equivalent native Toby rule incident')
        executions = {}
        for row in _rows(unit, 'SELECT * FROM execution WHERE job_id=?', (job_id,)):
            try:
                nid = native_execution(db, row, reverse)
            except ValueError:
                continue
            if nid not in executions:
                executions[nid] = row['execution_id']
            elif executions[nid] != row['execution_id']:
                executions[nid] = None  # Never invent a BE identity for ambiguous duplicates.
        timestamps = {reverse[row['event_id']]: row['ts'] for row in
                      _rows(unit, 'SELECT event_id,ts FROM parsed_event WHERE job_id=?', (job_id,))}
        return TobySnapshot(db, candidates[0], event_ids, executions, roots, timestamps)
    except BaseException:
        db.close()
        raise


def build_normal_reference(unit, baseline_id, *, max_events):
    if baseline_id is None:
        return load(None)
    samples = _rows(unit, """SELECT job_id,execution_id FROM baseline_execution
        WHERE baseline_id=? AND included=1 ORDER BY job_id,execution_id""", (baseline_id,))
    if not samples:
        raise ValueError('Normal baseline has no included samples')
    corpora = {}
    try:
        for sample in samples:
            job_id = sample['job_id']
            if job_id not in corpora:
                db, _, _, reverse = build_corpus(unit, job_id, max_events=max_events)
                corpora[job_id] = (db, set(), reverse)
                if sum(db.execute('SELECT count(*) FROM events').fetchone()[0]
                       for db, _, _ in corpora.values()) > max_events:
                    raise ValueError('Toby native normal corpus budget exceeded')
            db, selected, reverse = corpora[job_id]
            row = _single(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                          (job_id, sample['execution_id']))
            if row is None or row['execution_type'] != 'process':
                raise ValueError('Normal sample must be a backend Process')
            native_id = native_execution(db, row, reverse)
            if native_id in selected:
                raise ValueError('Multiple included samples map to the same native Process')
            selected.add(native_id)
        return from_databases([(db, selected) for db, selected, _ in corpora.values()],
                              source=baseline_id, source_policy='be_applied_included_processes')
    finally:
        for db, _, _ in corpora.values():
            db.close()
