"""Synthetic query experiment using the shipped DDL, not an HTTP/API benchmark."""
import argparse
import json
import os
import platform
import sqlite3
import statistics
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from api_query_reference import timeline_page

ROOT=Path(__file__).resolve().parents[1]
KEY="substr(ts,1,19)||'.'||substr(substr(ts,21)||'000000',1,6)"

def insert(db, table, values):
    db.execute('INSERT INTO '+table+' ('+','.join(values)+') VALUES ('+','.join('?' for _ in values)+')',tuple(values.values()))

def timed(db, sql, args, repeats=5):
    samples=[]
    rows=[]
    for _ in range(repeats):
        start=time.perf_counter()
        rows=db.execute(sql,args).fetchall()
        samples.append((time.perf_counter()-start)*1000)
    return {'median_ms':round(statistics.median(samples),3),'max_ms':round(max(samples),3),
            'rows':len(rows),'plan':[row[3] for row in db.execute('EXPLAIN QUERY PLAN '+sql,args)]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--events',type=int,default=2000000)
    parser.add_argument('--output',type=Path,default=ROOT/'.codex-build/API_QUERY_BENCH.json')
    args=parser.parse_args()
    if args.events < 10000:
        parser.error('at least 10000 events required')
    scratch=(ROOT/'.codex-build').resolve()
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='api-query-bench-',dir=scratch) as folder:
        directory=Path(folder).resolve()
        directory.relative_to(scratch)  # verify cleanup target stays in task scratch
        db=sqlite3.connect(directory/'synthetic.db')
        try:
            db.executescript((ROOT/'backend/storage/schema.sql').read_text(encoding='utf-8'))
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')
            profile=json.loads((ROOT/'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
            pid=f"{profile['name']}-v{profile['version']}"
            insert(db,'parsing_profile',dict(profile_version=pid,profile_json=json.dumps(profile)))
            insert(db,'analysis_job',dict(job_id='bench',profile_version=pid,module_id='Module1',target_date='20261006',
                status='analyzing',config_json='{}',created_at='2026-10-26T00:00:00Z',started_at='2026-10-26T00:00:01Z'))
            for f in range(100):
                insert(db,'log_file',dict(job_id='bench',file_id=f'f{f:03}',source_root='Module1',source_file=f'file{f:03}.log',
                    size_bytes=args.events*200,mtime=0))
            for parent in ('large','small'):
                insert(db,'execution',dict(job_id='bench',execution_id=parent,execution_type='process',ordinal=1,pairing_status='range_cut'))
                for step in range(20):
                    insert(db,'execution',dict(job_id='bench',execution_id=f'{parent}-s{step:02}',parent_execution_id=parent,
                        execution_type='step',ordinal=step+1,step_no=step+1,pairing_status='boundary_only'))
            db.commit()
            base=datetime(2026,10,6,8)
            half=args.events//2
            batch=[]
            start=time.perf_counter()
            sql='INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,pm,ts,message,event_type,level,level_source,parse_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)'
            for i in range(args.events):
                stamp=base+timedelta(milliseconds=i//3)
                raw=stamp.strftime('%Y-%m-%dT%H:%M:%S')
                micros=f'{stamp.microsecond:06}'
                fraction=micros.rstrip('0') or '0'
                ts=raw+'.'+(micros if i%3 else fraction)
                parent='large' if i<half else 'small'
                step=(i//max(1,half//20))%20
                f=i%100
                line=i//100+1
                event_id=f'Module1/file{f:03}.log:{line}'
                batch.append(('bench',event_id,f'f{f:03}',f'{parent}-s{step:02}',(line-1)*200,'Module1',ts,
                    'synthetic measurement '+('x'*100),'error' if i%1000==0 else 'info','ERROR' if i%1000==0 else 'INFO','rule','ok'))
                if len(batch)==5000:
                    db.executemany(sql,batch);db.commit();batch.clear()
                if i and i%500000==0:
                    print(f'inserted {i} synthetic events',flush=True)
            if batch:
                db.executemany(sql,batch);db.commit()
            insert_s=time.perf_counter()-start
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            db.execute('ANALYZE')
            base_size=(directory/'synthetic.db').stat().st_size
            start_key=base.strftime('%Y-%m-%dT%H:%M:%S')+'.000000'
            end_stamp=base+timedelta(milliseconds=half//3+1)
            end_key=end_stamp.strftime('%Y-%m-%dT%H:%M:%S.%f')
            scope="execution_id IN (SELECT execution_id FROM execution WHERE job_id='bench' AND parent_execution_id='large')"
            ordered=KEY+',file_id,byte_offset,event_id'
            full=f"SELECT event_id,ts,message FROM parsed_event WHERE job_id=? AND {scope} AND ts>=? AND ts<? ORDER BY {ordered} LIMIT 200"
            bounds=('bench',base.strftime('%Y-%m-%dT%H:%M:%S'),end_stamp.strftime('%Y-%m-%dT%H:%M:%S.%f'))
            before={'whole_large_process':timed(db,full,bounds)}
            bucket_end=base+timedelta(seconds=1)
            before['one_second_bucket']=timed(db,full,('bench',base.strftime('%Y-%m-%dT%H:%M:%S'),bucket_end.strftime('%Y-%m-%dT%H:%M:%S')))
            before['job_histogram']=timed(db,"SELECT substr(ts,1,16),count(*) FROM parsed_event WHERE job_id=? AND event_type='alarm_act' GROUP BY substr(ts,1,16)",('bench',),3)
            before['progress_row']=timed(db,'SELECT job_id,status,stage,progress,started_at,finished_at FROM analysis_job WHERE job_id=?',('bench',),7)
            scopes=[f'large-s{s:02}' for s in range(20)]
            reference_times=[]
            deep_times=[]
            deep_key=(base+timedelta(milliseconds=int(half*0.9)//3)).strftime('%Y-%m-%dT%H:%M:%S.%f')
            for _ in range(5):
                clock=time.perf_counter()
                page=timeline_page(db,'bench',scopes,start_key,end_key)
                reference_times.append((time.perf_counter()-clock)*1000)
                clock=time.perf_counter()
                deep=timeline_page(db,'bench',scopes,start_key,end_key,after=(deep_key,'',-1,''))
                deep_times.append((time.perf_counter()-clock)*1000)
            assert [(row[0],row[1],row[4]) for row in page['rows']]==db.execute(full,bounds).fetchall()
            before['bounded_reference_first_page']={'median_ms':round(statistics.median(reference_times),3),'max_ms':round(max(reference_times),3),'rows':len(page['rows']),'windows':page['windows']}
            before['bounded_reference_deep_page']={'median_ms':round(statistics.median(deep_times),3),'max_ms':round(max(deep_times),3),'rows':len(deep['rows']),'windows':deep['windows']}
            print('baseline queries finished; building optional index experiment',flush=True)
            index_start=time.perf_counter()
            db.execute(f'CREATE INDEX bench_optional_time_key ON parsed_event(job_id,({KEY}),file_id,byte_offset,event_id) WHERE ts IS NOT NULL')
            db.commit()
            index_s=time.perf_counter()-index_start
            db.execute('ANALYZE')
            indexed=f"SELECT event_id,ts,message FROM parsed_event INDEXED BY bench_optional_time_key WHERE job_id=? AND ts IS NOT NULL AND {scope} AND ({KEY})>=? AND ({KEY})<? ORDER BY {ordered} LIMIT 200"
            after={'expression_index_first_page':timed(db,indexed,('bench',start_key,end_key))}
            deep_key=(base+timedelta(milliseconds=int(half*0.9)//3)).strftime('%Y-%m-%dT%H:%M:%S.%f')
            after['expression_index_deep_page']=timed(db,indexed,('bench',deep_key,end_key))
            # Both methods must produce the same exact order despite fractional spelling.
            assert db.execute(full,bounds).fetchall()==db.execute(indexed,('bench',start_key,end_key)).fetchall()
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            indexed_size=(directory/'synthetic.db').stat().st_size
            report={'environment':{'os':platform.platform(),'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'logical_cpus':os.cpu_count()},
                'events':args.events,'large_process_events':half,'insert_seconds':round(insert_s,3),
                'database_mib':round(base_size/2**20,2),'optional_index_build_seconds':round(index_s,3),
                'optional_index_extra_mib':round((indexed_size-base_size)/2**20,2),'before':before,'after':after,
                'scope':'shipped DDL + synthetic rows; warmed local DB. Parsing, HTTP, AI, renderer and target PC are not measured.'}
            output=args.output.resolve();output.relative_to(ROOT.resolve())
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
        finally:
            db.close()

if __name__=='__main__':
    main()
