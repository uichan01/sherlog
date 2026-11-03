"""Size-bounded terminal minimap cache; SQL aggregates never hydrate messages."""
from bisect import bisect_right
from collections import OrderedDict
from datetime import datetime, timedelta
import json
import threading

from analysis.ordering import ts_micros
from api.catalog_paging import digest
from api.errors import ApiError
from api.execution_models import Job, JobConfig
from api.execution_repository import invalid_evidence
from api.execution_service import ExecutionService
from api.job_repository import ACTIVE, diagnostics, job_row
from api.timeline_models import TimelineOverview
from api.timeline_repository import ERROR, TIME_KEY, TimelineRepository, is_error, normalize_filters

ALARMS = "e.event_type IN ('alarm_act','alarm_clr','alarm_rcv')"


def is_alarm(row):
    return row['event_type'] in ('alarm_act', 'alarm_clr', 'alarm_rcv')


def edges(first, last, filters):
    if first is None:
        return []
    low = datetime.fromisoformat(filters['start'] or first)
    try:
        high = datetime.fromisoformat(filters['end']) if filters['end'] else datetime.fromisoformat(last) + timedelta(microseconds=1)
    except OverflowError:
        raise ApiError(422, 'VALIDATION_ERROR', '표시 가능한 끝 시각으로 범위를 좁혀 주세요.') from None
    span = ts_micros(high.isoformat()) - ts_micros(low.isoformat())
    count = min(120, span)
    return [(low + timedelta(microseconds=i * span // count)).isoformat(timespec='microseconds') for i in range(count + 1)]


def bin_case(boundaries):
    count=len(boundaries)-1
    span=ts_micros(boundaries[-1])-ts_micros(boundaries[0])
    if count==1:
        return '0'
    if span*count<=9223372036854775807:
        # SQLite parses whole seconds only; fractional digits stay integer.
        # ceil((delta+1)*count/span)-1 matches floor-projected bin edges.
        origin=ts_micros(boundaries[0])-ts_micros('1970-01-01T00:00:00')
        stamp="(CAST(strftime('%s',substr(e.ts,1,19)) AS INTEGER)*1000000+CAST(substr(substr(e.ts,21)||'000000',1,6) AS INTEGER))"
        return f'((({stamp}-({origin})+1)*{count}-1)/{span})'
    return balanced_bin_case(boundaries)


def balanced_bin_case(boundaries, start=0, end=None):
    """Balanced exact TEXT comparisons: no floating-point epoch multiplication."""
    end = len(boundaries) - 1 if end is None else end
    if end - start == 1:
        return str(start)
    mid = (start + end) // 2
    return f'CASE WHEN ({TIME_KEY})<:edge_{mid} THEN ({balanced_bin_case(boundaries,start,mid)}) ELSE ({balanced_bin_case(boundaries,mid,end)}) END'


class TimelineOverviewService:
    def __init__(self, database):
        self.budget = ExecutionService(database)
        self.guard = threading.RLock()
        self.cache = OrderedDict()
        self.max_entries = 16
        self.max_bytes = 8 * 1024 * 1024

    def overview(self, job_id, process_id, filters):
        filters = normalize_filters(filters)
        with self.guard, self.budget.snapshot() as unit:
            row = job_row(unit, job_id)
            repository = TimelineRepository(unit, job_id, process_id, filters)
            binding = digest([job_id, process_id, filters])
            signature = digest([row, repository.process])
            provisional = row['status'] in ACTIVE
            cached = self.cache.get(binding)
            if not provisional and cached and cached[0] == signature:
                self.cache.move_to_end(binding)
                return cached[1].model_copy(deep=True)
            repository.batch_size = 1024
            if filters['near_errors']:
                first = last = None
                untimed = 0
                for event in repository.selected():
                    if event['ts'] is None:
                        untimed += 1
                    else:
                        stamp = datetime.fromisoformat(event['ts']).isoformat(timespec='microseconds')
                        first = stamp if first is None else first
                        last = stamp
            else:
                scope_start, scope_end = repository.timed_bounds or (None, None)
                timed_params = {'scope_start': scope_start, 'scope_end': scope_end}
                timed_where = repository.predicates(True, False) + ' AND e.ts>=:scope_start AND e.ts<:scope_end'
                bounds = repository.query(f'''SELECT min({TIME_KEY}) AS first,max({TIME_KEY}) AS last,
                    sum(NOT coalesce(strftime('%Y-%m-%dT%H:%M:%S',substr(e.ts,1,19),'+0 seconds')=substr(e.ts,1,19),0)) AS bad
                    {repository.source} WHERE {timed_where}''', **timed_params)[0]
                if bounds['bad']:
                    invalid_evidence()
                first, last = bounds['first'], bounds['last']
                untimed = repository.untimed_count()
            boundaries = edges(first, last, filters)
            bins = [dict(start=a, end=b, events=0, errors=0, alarms=0) for a,b in zip(boundaries,boundaries[1:])]
            if bins:
                if filters['near_errors']:
                    for event in repository.selected():
                        if event['ts'] is None:
                            continue
                        stamp = datetime.fromisoformat(event['ts']).isoformat(timespec='microseconds')
                        target = bins[bisect_right(boundaries,stamp)-1]
                        target['events'] += 1
                        target['errors'] += is_error(event)
                        target['alarms'] += is_alarm(event)
                else:
                    grouped = repository.query(f'''SELECT {bin_case(boundaries)} AS bin,count(*) AS events,
                        sum(CASE WHEN {ERROR} THEN 1 ELSE 0 END) AS errors,
                        sum(CASE WHEN {ALARMS} THEN 1 ELSE 0 END) AS alarms
                        {repository.source} WHERE {timed_where} GROUP BY bin''',
                        **timed_params, **{'edge_'+str(i): value for i,value in enumerate(boundaries)})
                    for values in grouped:
                        bins[values['bin']].update({name: values[name] for name in ('events','errors','alarms')})
            config = json.loads(row['config_json'])
            job = Job(**{name: row[name] for name in ('job_id','profile_version','module_id','target_date','status','stage','progress','created_at','started_at','finished_at')},
                config=JobConfig(**{name: config[name] for name in JobConfig.model_fields}), issues=diagnostics(row).get('issues',[]))
            coverage, _ = ExecutionService._coverage(unit,job,config)
            result = TimelineOverview(bins=bins,untimed_count=untimed,coverage=coverage,provisional=provisional)
            size = self.budget.bounded(result)
            if not provisional and self.max_entries > 0 and size <= self.max_bytes:
                self.cache.pop(binding,None)
                while self.cache and (len(self.cache)>=self.max_entries or sum(v[2] for v in self.cache.values())+size>self.max_bytes):
                    self.cache.popitem(last=False)
                self.cache[binding] = (signature,result,size,job_id)
            return result.model_copy(deep=True)

    def invalidate(self, job_id):
        with self.guard:
            for binding,value in tuple(self.cache.items()):
                if value[3]==job_id:self.cache.pop(binding,None)

    def close(self):
        with self.guard:
            self.cache.clear()
            self.budget.close()
