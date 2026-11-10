"""Synthetic FE history fixture. No analysis executor or user's database is used."""
import contextlib
import io
import json
import runpy
import sys
from pathlib import Path
from storage import Database, DatabaseSettings, encode_json
payload = sys.stdin.read()
data = json.loads(payload)
sys.stdin = io.StringIO(payload)
with contextlib.redirect_stdout(io.StringIO()):
    fixture = runpy.run_path(str(Path(__file__).with_name('seed-result-api.py')))
def seed(unit):
    for number in range(12):
        config = {**fixture['config'], 'equipment_id': 'EQ-B' if number == 0 else 'EQ-A', 'pm': 'PM1'}
        unit.execute('''INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,progress,config_json,created_at,started_at,finished_at)
            VALUES (?,'result-synthetic-v1',?,'20261014','completed',100,?,?,?,?)''',
            (f'history-{number:02}', 'other-module' if number == 0 else 'history-module', encode_json(config),
             f'2026-10-30T01:00:{number:02}Z', f'2026-10-30T01:00:{number:02}Z', f'2026-10-30T01:01:{number:02}Z'))
    config = {**fixture['config'], 'mode': 'process_index'}
    unit.execute('''INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,progress,config_json,created_at,finished_at)
        VALUES ('index-job','result-synthetic-v1','synthetic-module','20261006','cancelled',0,?,'2026-10-30T02:00:00Z','2026-10-30T02:00:01Z')''',(encode_json(config),))
    unit.execute("INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json) VALUES ('history-baseline','result-synthetic-v1','synthetic-module','R1','PROC',1,'{}')")
    unit.execute("INSERT INTO baseline_execution(baseline_id,job_id,execution_id,included) VALUES ('history-baseline','synthetic-result-job','p1',1)")
with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps({'source': fixture['source'].as_posix(), 'jobs': 15}))
