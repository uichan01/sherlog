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
from .input_quality import TobyInputError

VERSION = 'toby-native-input-v2'


def build_corpus(unit, job_id, *, max_events, allow_unpositioned=False):
    # Windows bundles place parsing beside ai; root-only offline callers use
    # the repository's backend namespace. Both import the same DATA helper.
    try:
        from parsing.error_signals import error_signal
    except ModuleNotFoundError as error:
        if error.name != 'parsing':
            raise
        from backend.parsing.error_signals import error_signal
    rows = _rows(unit, """SELECT e.*,f.source_file,f.source_root FROM parsed_event e
        JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
        WHERE e.job_id=? LIMIT ?""", (job_id, max_events + 1))
    if len(rows) > max_events:
        raise TobyInputError('Toby native input event budget exceeded')
    # Native ingest traverses sorted Paths, then physical line order. IDs and
    # timestamp tie ordering must not depend on BE's SQL result order.
    rows.sort(key=lambda r: (Path(r['source_file']), int(r['event_id'].rsplit(':', 1)[1])))
    roots = {}
    db = connect(Path(':memory:'))
    event_ids, source_roots, reverse = {}, {}, {}
    unpositioned = []
    try:
        for row in rows:
            path = str(Path(row['source_file']))
            prior = roots.setdefault(path, row['source_root'])
            if prior != row['source_root']:
                raise ValueError('Native source paths collide across backend roots')
            if row['ts'] is None or row['pm'] is None:
                if not allow_unpositioned:
                    raise TobyInputError('timestamp 또는 PM 누락', source_file=path,
                                         line_no=int(row['event_id'].rsplit(':',1)[1]))
                unpositioned.append(row)
                continue
            stamp = datetime.fromisoformat(row['ts'])
            if stamp.microsecond % 1000:
                raise TobyInputError('지원되지 않는 timestamp 정밀도', source_file=path,
                                     line_no=int(row['event_id'].rsplit(':',1)[1]))
            eid = insert_event(db, ts=stamp.isoformat(timespec='milliseconds'), pm=row['pm'],
                               message=row['message'], source_file=path,
                               source_line=int(row['event_id'].rsplit(':', 1)[1]))
            if eid is None:
                raise ValueError('Duplicate native source identity')
            event_ids[eid], source_roots[eid] = row['event_id'], row['source_root']
            reverse[row['event_id']] = eid
            # Alarm activation and message severity/content are separate axes.
            # Keep the raw "Warning" body, but classify the ACT event as alarm.
            if row.get('event_type') == 'alarm_act':
                db.execute("UPDATE events SET kind='alarm' WHERE id=?", (eid,))
            # DATA's approved header severity can expose an error even when
            # native message keywords do not. This is a candidate observation.
            basis = error_signal(row['message'], event_type=row.get('event_type'), attrs=json.loads(row.get('attrs_json', '{}')))
            if basis and row.get('event_type') != 'alarm_act':
                db.execute("UPDATE events SET kind='error' WHERE id=? AND kind NOT IN ('run','end','step_start')", (eid,))
        db.commit()
        reconstruct(db)
        if unpositioned:
            # File neighbors are physical positions, not inferred timestamps
            # or execution ownership. Bound prompt material, retain all raw in BE.
            from bisect import bisect_left
            by_file = {}
            for row in rows:
                if row['event_id'] in reverse:
                    by_file.setdefault((row['source_root'],row['source_file']),[]).append(
                        (int(row['event_id'].rsplit(':',1)[1]), row['event_id'], row['ts']))
            samples = []
            for row in unpositioned[:10]:
                line = int(row['event_id'].rsplit(':',1)[1])
                neighbors = by_file.get((row['source_root'],row['source_file']),[])
                position = bisect_left(neighbors,(line,))
                def neighbor(index):
                    if 0 <= index < len(neighbors):
                        n, event_id, ts = neighbors[index]
                        return dict(event_id=event_id,line_no=n,ts=ts)
                    return None
                samples.append(dict(event_id=row['event_id'], source_root=row['source_root'],
                    source_file=row['source_file'].replace('\\','/'), line_no=line,
                    missing_fields=[k for k in ('ts','pm') if row[k] is None],
                    raw_excerpt=row['message'][:400], raw_truncated=len(row['message'])>400,
                    previous=neighbor(position-1), following=neighbor(position),
                    association='unestablished'))
            db.execute('CREATE TABLE input_quality(payload TEXT NOT NULL)')
            db.execute('INSERT INTO input_quality VALUES(?)',(json.dumps(dict(
                unpositioned_count=len(unpositioned), samples=samples,
                samples_truncated=len(unpositioned)>len(samples)),ensure_ascii=False),))
            db.commit()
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
    db, event_ids, roots, reverse = build_corpus(unit, job_id, max_events=max_events, allow_unpositioned=True)
    try:
        required = evidence[0]['event_id']
        if required not in reverse:
            source = _single(unit, 'SELECT e.*,f.source_file FROM parsed_event e JOIN log_file f '
                'ON (e.job_id,e.file_id)=(f.job_id,f.file_id) WHERE e.job_id=? AND e.event_id=?', (job_id,required))
            raise TobyInputError('사건 기준점의 timestamp 또는 PM 누락', source_file=source['source_file'],
                                 line_no=int(required.rsplit(':',1)[1]))
        anchor_ids = equivalents(db, reverse[evidence[0]['event_id']])
        candidates = [i for i in detect(db) if i['anchor_event_id'] in anchor_ids]
        backend_run = _single(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                              (job_id, backend['execution_id']))
        if backend_run is not None:
            if backend_run['start_event_id'] and backend_run['start_event_id'] not in reverse:
                raise TobyInputError('사건 실행 시작의 timestamp 또는 PM 누락',
                    source_file=backend_run['start_event_id'].rsplit(':',1)[0],
                    line_no=int(backend_run['start_event_id'].rsplit(':',1)[1]))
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
        if not candidates:
            raise TobyInputError('INCIDENT_ANCHOR_NOT_CLASSIFIED: 사건 기준 원문은 읽었지만 Toby의 오류·알람·실행 사건 후보에 포함되지 않았습니다.')
        if len(candidates) > 1:
            raise TobyInputError('INCIDENT_ANCHOR_AMBIGUOUS: 같은 사건 기준 원문에 둘 이상의 Toby 사건 후보가 연결되어 하나를 확정할 수 없습니다.')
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
                      _rows(unit, 'SELECT event_id,ts FROM parsed_event WHERE job_id=?', (job_id,))
                      if row['event_id'] in reverse}
        incident = candidates[0]
        # The backend knows whether its selected capture was complete. Toby's
        # local corpus can only see an open Run at its own edge, so preserve a
        # backend-confirmed missing End for the uniquely mapped same execution.
        if (backend_run is not None and run_id is not None
                and incident['execution_id'] == run_id
                and backend_run['pairing_status'] == 'missing_end'
                and incident['kind'] == 'OPEN_AT_CAPTURE_END'):
            incident = {**incident, 'kind': 'END_NOT_RECORDED',
                        'detail': 'Backend observed no End in the completed capture'}
            db.execute("UPDATE executions SET status='END_NOT_RECORDED' WHERE id=?", (run_id,))
        metrics = json.loads(backend.get('metrics_json', '{}'))
        if metrics.get('rule_id') == 'error_signal_candidate':
            incident = {**incident,'kind':'ERROR_SIGNAL_CANDIDATE',
                        'detail':'Recorded error marker; body classification/incident relevance requires review',
                        'signal_basis':metrics.get('signal_basis')}
        return TobySnapshot(db, incident, event_ids, executions, roots, timestamps)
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
