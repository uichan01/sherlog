"""FE integration fixture only: synthetic stored results, not the analysis executor."""
import json
from datetime import datetime, timedelta
from pathlib import Path
import sys

from storage import Database, DatabaseSettings, encode_json

data = json.load(sys.stdin)
folder = Path(data['logs']) / '20261006'
folder.mkdir(parents=True, exist_ok=True)
source = folder / 'sequence.log'
root = {'path_template': str(folder.parent / '{날짜}'), 'source_type': 'SYNTHETIC', 'masking_scope': 'FE result integration synthetic only'}
profile = {'name': 'result-synthetic', 'version': 1, 'status': 'approved', 'source': 'manual', 'log_types': [
    {'log_type': kind, 'file_patterns': ['^' + kind + '[.]log$'], 'encodings': ['utf-8'],
     'header': {'regex': '^ts=(?P<ts>[^|]+)[|]', 'ts_format': '%Y-%m-%d %H:%M:%S'},
     'rules': [{'id': 'ok', 'regex': '^(?P<value>.*)$', 'template': '<*>', 'event_type': 'info'}]}
    for kind in ['sequence', 'submodule', 'alarm']]}
config = {'mode': 'full', 'equipment_id': 'SYNTHETIC_EQ', 'pm': 'Module1', 'roots': {'Module1': root}, 'pm_aliases': {}, 'baselines': [],
          'policy': {'missing_end_minutes': 10, 'deviation_percent': 5, 'ai_enabled': False, 'max_evidence_lines': 100, 'rules_version': 'rules-demo-v1'},
          'observation_start': None, 'observation_end': None, 'allow_alarm_unavailable': True,
          '_lifecycle': {'catalog_complete': True, 'unknown_files': []}}
records = []
def record(kind='info', owner='p1', attrs=None, status=None, untimed=False, message='synthetic stored event'):
    number = len(records) + 1
    ts = None if untimed else (datetime(2026, 10, 6, 18) + timedelta(milliseconds=number)).isoformat(timespec='milliseconds')
    records.append({'id': f'Module1/20261006/sequence.log:{number}', 'ts': ts, 'kind': kind, 'owner': owner,
                    'attrs': attrs or {}, 'status': status, 'message': message})
    return records[-1]['id']

attrs = {'recipe': 'R1', 'lot': 'SYNTHETIC_LOT', 'wafer': 'W01', 'slot': '1'}
start = record('process_run', attrs=attrs)
step_start = record('step_run', owner='s1')
for i in range(103):
    record(message=f'synthetic stored info {i}')
error = record('error', message='ERROR synthetic literal <script>seed</script>  two spaces')
step_end = record('function_end', owner='s1', status='SUCCESS')
end = record('process_end', attrs=attrs, status='SUCCESS')
record(untimed=True, message='synthetic unknown timestamp')
other_start = record('process_run', owner='p2', attrs={**attrs, 'wafer': 'W02', 'recipe': 'R2'})
other_end = record('process_end', owner='p2', attrs={**attrs, 'wafer': 'W02', 'recipe': 'R3'}, status='SUCCESS')
missing = record('process_run', owner='p3', attrs={**attrs, 'wafer': 'W03', 'recipe': 'R3'})
content = bytearray()
for item in records:
    item['offset'] = len(content)
    content.extend((f"{item['ts']}|{item['message']}\n").encode('utf-8'))
source.write_bytes(content)
stat = source.stat()

def seed(unit):
    unit.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)', ('result-synthetic-v1', encode_json(profile)))
    for key, status in [('synthetic-result-job', 'completed'), ('empty-result-job', 'cancelled')]:
        unit.execute('''INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,progress,config_json,created_at,started_at,finished_at)
            VALUES (?,'result-synthetic-v1','synthetic-module','20261006',?,?,?,'2026-10-28T00:00:00Z','2026-10-28T00:00:01Z','2026-10-28T00:00:02Z')''',
            (key, status, 100 if status == 'completed' else 0, encode_json(config)))
    unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime,read_offset,line_count,parse_stats_json)
        VALUES ('synthetic-result-job','f1','Module1','20261006/sequence.log','sequence',?,?,?,?,?)''',
        (stat.st_size, stat.st_mtime, stat.st_size, len(records), encode_json({'state': 'parsed', 'stats': {'ok': len(records), 'partial': 0, 'unparsed': 0}, 'error': None})))
    for item in records:
        unit.execute('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,pm,ts,submodule,function,status,event_type,process_type,level,level_source,message,attrs_json,parse_status)
            VALUES ('synthetic-result-job',?,'f1',?,?,'Module1',?,'Submodule1','FUNCTION1',?,?,? ,?,'log',?,?,'ok')''',
            (item['id'], None, item['offset'], item['ts'], item['status'], item['kind'],
             'PROC' if item['kind'] in ('process_run', 'process_end', 'step_run') else None,
             'ERROR' if item['kind'] == 'error' else 'INFO', item['message'], encode_json(item['attrs'])))
    for key, ordinal, parent, kind, wafer, first, last, pairing in [
        ('p1', 1, None, 'process', 'W01', start, end, 'paired'),
        ('s1', 1, 'p1', 'step', None, step_start, step_end, 'paired'),
        ('p2', 2, None, 'process', 'W02', other_start, other_end, 'paired'),
        ('p3', 3, None, 'process', 'W03', missing, None, 'missing_end'),
        *[(f'p{i}', i, None, 'process', None, None, None, 'range_cut') for i in range(4, 104)]]:
        unit.execute('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,step_no,wafer_run_id,start_event_id,end_event_id,pairing_status,metrics_json)
            VALUES ('synthetic-result-job',?,?,?,?,?,?,?,?,?,?)''',
            (key, parent, kind, ordinal, 1 if kind == 'step' else None, wafer, first, last, pairing, encode_json({'expected_process_types': ['PROC']})))
    for item in records:
        unit.execute("UPDATE parsed_event SET execution_id=? WHERE job_id='synthetic-result-job' AND event_id=?", (item['owner'], item['id']))
    unit.execute('''INSERT INTO event_link(job_id,from_event_id,to_event_id,link_type,certainty,reason)
        VALUES ('synthetic-result-job',?,?,'context','inferred','synthetic relation only')''', (error, end))

with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps({'source': str(source), 'error': error, 'start': start, 'end': end, 'processes': 103, 'events': len(records)}))
