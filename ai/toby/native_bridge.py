"""Rebuild Toby's native input from BE messages, independent of BE's tree.

No evaluation labels or selected-answer positions enter this module. Original
BE identities are retained only for selecting an incident and returning links.
"""
from datetime import datetime, timedelta
from pathlib import Path
import json

from .backend_bridge import TobySnapshot, _rows, _single
from .log_pipeline import connect, insert_event, reconstruct
from .normal_baseline import from_databases, load
from .rule_detector import detect
from .input_quality import TobyInputError
from .failures import TobyFailure
from .alarm_lifecycle import record_alarm

VERSION = 'toby-native-input-v6-alarm-baseline'

# These BE incidents are computed from execution pairing or an approved normal
# baseline. A raw-line detector cannot rediscover them from the trigger alone.
RECORDED_RULES = {
    'duration_deviation': ('duration', 'DURATION_DEVIATION'),
    'parameter_out_of_range': ('parameter', 'PARAMETER_OUT_OF_RANGE'),
    'missing_end': ('structure', 'END_NOT_RECORDED'),
    'orphan_end': ('structure', 'ORPHAN_END'),
    'duplicate_run': ('structure', 'DUPLICATE_RUN'),
    'subfunction_end_missing': ('structure', 'END_NOT_RECORDED'),
    'post_missing': ('structure', 'POST_MISSING'),
}


def build_corpus(unit, job_id, *, max_events, allow_unpositioned=False, scope=None):
    # Windows bundles place parsing beside ai; root-only offline callers use
    # the repository's backend namespace. Both import the same DATA helper.
    try:
        from parsing.error_signals import error_signal
    except ModuleNotFoundError as error:
        if error.name != 'parsing':
            raise
        from backend.parsing.error_signals import error_signal
    oversized = _single(unit, 'SELECT 1 AS present FROM parsed_event WHERE job_id=? LIMIT 1 OFFSET ?',
                        (job_id, max_events)) is not None
    if oversized:
        if scope is None:
            raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
        refs = scope['event_ids']
        marks = ','.join('?' for _ in refs)
        rows = _rows(unit, f'''SELECT e.*,f.source_file,f.source_root FROM parsed_event e
            JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
            WHERE e.job_id=? AND ((e.pm=? AND e.ts BETWEEN ? AND ?)
                OR e.event_id IN ({marks})) LIMIT ?''',
            (job_id, scope['pm'], scope['start'], scope['end'], *refs, max_events + 1))
        if len(rows) > max_events:
            raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
        scope['applied'] = True
    else:
        rows = _rows(unit, """SELECT e.*,f.source_file,f.source_root FROM parsed_event e
            JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
            WHERE e.job_id=? LIMIT ?""", (job_id, max_events + 1))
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
            record_alarm(db, eid, row['message'], event_type=row.get('event_type'),
                         attrs=json.loads(row.get('attrs_json') or '{}'))
            # DATA's approved header severity can expose an error even when
            # native message keywords do not. This is a candidate observation.
            basis = error_signal(row['message'], event_type=row.get('event_type'), attrs=json.loads(row.get('attrs_json', '{}')))
            if basis and row.get('event_type') != 'alarm_act':
                db.execute("UPDATE events SET kind='error' WHERE id=? AND kind NOT IN ('run','end','step_start')", (eid,))
        db.commit()
        reconstruct(db)
        incomplete = [r for r in rows if r.get('parse_status') in ('partial', 'unparsed')]
        if incomplete:
            db.execute('CREATE TABLE parsing_quality_events(event_id INTEGER PRIMARY KEY)')
            db.executemany('INSERT INTO parsing_quality_events VALUES(?)',
                           [(reverse[r['event_id']],) for r in incomplete if r['event_id'] in reverse])
            db.execute('CREATE TABLE parsing_quality(payload TEXT NOT NULL)')
            db.execute('INSERT INTO parsing_quality VALUES(?)', (json.dumps(dict(
                incomplete_rows=len(incomplete), scope='retrieved_corpus',
                positioned_rows=sum(r['event_id'] in reverse for r in incomplete),
                raw_event_ids=[reverse[r['event_id']] for r in incomplete if r['event_id'] in reverse][:12],
                note='Unparsed bodies are retained. Absence of End/recovery/error is not established by these rows.'
            )),))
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


def _backend_process(unit, job_id, execution):
    """Use only stored parent links; time proximity is not execution identity."""
    seen = set()
    while execution is not None:
        if execution['execution_id'] in seen:
            raise TobyInputError('Backend execution parent cycle')
        seen.add(execution['execution_id'])
        if execution['execution_type'] == 'process':
            return execution
        parent = execution['parent_execution_id']
        execution = (_single(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                             (job_id, parent)) if parent else None)
    return None


def _recorded_observation(backend, evidence, reverse, metrics):
    """Pass BE-computed facts as facts, never as a model-proven cause."""
    rule = metrics.get('rule_id')
    expected, kind = RECORDED_RULES[rule]
    if backend['candidate_type'] != expected:
        raise TobyInputError('Backend incident type and rule disagree')
    positioned = [{'event_id': reverse[row['event_id']], 'role': row['role']}
                  for row in evidence if row['event_id'] in reverse]
    if not positioned or positioned[0]['role'] != 'trigger':
        raise TobyInputError('Backend selected incident has no positioned trigger')
    selected = []
    for item in metrics.get('items', []):
        refs = item.get('evidence_refs', [])
        selected.append({**{key: value for key, value in item.items() if key != 'evidence_refs'},
                         'evidence_event_ids': [reverse[event_id] for event_id in refs[:16]
                                                if event_id in reverse],
                         'evidence_truncated': len(refs) > 16,
                         'unpositioned_evidence_count': sum(event_id not in reverse for event_id in refs)})
    observation = {
        'rule_id': rule, 'candidate_type': expected, 'kind': kind,
        'basis': 'backend_recorded_rule_not_independently_redetected_by_toby',
        'baseline_id': metrics.get('baseline_id'),
        'baseline_version': metrics.get('baseline_version'),
        'threshold_percent': metrics.get('threshold_percent'),
        'observation': metrics.get('observation'),
        'evidence': positioned[:16],
        'evidence_truncated': len(positioned) > 16,
        'unpositioned_evidence_count': len(evidence) - len(positioned),
        'items': selected,
        'items_truncated': False,
    }
    return observation, kind


def _validate_recorded_rule(execution, rule, metrics, candidate_type):
    if candidate_type != RECORDED_RULES[rule][0]:
        raise TobyInputError('Backend incident type and rule disagree')
    if execution is None:
        raise TobyInputError('Backend recorded incident has no stored execution')
    expected_pairing = {
        'missing_end': 'missing_end', 'orphan_end': 'orphan_end',
        'duplicate_run': 'duplicate_run', 'subfunction_end_missing': 'boundary_only',
    }.get(rule)
    if expected_pairing and execution['pairing_status'] != expected_pairing:
        raise TobyInputError('Backend structural rule and execution pairing disagree')
    if rule in ('duration_deviation', 'parameter_out_of_range'):
        if (execution['execution_type'] != 'process' or not metrics.get('baseline_id')
                or execution['baseline_id'] != metrics['baseline_id']):
            raise TobyInputError('Backend statistical rule has no matching Process baseline')
    if rule == 'post_missing' and execution['execution_type'] != 'process':
        raise TobyInputError('Backend POST rule must refer to a Process')


def _event_observation(backend, source, metrics):
    """Accept an approved parsed fact, never a claimed error on an arbitrary row."""
    rule, kind, event_type = metrics.get('rule_id'), backend['candidate_type'], source.get('event_type')
    if kind == 'alarm' and rule == 'alarm' and event_type == 'alarm_act':
        return 'ALARM'
    if kind == 'error' and rule == 'error' and event_type == 'error':
        return 'EXPLICIT_ERROR'
    if (kind == 'error' and rule in ('process_aborted', 'function_aborted')
            and event_type == ('process_end' if rule == 'process_aborted' else 'function_end')
            and source.get('status') == 'ABORTED'):
        return 'ABORTED_EXECUTION'
    if kind == 'error' and rule == 'error_signal_candidate':
        try:
            from parsing.error_signals import error_signal
        except ModuleNotFoundError:
            from backend.parsing.error_signals import error_signal
        if error_signal(source['message'], event_type=event_type, attrs=json.loads(source.get('attrs_json') or '{}')):
            return 'ERROR_SIGNAL_CANDIDATE'
    return None


def build_snapshot(unit, job_id, incident_id, *, max_events):
    backend = _single(unit, 'SELECT * FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
    if backend is None:
        raise ValueError('Unknown backend incident')
    evidence = _rows(unit, """SELECT event_id,role FROM incident_evidence
        WHERE job_id=? AND incident_id=? ORDER BY CASE role WHEN 'trigger' THEN 0
        WHEN 'boundary' THEN 1 ELSE 2 END,event_id""", (job_id, incident_id))
    if not evidence:
        raise ValueError('Backend incident requires original evidence')
    stored_run = _single(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                         (job_id, backend['execution_id']))
    process = _backend_process(unit, job_id, stored_run)
    anchor = _single(unit, 'SELECT ts,pm FROM parsed_event WHERE job_id=? AND event_id=?',
                     (job_id, evidence[0]['event_id']))
    scope = None
    if anchor and anchor['ts'] and anchor['pm']:
        start = (process or stored_run or {}).get('start_ts') or anchor['ts']
        end = (process or stored_run or {}).get('end_ts')
        if not end and stored_run:
            # An unfinished execution is observed through the end of capture.
            end = _single(unit, 'SELECT max(ts) AS last_ts FROM parsed_event WHERE job_id=? AND pm=?',
                          (job_id, anchor['pm']))['last_ts']
        end = end or anchor['ts']
        scope = dict(pm=anchor['pm'],
                     start=(datetime.fromisoformat(start)-timedelta(seconds=600)).isoformat(timespec='milliseconds'),
                     end=(datetime.fromisoformat(end)+timedelta(seconds=120)).isoformat(timespec='milliseconds'),
                     event_ids=[row['event_id'] for row in evidence], applied=False)
        for node in (process, stored_run):
            if node:
                scope['event_ids'].extend(v for v in (node.get('start_event_id'), node.get('end_event_id')) if v)
        scope['event_ids'] = list(set(scope['event_ids']))
    db, event_ids, roots, reverse = build_corpus(unit, job_id, max_events=max_events,
                                               allow_unpositioned=True, scope=scope)
    try:
        required = evidence[0]['event_id']
        constraints = []
        source = _single(unit, 'SELECT e.*,f.source_file FROM parsed_event e JOIN log_file f '
                         'ON (e.job_id,e.file_id)=(f.job_id,f.file_id) WHERE e.job_id=? AND e.event_id=?',
                         (job_id, required))
        if source is None:
            raise TobyInputError('사건 기준 원문이 저장소에 없습니다.')
        if required not in reverse:
            source = _single(unit, 'SELECT e.*,f.source_file FROM parsed_event e JOIN log_file f '
                'ON (e.job_id,e.file_id)=(f.job_id,f.file_id) WHERE e.job_id=? AND e.event_id=?', (job_id,required))
            raise TobyInputError('사건 기준점의 timestamp 또는 PM 누락', source_file=source['source_file'],
                                 line_no=int(required.rsplit(':',1)[1]))
        metrics = json.loads(backend.get('metrics_json', '{}'))
        recorded_rule = metrics.get('rule_id') in RECORDED_RULES
        candidates = []
        if not recorded_rule:
            anchor_ids = equivalents(db, reverse[evidence[0]['event_id']])
            candidates = [i for i in detect(db) if i['anchor_event_id'] in anchor_ids]
        backend_run = _single(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                              (job_id, backend['execution_id']))
        run_id = None
        if recorded_rule:
            _validate_recorded_rule(backend_run, metrics['rule_id'], metrics,
                                    backend['candidate_type'])
        if backend_run is not None:
            if backend_run['start_event_id'] and backend_run['start_event_id'] not in reverse:
                constraints.append('실행 시작의 시각·PM을 확인하지 못해 실행 트리를 확정하지 않았습니다. 사건 원문과 확인된 시각 주변을 탐색하며 소속·전체 수행 시간은 미확인입니다.')
            try:
                run_id = native_execution(db, backend_run, reverse)
            except ValueError:
                run_id = None
                constraints.append('사건 실행을 Toby 실행 트리에 유일하게 연결하지 못했습니다. 확인된 사건 원문을 기준으로 탐색하며 시간상 주변 로그를 같은 실행으로 단정하지 않습니다.')
            if not recorded_rule:
                exact = [i for i in candidates if i['execution_id'] == run_id] if run_id is not None else []
                if exact:
                    candidates = exact
        if recorded_rule:
            observation, kind = _recorded_observation(backend, evidence, reverse, metrics)
            parent = _backend_process(unit, job_id, backend_run)
            process_id = None
            if parent is not None:
                try:
                    process_id = native_execution(db, parent, reverse)
                except ValueError:
                    pass  # Keep uncertain ownership visible, never guess by time.
            anchor_id = reverse[required]
            observed_process = db.execute('SELECT process_id FROM events WHERE id=?', (anchor_id,)).fetchone()[0]
            if (observed_process is not None and process_id is not None
                    and observed_process != process_id):
                raise TobyInputError('Backend incident and native event belong to different Processes')
            native_run = db.execute('SELECT kind,status FROM executions WHERE id=?', (run_id,)).fetchone() if run_id else None
            if native_run is not None and (metrics['rule_id'] in ('missing_end', 'subfunction_end_missing')
                                           and native_run['status'] not in ('OPEN', 'END_NOT_RECORDED')):
                observation['native_pairing_disagreement'] = {
                    'backend_pairing_status': backend_run['pairing_status'],
                    'native_status': native_run['status'],
                    'interpretation': 'conflicting_reconstruction_not_a_confirmed_end',
                }
            incident = {'incident_id': incident_id, 'kind': kind, 'anchor_event_id': anchor_id,
                        'process_id': process_id, 'execution_id': run_id,
                        'backend_process_execution_id': parent['execution_id'] if parent is not None else None,
                        'backend_incident_execution_id': backend['execution_id'],
                        'selected_rule_observation': observation,
                        'detail': 'Backend-selected candidate; causal meaning requires investigation'}
        else:
            # Same event may satisfy both an explicit error and an ABORT rule;
            # prefer the execution rule only when BE selected that boundary.
            boundary = [i for i in candidates if i['kind'] in
                        ('ABORTED_EXECUTION', 'END_NOT_RECORDED', 'OPEN_AT_CAPTURE_END')]
            if boundary:
                candidates = boundary
            if not candidates:
                observed_kind = _event_observation(backend, source, metrics)
                if observed_kind is None:
                    raise TobyInputError('INCIDENT_ANCHOR_NOT_CLASSIFIED: 사건 기준 원문의 오류·알람 분류를 검증할 수 없습니다.')
                incident = dict(incident_id=incident_id, kind=observed_kind,
                    anchor_event_id=reverse[required], execution_id=None, process_id=None)
                constraints.append('백엔드의 파싱된 사건과 원문은 확인했지만 Toby가 같은 사건을 재탐지하지 못했습니다. 실행 소속을 추정하지 않고 사건 주변 원문으로 제한하여 분석합니다.')
            elif len(candidates) > 1:
                observed_kind = _event_observation(backend, source, metrics)
                if observed_kind is None:
                    raise TobyInputError('INCIDENT_ANCHOR_AMBIGUOUS: 사건 기준 원문에 여러 실행 후보가 연결되어 소속을 확정할 수 없습니다.')
                incident = dict(incident_id=incident_id, kind=observed_kind,
                    anchor_event_id=reverse[required], execution_id=None, process_id=None)
                constraints.append('동일 원문의 실행 후보가 여러 개여서 어느 실행에도 임의로 연결하지 않았습니다. 사건 원문과 시간상 주변 로그만 검토합니다.')
            else:
                incident = candidates[0]
                if backend_run and run_id is None:
                    incident = {**incident, 'execution_id': None, 'process_id': None}
        quality = metrics.get('parsing_quality')
        if not quality and backend_run:
            quality = json.loads(backend_run.get('metrics_json') or '{}').get('parsing_quality')
        if quality:
            incident['parsing_quality'] = quality
            constraints.append('선택 실행 구간에 일부 읽지 못한 로그가 있습니다. End·복구 기록이 실제로 없었는지, 파싱하지 못한 것인지는 확정할 수 없습니다.')
        if constraints:
            incident['analysis_constraints'] = list(dict.fromkeys(constraints))
        if scope and scope['applied']:
            incident['retrieval_scope'] = {k: scope[k] for k in ('pm', 'start', 'end')}
            incident['retrieval_scope']['basis'] = 'selected_execution_plus_same_pm_600s_before_120s_after'
            incident['retrieval_scope']['whole_job'] = False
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
                      _rows(unit, 'SELECT event_id,ts FROM parsed_event WHERE job_id=? '
                            'AND event_id IN (SELECT value FROM json_each(?))',
                            (job_id, json.dumps(list(reverse))))
                      if row['event_id'] in reverse}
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
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='parsing_quality_events'").fetchone():
                if db.execute('SELECT 1 FROM events e JOIN parsing_quality_events q ON q.event_id=e.id '
                              'WHERE e.process_id=? LIMIT 1', (native_id,)).fetchone():
                    raise ValueError('Normal sample contains incompletely parsed rows')
            if native_id in selected:
                raise ValueError('Multiple included samples map to the same native Process')
            selected.add(native_id)
        return from_databases([(db, selected) for db, selected, _ in corpora.values()],
                              source=baseline_id, source_policy='be_applied_included_processes')
    finally:
        for db, _, _ in corpora.values():
            db.close()


def approved_normal_reference(unit, baseline_id, approved, *, max_events):
    """Keep immutable approved statistics even when training raw data is gone.

    BE parameter ranges describe Function-run means, not individual raw
    samples. Never substitute them as per-reading thresholds.
    """
    if approved['baseline_id'] != baseline_id:
        raise TobyInputError('Applied normal baseline ID mismatch')
    unavailable = None
    if not approved['included_samples']:
        reference = load(None)
        unavailable = 'all_training_raw_deleted'
    else:
        try:
            reference = build_normal_reference(unit, baseline_id, max_events=max_events)
        except TobyFailure as error:
            if str(error) != 'EVIDENCE_BUDGET_EXCEEDED':
                raise
            reference = load(None)
            unavailable = 'training_raw_cannot_be_reconstructed'
        except (ValueError, TobyInputError):
            reference = load(None)
            unavailable = 'training_raw_cannot_be_reconstructed'
    reference.update(source=baseline_id, source_policy='be_approved_statistics_with_optional_native_samples',
        approved_statistics=[{k: v for k, v in item.items() if k != 'sample_refs'} for item in approved['items']],
        approved_recipe=approved['recipe'], approved_process_type=approved['process_type'],
        native_sample_status=unavailable or ('partial_training_raw' if approved['deleted_sample_jobs'] else 'available'),
        deleted_sample_jobs=len(approved['deleted_sample_jobs']),
        comparison_semantics='approved_parameter_range_is_function_mean; native_range_is_raw_sample_min_max')
    return reference
