"""Synthetic FE picker fixture; no production data or actual executor/AI output."""
import contextlib
import io
import json
import runpy
import sys
from pathlib import Path
from storage import Database, DatabaseSettings, encode_json

payload = sys.stdin.read()
sys.stdin = io.StringIO(payload)
with contextlib.redirect_stdout(io.StringIO()):
    fixture = runpy.run_path(str(Path(__file__).with_name('seed-result-followup.py')))
data = json.loads(payload)

def seed(unit):
    # Global hierarchy ordinals need not be consecutive in the process-only list.
    unit.execute("UPDATE execution SET ordinal=CASE WHEN ordinal=3 THEN 104 ELSE ordinal*25+28 END WHERE job_id='synthetic-result-job' AND execution_type='process'")
    for i in range(12):
        config = dict(fixture['fixture']['config'])
        config.update(equipment_id='SYNTHETIC_EQ_B', pm='Module1')
        unit.execute('''INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,progress,config_json,created_at,started_at,finished_at)
            VALUES (?,'result-synthetic-v1','synthetic-module-b',?,'completed',100,?,?,?,?)''',
            (f'target-job-{i:02}', '20261007' if i == 0 else '20261008', encode_json(config), f'2026-10-27T00:{i:02}:00Z', '2026-10-27T00:00:01Z', '2026-10-27T00:00:02Z'))

with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps({'jobs': 14}))
