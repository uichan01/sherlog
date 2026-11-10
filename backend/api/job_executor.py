"""Default job executor (-84): DATA file stages (-255) -> BE 2 (-180) -> batched result rows.

- Scope: the whole target date (-183: also functions/alarms outside any process, and an open run's
  lines after the last process line). Next-day process files are read so a run that crosses midnight
  keeps its End and a following Run, but rows anchored after the range end (the next day's first Run
  onward) are not stored as executions/incidents.
- complete(segment) is False where the selection range or a failed file cuts the stream (pairing:
  open runs become range_cut, not missing_end).
- Repeated candidates outside processes are grouped after the range cut (-181 group_repeats).
- Selected baselines (-182): each target process whose confirmed recipe/process_type matches is compared
  (execution.baseline_id), deviating items become one duration_deviation incident per process.
- Stored execution/incident IDs escape '%' and '/' (path_id): BE 2 IDs embed DATA event IDs, and the
  detail/feedback/analysis routes take them as one path segment.
"""
import asyncio
from datetime import datetime, timedelta
import json

from analysis.incidents import group_repeats
from analysis.ordering import stream_file, ts_micros
from analysis.pipeline import FIELDS, analyze, read_segments
from api.event_ingest import BatchLimits
from storage import encode_json

PROCESS_EVENTS = {'process_run', 'process_end', 'process_result', 'process_note', 'step_run'}


async def run_job(ctx, *, limits=None):
    limits = limits or BatchLimits()
    async with ctx.file_pipeline(limits=limits, report_progress=True) as files:
        process = await files.process_files()
        start, end = await asyncio.to_thread(process_window, ctx, process.file_ids, files.target_day)
        await ctx.advance('parsing', 'process_files', 30)
        alarm_observed = False
        if files.config['mode'] == 'full':
            if start is not None:
                window = await files.read_window(start, end)
                alarm_observed = (window.alarm_files_ready is True
                                  and await asyncio.to_thread(alarm_records_observed, ctx))
            await files.seal_catalog(start=start, end=end)
        config, profile, log_files, next_day = files.config, files.profile, dict(files.log_files), files.next_day
    if start is None:
        await ctx.issue('NO_PROCESS_RUNS', '대상 날짜에 시각이 있는 공정 기록이 없습니다.')
    baselines, skipped = await asyncio.to_thread(load_baselines, ctx, config)
    for choice in skipped:
        await ctx.issue('BASELINE_RULES_MISMATCH', f"정상 기준({choice['recipe']}·{choice['process_type']})의 규칙 버전이 "
                        '작업과 달라 비교하지 않았습니다.')
    await ctx.advance('analyzing', 'analysis', 50)
    process_bound = (next_day.strftime('%Y%m%d'), 23)
    window_bound = process_bound if end is None else (end[:10].replace('-', ''), int(end[11:13]))
    result = await asyncio.to_thread(analyze_job, ctx, config, profile, log_files, end,
                                     process_bound, window_bound, alarm_observed, baselines)
    compared = set(result[-1].values())
    for (recipe, process_type), baseline in baselines.items():
        if baseline['baseline_id'] not in compared:
            await ctx.issue('BASELINE_NO_MATCHING_RUNS', f'정상 기준({recipe}·{process_type})과 레시피·공정 종류가 '
                            '같은 대상 공정이 없어 비교하지 않았습니다.')
    await ctx.advance('analyzing', 'saving', 80)
    await save(ctx, *result, chunk=limits.max_rows)
    await ctx.complete(required_ok=True)


def load_baselines(ctx, config):
    """Selected baselines -> ({(recipe, process_type): baseline}, choices skipped for another rules_version).

    Admission already checked module/profile/recipe/process_type; AI evidence rejects a rules_version mismatch.
    """
    chosen = [c for c in config['baselines'] if c.get('baseline_id')]
    out, skipped = {}, []
    with ctx.service.database.reader() as unit:
        for choice in chosen:
            row = unit.fetchone('SELECT version, metrics_json FROM normal_baseline WHERE baseline_id=?', (choice['baseline_id'],))
            metrics = json.loads(row['metrics_json'])
            if metrics.get('rules_version') != config['policy']['rules_version']:
                skipped.append(choice)
                continue
            out[(choice['recipe'], choice['process_type'])] = {'baseline_id': choice['baseline_id'],
                                                                'version': row['version'], 'items': metrics['items']}
    return out, skipped


def alarm_records_observed(ctx):
    with ctx.service.database.reader() as unit:
        return alarm_files_observed(unit, ctx.job_id)


def alarm_files_observed(unit, job_id):
    """File presence alone cannot establish an observed zero alarm count.

    DATA can finish a read while leaving an incomplete final line unread, or
    preserving partial/unparsed lines. Keep such alarm coverage unknown in BE 2.
    Date/window availability is checked separately by FileStageResult (ALARM_UNAVAILABLE issue).
    """
    files = unit.fetchall('SELECT log_type,size_bytes,read_offset,parse_stats_json FROM log_file '
                          'WHERE job_id=? AND source_root=?', (job_id, 'alarm'))
    for file in files:
        saved = json.loads(file['parse_stats_json'])
        stats = saved.get('stats')
        if (file['log_type'] != 'alarm' or saved.get('state') != 'parsed'
                or file['read_offset'] != file['size_bytes'] or saved.get('error') is not None
                or not isinstance(stats, dict) or stats.get('partial') != 0 or stats.get('unparsed') != 0):
            return False
    return bool(files)


def process_window(ctx, file_ids, target_day):
    """Target-date span: the whole day, extended to the last process line before the next day's first Run
    (a run crossing midnight keeps its End). (None, None) when the day has no timed process line."""
    day = target_day.isoformat()
    lines, next_run = [], None
    for file_id in file_ids:
        for page in ctx.event_batches(file_id, fields=('ts', 'event_type')):
            for row in page:
                micros = ts_micros(row['ts'])
                if micros is None or row['event_type'] not in PROCESS_EVENTS:
                    continue
                lines.append((micros, row['ts']))
                if row['event_type'] == 'process_run' and row['ts'][:10] > day and (next_run is None or micros < next_run):
                    next_run = micros
    if not any(line[1][:10] == day for line in lines):
        return None, None
    day_end = f'{day}T23:59:59.999999'
    last = max(line for line in lines if next_run is None or line[0] < next_run)
    return f'{day}T00:00:00', last[1] if last[0] > ts_micros(day_end) else day_end


def _start(f):
    return datetime.strptime(f.date, '%Y%m%d') + timedelta(hours=f.hour or 0)


def analyze_job(ctx, config, profile, log_files, end, process_bound, window_bound, alarm_observed, baselines):
    with ctx.service.database.reader() as unit:
        states = {r['file_id']: json.loads(r['parse_stats_json']).get('state') for r in
                  unit.fetchall('SELECT file_id, parse_stats_json FROM log_file WHERE job_id=?', (ctx.job_id,))}
    streams = {fid: stream_file(fid, f, profile) for fid, f in log_files.items() if f.log_type is not None}
    parsed = [s for fid, s in streams.items() if states.get(fid) == 'parsed']
    failed = {(s.stream, _start(s)) for fid, s in streams.items() if states.get(fid) != 'parsed'}

    def complete(group):
        last = group[-1]
        bound = process_bound if log_files[last.file_id].is_process_file else window_bound
        step = timedelta(hours=1) if last.hour is not None else timedelta(days=1)
        return (last.date, 23 if last.hour is None else last.hour) < bound and (last.stream, _start(last) + step) not in failed

    # ponytail: ids after the cut are kept in memory (rest of next-day process files); stream them out if that grows.
    cut, late = (None if end is None else ts_micros(end)), set()

    def batches(file_id):
        for page in ctx.event_batches(file_id, fields=FIELDS):
            if cut is not None:
                late.update(r['event_id'] for r in page if (ts_micros(r['ts']) is not None and ts_micros(r['ts']) > cut))
            yield page

    policy = config['policy']
    result = analyze(read_segments(parsed, batches, complete=complete), rules_version=policy['rules_version'],
                     alarm_observed=alarm_observed, missing_end_minutes=policy['missing_end_minutes'],
                     baselines=baselines, deviation_percent=policy['deviation_percent'])
    dropped = set()
    for x in result.hierarchy.executions:  # parents precede children (same segment, earlier line)
        if x.parent_execution_id in dropped or (x.start_event_id or x.end_event_id) in late:
            dropped.add(x.execution_id)
    executions = [x for x in result.hierarchy.executions if x.execution_id not in dropped]
    attribution = [(x, e) for e, x in result.hierarchy.attribution.items() if x not in dropped]
    incidents = group_repeats(i for i in result.incidents if i.execution_id not in dropped
                              and not any(role == 'trigger' and e in late for e, role in i.evidence))
    applied = {x: b for x, b in result.baseline_ids.items() if x not in dropped}
    return executions, attribution, result.hierarchy.links, incidents, applied


def path_id(value):
    return None if value is None else value.replace('%', '%25').replace('/', '%2F')


def stored_metrics(x):
    """BE 2 metrics -> the stored keys the read APIs expect (EXECUTIONS_API.md "BE 2 저장 연동 기준")."""
    metrics = dict(x.metrics)
    refs = metrics.get('metadata_refs')
    if isinstance(refs, dict):  # {key: {status, event_ids}} -> event_id array; reads recompute the status
        metrics['metadata_refs'] = sorted({e for ref in refs.values() for e in ref['event_ids']})
    if x.pairing_status == 'boundary_only' and 'boundary_event_id' in metrics:
        metrics['boundary_end_event_id'] = metrics['boundary_event_id']  # reads verify it is an ancestor's End
    return encode_json(metrics)


def incident_metrics(i):
    metrics = dict(i.metrics)
    if 'linked_execution_ids' in metrics:
        metrics['linked_execution_ids'] = [path_id(v) for v in metrics['linked_execution_ids']]
    if 'alarm_links' in metrics:
        metrics['alarm_links'] = [{**v, 'incident_id': path_id(v['incident_id'])} for v in metrics['alarm_links']]
    if 'repeat' in metrics:
        metrics['repeat'] = {**metrics['repeat'], 'occurrences': [
            {**v, 'incident_id': path_id(v['incident_id']), 'execution_id': path_id(v['execution_id'])}
            for v in metrics['repeat']['occurrences']]}
    return encode_json(metrics)


async def save(ctx, executions, attribution, links, incidents, baseline_ids, *, chunk):
    """Each chunk is one writer transaction; parents commit before children and events."""
    plan = [
        ('INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,step_no,wafer_run_id,'
         'start_event_id,end_event_id,pairing_status,baseline_id,metrics_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
         [(path_id(x.execution_id), path_id(x.parent_execution_id), x.execution_type, x.ordinal, x.step_no,
           path_id(x.wafer_run_id), x.start_event_id, x.end_event_id, x.pairing_status,
           baseline_ids.get(x.execution_id), stored_metrics(x)) for x in executions]),
        ('UPDATE parsed_event SET execution_id=?2 WHERE job_id=?1 AND event_id=?3',
         [(path_id(x), e) for x, e in attribution]),
        ('INSERT INTO event_link VALUES (?,?,?,?,?,?)', [tuple(link) for link in links]),
        ('INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json) VALUES (?,?,?,?,?)',
         [(path_id(i.incident_id), path_id(i.execution_id), i.candidate_type, incident_metrics(i)) for i in incidents]),
        ('INSERT INTO incident_evidence VALUES (?,?,?,?)',
         [(path_id(i.incident_id), e, role) for i in incidents for e, role in i.evidence]),
    ]
    total=sum(len(values) for _,values in plan)
    committed=0;reported=80
    for sql, values in plan:
        for i in range(0, len(values), chunk):
            part = values[i:i + chunk]
            await ctx.write_batch(lambda unit, job_id: unit.executemany(sql, [(job_id, *v) for v in part]))
            committed+=len(part)
            progress=80+19*committed//total
            if progress>reported:
                await ctx.advance('analyzing','saving',progress)
                reported=progress
