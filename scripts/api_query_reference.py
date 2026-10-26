"""Bounded, exact-order timeline query reference. Not a Repository or HTTP server."""
import json
import re
import sqlite3
import time
from datetime import datetime, timedelta

TIME_KEY="substr(ts,1,19)||'.'||substr(substr(ts,21)||'000000',1,6)"
SCOPE="(execution_id IN (SELECT value FROM json_each(:executions)) OR event_id IN (SELECT value FROM json_each(:shared)))"
COLUMNS='event_id,ts,file_id,byte_offset,message,'+TIME_KEY+' AS time_key'

class QueryBudgetExceeded(RuntimeError):
    pass

def normalized(value):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?',value):
        raise ValueError('Expected an original DATA timestamp without timezone')
    return datetime.fromisoformat(value).strftime('%Y-%m-%dT%H:%M:%S.%f')

def timeline_page(db, job_id, execution_ids, start, end, *, shared_event_ids=(), after=None, limit=200, budget_s=2):
    """Timed events only, using an owned read connection and a stable/frozen scope.

    The app encodes after into an opaque cursor. Untimed rows use a separate cursor
    section ordered by file_id,byte_offset,event_id. Caller hydrates at most limit rows.
    """
    if not 1 <= limit <= 500 or len(execution_ids)+len(shared_event_ids)>10000:
        raise ValueError('Invalid page or scope size')
    if not execution_ids and not shared_event_ids:
        return {'rows':[],'has_more':False,'after':None,'windows':0}
    low, high=normalized(start),normalized(end)
    if low>=high:
        raise ValueError('Expected start < end')
    if after and len(after)!=4:
        raise ValueError('Invalid cursor tuple')
    deadline=time.perf_counter()+budget_s
    params={'job':job_id,'executions':json.dumps(list(execution_ids)),'shared':json.dumps(list(shared_event_ids)),
            'low':low,'high':high,'take':limit+1}
    boundary=datetime.fromisoformat(max(low,after[0]) if after else low).replace(microsecond=0)
    outer_end=datetime.fromisoformat(high).replace(microsecond=0)+timedelta(seconds=1)
    records=[]
    windows=0
    # INDEXED BY uses the existing raw timestamp index, not an added cache column.
    probe=f'SELECT ts FROM parsed_event INDEXED BY ix_parsed_event_2 WHERE job_id=:job AND {SCOPE} AND ts>=:coarse AND ts<:outer_end ORDER BY ts LIMIT 1'
    query=f'SELECT {COLUMNS} FROM parsed_event INDEXED BY ix_parsed_event_2 WHERE job_id=:job AND {SCOPE} AND ts>=:coarse AND ts<:bucket_end AND ({TIME_KEY})>=:low AND ({TIME_KEY})<:high'
    if after:
        query+=f' AND (({TIME_KEY}),file_id,byte_offset,event_id)>(:last_time,:last_file,:last_offset,:last_event)'
        params.update(zip(('last_time','last_file','last_offset','last_event'),after))
    query+=' ORDER BY time_key,file_id,byte_offset,event_id LIMIT :take'
    db.set_progress_handler(lambda: int(time.perf_counter()>deadline),5000)
    try:
        while boundary<outer_end and len(records)<=limit:
            if time.perf_counter()>deadline:
                raise QueryBudgetExceeded('Timeline query budget exceeded')
            params.update(coarse=boundary.strftime('%Y-%m-%dT%H:%M:%S'),outer_end=outer_end.strftime('%Y-%m-%dT%H:%M:%S'))
            found=db.execute(probe,params).fetchone()
            if found is None:
                break
            # Jump to the next existing second instead of looping across empty days.
            boundary=datetime.fromisoformat(found[0]).replace(microsecond=0)
            params.update(coarse=boundary.strftime('%Y-%m-%dT%H:%M:%S'),
                bucket_end=(boundary+timedelta(seconds=1)).strftime('%Y-%m-%dT%H:%M:%S'),take=limit+1-len(records))
            records.extend(db.execute(query,params).fetchall())
            windows+=1
            boundary+=timedelta(seconds=1)
    except sqlite3.OperationalError as error:
        if getattr(error,'sqlite_errorcode',None)==sqlite3.SQLITE_INTERRUPT:
            raise QueryBudgetExceeded('Timeline query interrupted at budget') from error
        raise
    finally:
        db.set_progress_handler(None,0)
    has_more=len(records)>limit
    rows=records[:limit]
    cursor=(rows[-1][5],rows[-1][2],rows[-1][3],rows[-1][0]) if rows else None
    return {'rows':rows,'has_more':has_more,'after':cursor,'windows':windows}

def self_check():
    db=sqlite3.connect(':memory:')
    try:
        db.execute('CREATE TABLE parsed_event(job_id TEXT,event_id TEXT,file_id TEXT,execution_id TEXT,byte_offset INTEGER,ts TEXT,message TEXT,PRIMARY KEY(job_id,event_id))')
        db.execute('CREATE INDEX ix_parsed_event_2 ON parsed_event(job_id,ts,file_id,byte_offset)')
        rows=[('j','a','f2','x',10,'2026-10-06T23:59:59.5','a'),
              ('j','b','f1','x',10,'2026-10-06T23:59:59.500000','b'),
              ('j','c','f1','x',20,'2026-10-07T00:00:00','c'),
              ('j','d','f1','x',30,'2026-10-09T00:00:00.000001','d'),
              ('other','b','f1','x',10,'2026-10-06T23:59:59.5','foreign'),
              ('j','hidden','f1','another',10,'2026-10-06T23:59:59.5','hidden'),
              ('j','shared','f0',None,1,'2026-10-06T23:59:59.500','shared'),
              ('j','untimed','f0','x',2,None,'untimed')]
        db.executemany('INSERT INTO parsed_event VALUES (?,?,?,?,?,?,?)',rows)
        got=[];after=None
        while True:
            page=timeline_page(db,'j',['x'],'2026-10-06T23:59:59.500000','2026-10-09T00:00:00.000002',
                shared_event_ids=['shared'],after=after,limit=1)
            got+=page['rows']
            after=page['after']
            if not page['has_more']:
                break
        assert [r[0] for r in got]==['shared','b','a','c','d']
        assert got[2][1]=='2026-10-06T23:59:59.5'
        assert timeline_page(db,'j',[],'2026-10-06T00:00:00','2026-10-10T00:00:00')['rows']==[]
        try:
            timeline_page(db,'j',['x'],'2026-10-06T00:00:00','2026-10-10T00:00:00',budget_s=-1)
        except QueryBudgetExceeded:
            pass
        else:
            raise AssertionError('Budget guard did not execute')
        print('PASS: exact fractional order, all keyset pages, midnight, sparse days, shared/foreign scope, raw ts, empty scope, budget guard')
    finally:
        db.close()

if __name__=='__main__':
    self_check()
