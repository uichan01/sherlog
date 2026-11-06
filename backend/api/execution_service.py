"""Read-only keyset pages and size-bounded terminal code-result caching."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from bisect import bisect_left, bisect_right
from collections import Counter, OrderedDict
from contextlib import contextmanager
from datetime import datetime, timedelta
import hmac
import json
import secrets
import threading
import time

from analysis.ordering import ts_micros
from api.catalog_paging import digest, invalid_cursor, stale
from api.errors import ApiError
from api.execution_models import ExecutionPage, Job, JobConfig, JobSummary
from api.execution_repository import ExecutionResolver, ancestors, nearest_process, array, budget_exceeded, MAX_EVIDENCE
from api.job_repository import ACTIVE, TERMINAL, diagnostics, job_row
from storage import StorageError


class ExecutionService:
    def __init__(self, database):
        self.database = database
        self.key = secrets.token_bytes(32)
        self.ttl = 120
        self.query_seconds = 2.0
        self.max_scan = 5000
        self.max_response_bytes = 1024 * 1024
        self.cache_max_bytes = 8 * 1024 * 1024
        self.cache_max_entries = 16
        self.cache = OrderedDict()
        self.guard = threading.RLock()

    @contextmanager
    def snapshot(self):
        try:
            with self.database.reader() as unit, unit.query_budget(self.query_seconds):
                yield unit
        except StorageError as error:
            if error.code == 'DB_QUERY_TIMEOUT':
                budget_exceeded()
            raise

    def bounded(self, model):
        size = len(model.model_dump_json().encode('utf-8'))
        if size > self.max_response_bytes:
            budget_exceeded()
        return size

    def _cursor(self, binding, signature, key, direction):
        data = {'b': binding, 's': signature, 'k': key, 'd': direction, 't': time.monotonic()}
        body = urlsafe_b64encode(json.dumps(data, separators=(',', ':')).encode()).rstrip(b'=')
        return (body + b'.' + urlsafe_b64encode(hmac.digest(self.key, body, 'sha256')).rstrip(b'=')).decode()

    def _resolve(self, token, binding, signature):
        try:
            if len(token) > 4096:
                invalid_cursor()
            body, mac = token.encode('ascii').split(b'.')
            if not hmac.compare_digest(mac, urlsafe_b64encode(hmac.digest(self.key, body, 'sha256')).rstrip(b'=')):
                invalid_cursor()
            value = json.loads(urlsafe_b64decode(body + b'=' * (-len(body) % 4)))
            if (set(value) != {'b', 's', 'k', 'd', 't'} or value['b'] != binding
                    or value['d'] not in ('after', 'before') or not isinstance(value['k'], list)
                    or len(value['k']) != 2 or type(value['k'][0]) is not int or value['k'][0] < 1
                    or not isinstance(value['k'][1], str) or not value['k'][1]
                    or type(value['t']) not in (int, float)):
                invalid_cursor()
            if value['s'] != signature or time.monotonic() - value['t'] >= self.ttl:
                stale()
            return value['k'], value['d']
        except (ValueError, TypeError, KeyError, UnicodeError):
            invalid_cursor()

    def detail(self, job_id, execution_id):
        with self.snapshot() as unit:
            job = job_row(unit, job_id)
            row = unit.fetchone('SELECT * FROM execution WHERE job_id=? AND execution_id=?', (job_id, execution_id))
            if row is None:
                raise ApiError(404, 'RESOURCE_NOT_FOUND', '실행을 찾을 수 없습니다.')
            result = ExecutionResolver(unit, job_id, [row]).restore(row)
            result = self._counts(unit, job, [result])[0]
            self.bounded(result)
            return result

    def list(self, job_id, filters, limit, cursor):
        with self.snapshot() as unit:
            job = job_row(unit, job_id)
            binding = digest({'path': 'executions', 'job': job_id, 'filters': filters, 'limit': limit})
            signature = digest(job)
            anchor, direction = self._resolve(cursor, binding, signature) if cursor else (None, 'after')
            provisional = job['status'] in ACTIVE
            if cursor and provisional:
                stale()
            clauses, args = ['job_id=?', 'execution_type=?'], [job_id, filters['execution_type']]
            for name in ('parent_execution_id', 'wafer_run_id', 'pairing_status'):
                value = filters.get(name)
                if value is not None and not (name == 'wafer_run_id' and filters['execution_type'] != 'process'):
                    clauses.append(name + '=?'); args.append(value)
            parent = filters.get('parent_execution_id')
            if parent is not None and unit.scalar('SELECT 1 FROM execution WHERE job_id=? AND execution_id=?', (job_id, parent)) is None:
                raise ApiError(404, 'RESOURCE_NOT_FOUND', '부모 실행을 찾을 수 없습니다.')
            items, scanned = [], 0
            more = False
            step = min(501, max(100, limit + 1))
            while len(items) <= limit:
                where, params = list(clauses), list(args)
                if anchor:
                    where.append('(ordinal,execution_id)' + ('>' if direction == 'after' else '<') + '(?,?)')
                    params.extend(anchor)
                order = 'ASC' if direction == 'after' else 'DESC'
                rows = unit.fetchall('SELECT * FROM execution WHERE ' + ' AND '.join(where)
                                     + f' ORDER BY ordinal {order},execution_id {order} LIMIT ?', (*params, step))
                if not rows:
                    break
                scanned += len(rows)
                if scanned > self.max_scan:
                    budget_exceeded()
                resolver = ExecutionResolver(unit, job_id, rows)
                for row in rows:
                    item = resolver.restore(row)
                    if filters.get('wafer_run_id') is not None and item.wafer_run_id != filters['wafer_run_id']:
                        continue
                    if filters.get('recipe') is not None and item.attributes.recipe.value != filters['recipe']:
                        continue
                    if filters.get('process_type') is not None and item.process_type != filters['process_type']:
                        continue
                    items.append(item)
                    if len(items) > limit:
                        more = True
                        break
                if more or len(rows) < step:
                    break
                anchor = [rows[-1]['ordinal'], rows[-1]['execution_id']]
            items = self._counts(unit, job, items[:limit])
            if direction == 'before':
                items.reverse()
            next_cursor = previous_cursor = None
            if items and not provisional:
                if (more if direction == 'after' else bool(cursor)):
                    next_cursor = self._cursor(binding, signature, [items[-1].ordinal, items[-1].execution_id], 'after')
                if (bool(cursor) if direction == 'after' else more):
                    previous_cursor = self._cursor(binding, signature, [items[0].ordinal, items[0].execution_id], 'before')
            result = ExecutionPage(items=items, page={'next_cursor': next_cursor, 'previous_cursor': previous_cursor, 'provisional': provisional})
            self.bounded(result)
            return result

    @staticmethod
    def _counts(unit, job, items):
        """-336: per process, incident candidates owned by it and alarm_act inside its start~end.

        A candidate on a Step/Function counts for its nearest process (the D04 '주의' rule). Counts are
        computed at read time, never stored. While the job runs, or when a bound is hit, they are null,
        never a guessed 0 (also for a reversed start/end). Non-process rows are returned unchanged."""
        processes = [item for item in items if item.execution_type == 'process']
        if not processes:
            return items
        candidates = alarms = None
        if job['status'] in TERMINAL:
            rows = unit.fetchall('SELECT execution_id FROM incident WHERE job_id=? AND execution_id IS NOT NULL LIMIT ?',
                                 (job['job_id'], MAX_EVIDENCE + 1))
            if len(rows) <= MAX_EVIDENCE:
                chains = ancestors(unit, job['job_id'], [row['execution_id'] for row in rows])
                candidates = Counter()
                for row in rows:
                    process = nearest_process(chains.get(row['execution_id'], []))
                    if process:
                        candidates[process['execution_id']] += 1
            spans = [(item.start_ts, item.end_ts) for item in processes if item.start_ts and item.end_ts]
            if spans:
                # (job_id, ts) index range on the page's span, then exact microsecond comparison
                low, high = min(a for a, _ in spans)[:19], max(b for _, b in spans)[:19] + '~'
                rows = unit.fetchall("SELECT ts FROM parsed_event WHERE job_id=? AND ts>=? AND ts<=? AND event_type='alarm_act' LIMIT ?",
                                     (job['job_id'], low, high, MAX_EVIDENCE + 1))
                if len(rows) <= MAX_EVIDENCE:
                    alarms = sorted(t for t in (ts_micros(row['ts']) for row in rows) if t is not None)
        result = []
        for item in items:
            if item.execution_type == 'process':
                start, end = ts_micros(item.start_ts), ts_micros(item.end_ts)
                alarm_count = (bisect_right(alarms, end) - bisect_left(alarms, start)
                               if alarms is not None and start is not None and end is not None and start <= end else None)
                item = item.model_copy(update={'metrics': {**item.metrics,
                    'candidate_count': None if candidates is None else candidates[item.execution_id],
                    'alarm_count': alarm_count}})
            result.append(item)
        return result

    def summary(self, job_id):
        # Serialize cache fills, not progress polling. AI and feedback never enter
        # this cache: all returned data is frozen code evidence and job config.
        with self.guard, self.snapshot() as unit:
            row = job_row(unit, job_id)
            if row['status'] not in TERMINAL:
                raise ApiError(409, 'JOB_NOT_TERMINAL', '작업이 종료된 후 결과 요약을 조회하세요.')
            signature = digest(row)
            cached = self.cache.get(job_id)
            if cached and cached[0] == signature:
                self.cache.move_to_end(job_id)
                return cached[1].model_copy(deep=True)
            result = self._summary(unit, row)
            size = self.bounded(result)
            self.cache.pop(job_id, None)
            if size <= self.cache_max_bytes:
                while self.cache and (len(self.cache) >= self.cache_max_entries or sum(v[2] for v in self.cache.values()) + size > self.cache_max_bytes):
                    self.cache.popitem(last=False)
                if self.cache_max_entries > 0:
                    self.cache[job_id] = (signature, result, size)
            return result.model_copy(deep=True)

    def _summary(self, unit, row):
        job_id = row['job_id']
        config = json.loads(row['config_json'])
        job = Job(**{key: row[key] for key in ('job_id', 'profile_version', 'module_id', 'target_date', 'status', 'stage',
                                              'progress', 'created_at', 'started_at', 'finished_at')},
                  config=JobConfig(**{key: config[key] for key in JobConfig.model_fields}), issues=diagnostics(row).get('issues', []))
        coverage, file_count = self._coverage(unit, job, config)
        rows = unit.fetchall("SELECT * FROM execution WHERE job_id=? AND execution_type='process' ORDER BY ordinal,execution_id LIMIT ?", (job_id, MAX_EVIDENCE + 1))
        if len(rows) > MAX_EVIDENCE:
            budget_exceeded()
        executions = []
        for start in range(0, len(rows), 200):
            batch = rows[start:start + 200]
            resolver = ExecutionResolver(unit, job_id, batch)
            executions.extend(resolver.restore(item) for item in batch)
        counts = unit.fetchone('''SELECT (SELECT count(*) FROM execution WHERE job_id=?) AS executions,
             (SELECT count(*) FROM incident WHERE job_id=?) AS incidents,
             EXISTS(SELECT 1 FROM parsed_event WHERE job_id=?) AS events''', (job_id, job_id, job_id))
        first_ts, last_ts, histogram = self._event_summary(unit, job_id, job.config.observation_end)
        tiles, unlinked = self._tiles(unit, job, executions, coverage)
        return JobSummary(job=job, day={'date': job.target_date, 'file_count': file_count,
            'first_ts': first_ts, 'last_ts': last_ts,
            'recipes': sorted({candidate.value for item in executions for candidate in item.attributes.recipe.candidates}),
            'unknown_files': config.get('_lifecycle', {}).get('unknown_files', [])}, coverage=coverage,
            execution_count=counts['executions'], incident_count=counts['incidents'], alarm_histogram=histogram,
            results_available=bool((job.config.mode == 'full' and job.status == 'completed') or counts['events'] or counts['executions'] or counts['incidents']),
            wafer_tiles=tiles, unlinked_execution_count=unlinked, process_counts={
                'proc': sum(e.process_type == 'PROC' and e.pairing_status != 'orphan_end' for e in executions),
                'post': sum(e.process_type == 'POST' and e.pairing_status != 'orphan_end' for e in executions),
                'orphan_end': sum(e.pairing_status == 'orphan_end' for e in executions)})

    @staticmethod
    def _event_summary(unit, job_id, end=None):
        # -330: lines after the analysis span end (rest of the next day's files read for a run crossing midnight)
        # belong to the next day's job, as the executor's `late` cut already says. Same-format local times, so
        # comparing the text equals comparing the instants.
        # The timestamp index doesn't cover event_type. Read the job's rowid
        # range once instead of looking up every event twice in timestamp order.
        # Keep the job filter because other jobs' rows can be inside the range.
        rows = unit.fetchall('''WITH bounds AS (
                SELECT min(rowid) AS first, max(rowid) AS last FROM parsed_event WHERE job_id=?1
            ) SELECT event_type='alarm_act' AS is_alarm,
                     CASE WHEN event_type='alarm_act' THEN substr(ts,1,16)||':00' ELSE ts END AS stamp,
                     count(*) AS count
              FROM bounds CROSS JOIN parsed_event NOT INDEXED
              WHERE parsed_event.rowid BETWEEN bounds.first AND bounds.last AND job_id=?1
                AND event_type IN ('process_run','process_end','alarm_act') AND ts IS NOT NULL AND (?3 IS NULL OR ts <= ?3)
              GROUP BY is_alarm,stamp ORDER BY is_alarm,stamp LIMIT ?2''', (job_id, 2 * MAX_EVIDENCE + 1, end))
        process_count = alarm_bins = 0
        times, histogram = [], []
        for row in rows:
            stamp = row['stamp']
            micros = ts_micros(stamp)
            if row['is_alarm']:
                alarm_bins += 1
                if micros is not None:
                    end = (datetime.fromisoformat(stamp) + timedelta(minutes=1)).isoformat()
                    histogram.append({'start': stamp, 'end': end, 'count': row['count']})
            else:
                process_count += row['count']
                if micros is not None:
                    times.append((micros, stamp))
            if process_count > MAX_EVIDENCE or alarm_bins > MAX_EVIDENCE:
                budget_exceeded()
        return min(times)[1] if times else None, max(times)[1] if times else None, histogram

    @staticmethod
    def _coverage(unit, job, config):
        rows = unit.fetchall('''SELECT source_root,count(*) AS files,
            sum(CASE WHEN json_type(parse_stats_json,'$.stats')='object' THEN 1 ELSE 0 END) AS measured,
            sum(CASE WHEN json_extract(parse_stats_json,'$.state')='parsed' AND read_offset=size_bytes
                     AND json_type(parse_stats_json,'$.stats')='object' THEN 1 ELSE 0 END) AS complete,
            sum(json_extract(parse_stats_json,'$.stats.ok')) AS ok,
            sum(json_extract(parse_stats_json,'$.stats.partial')) AS partial,
            sum(json_extract(parse_stats_json,'$.stats.unparsed')) AS unparsed
            FROM log_file WHERE job_id=? GROUP BY source_root''', (job.job_id,))
        indexed = {row['source_root']: row for row in rows}
        coverage = []
        for root in sorted(set(job.config.roots) | {job.config.pm, 'alarm'} | set(indexed)):
            source = indexed.get(root)
            issues = [i for i in job.issues if i.source_root == root]
            scope = root in job.config.roots and (job.config.mode == 'full' or root == job.config.pm)
            known = config.get('_lifecycle', {}).get('catalog_complete', False)
            measured = source is not None and source['measured'] > 0
            totals = {key: source[key] or 0 for key in ('ok', 'partial', 'unparsed')} if measured else None
            parse_incomplete = totals is not None and (totals['partial'] > 0 or totals['unparsed'] > 0)
            if not scope:
                state = 'out_of_scope'
            elif not source:
                state = 'no_files' if known and not issues else 'unavailable'
            elif source['complete'] == source['files'] and known and not issues and not parse_incomplete:
                state = 'observed'
            else:
                state = 'partial' if measured else 'unavailable'
            saved_issues = [i.model_dump() for i in issues]
            if scope and source and source['complete'] != source['files']:
                saved_issues.append({'stage': 'read', 'source_root': root, 'code': 'FILE_OBSERVATION_INCOMPLETE',
                                     'message': '일부 대상 파일을 완전히 관측하지 못했습니다. 파일 상태를 확인하세요.'})
            if scope and parse_incomplete:
                saved_issues.append({'stage': 'read', 'source_root': root, 'code': 'FILE_PARSE_INCOMPLETE',
                                     'message': '완전히 해석하지 못한 로그 행이 있습니다. 파싱 프로파일과 파일 상태를 확인하세요.'})
            coverage.append({'source_root': root, 'state': state, 'stats': totals if scope else None, 'issues': saved_issues})
        return coverage, sum(row['files'] for row in rows)

    @staticmethod
    def _tiles(unit, job, executions, coverage):
        groups = {}
        process_to_group = {}
        unlinked = 0
        for execution in executions:
            if execution.wafer_run_id is None:
                # POST is a separate per-module process, never part of a wafer run (D03, DATA 4.4).
                unlinked += execution.process_type != 'POST'
            else:
                groups.setdefault(execution.wafer_run_id, []).append(execution)
                process_to_group[execution.execution_id] = execution.wafer_run_id
        candidates = unit.fetchall('SELECT execution_id FROM incident WHERE job_id=? AND execution_id IS NOT NULL LIMIT ?', (job.job_id, MAX_EVIDENCE + 1))
        if len(candidates) > MAX_EVIDENCE:
            budget_exceeded()
        chains = ancestors(unit, job.job_id, [item['execution_id'] for item in candidates])
        warned = set()
        for chain in chains.values():
            process = nearest_process(chain)
            if process and process['execution_id'] in process_to_group:
                warned.add(process_to_group[process['execution_id']])
        complete = (job.status == 'completed' and job.config.mode == 'full'
                    and ts_micros(job.config.observation_start) is not None and ts_micros(job.config.observation_end) is not None
                    and not any(issue.source_root is None for issue in job.issues)
                    and all(c['state'] in ('observed', 'no_files', 'out_of_scope') for c in coverage)
                    and all(c['stats'] is None or (c['stats']['partial'] == 0 and c['stats']['unparsed'] == 0) for c in coverage)
                    and any(c['source_root'] == job.config.pm and c['state'] == 'observed' for c in coverage))
        tiles = dict(total=len(groups), interrupted=0, attention=0, clear=0, unknown=0)
        for key, runs in groups.items():
            # Possible types in a parsing map do not prove required parts. BE 2
            # supplies its profile-based structural decision, not copied attrs.
            decisions = [run.metrics.get('expected_process_types') for run in runs]
            proved = all(isinstance(parts, list) and parts and all(part in ('PROC', 'POST') for part in parts)
                         and parts.count('PROC') == 1 for parts in decisions)
            expected = Counter(decisions[0]) if proved else Counter()
            proved = proved and all(Counter(parts) == expected for parts in decisions)
            actual = Counter(run.process_type for run in runs)
            identity = {name: {getattr(run.attributes, name).value for run in runs if getattr(run.attributes, name).state == 'confirmed'} for name in ('lot', 'wafer', 'slot')}
            identified = (len(identity['lot']) == 1 and len(identity['wafer']) <= 1 and len(identity['slot']) <= 1
                          and (len(identity['wafer']) == 1 or len(identity['slot']) == 1))
            coherent = all(getattr(run.attributes, name).state != 'conflict' for run in runs for name in ('recipe', 'lot', 'wafer', 'slot'))
            in_window = all(ts_micros(run.start_ts) is not None and ts_micros(run.end_ts) is not None
                            and ts_micros(job.config.observation_start) is not None and ts_micros(job.config.observation_end) is not None
                            and ts_micros(job.config.observation_start) <= ts_micros(run.start_ts) <= ts_micros(run.end_ts) <= ts_micros(job.config.observation_end)
                            for run in runs)
            if any(run.end_status == 'ABORTED' for run in runs):
                state = 'interrupted'
            elif (not complete or not proved or expected != actual or not identified or not coherent or not in_window
                  or any(run.pairing_status != 'paired' or run.duration.method != 'run_end' or run.end_status != 'SUCCESS' for run in runs)):
                state = 'unknown'
            else:
                state = 'attention' if key in warned else 'clear'
            tiles[state] += 1
        return tiles, unlinked

    def invalidate(self, job_id):
        with self.guard:
            self.cache.pop(job_id, None)

    def close(self):
        with self.guard:
            self.cache.clear()
            self.key = secrets.token_bytes(32)
