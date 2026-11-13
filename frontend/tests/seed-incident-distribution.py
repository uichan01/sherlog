"""Isolated stored synthetic candidates for the real Electron/API screen check."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
from storage import Database, DatabaseSettings

payload = sys.stdin.read()
sys.stdin = io.StringIO(payload)
with contextlib.redirect_stdout(io.StringIO()):
    runpy.run_path(str(Path(__file__).with_name('seed-result-api.py')))
data = json.loads(payload)
job = 'synthetic-result-job'


def seed(unit):
    rows = [(f'early-{n:03}', 'error', '2026-10-06T18:00:00', 'earlier error') for n in range(120)]
    rows += [(kind, kind, '2026-10-06T19:00:00', kind) for kind in ('structure', 'duration', 'parameter')]
    rows += [(f'alarm-{n}', 'alarm', '2026-10-06T20:00:00', 'alarm') for n in range(2)]
    rows += [('later', 'error', '2026-10-06T21:00:00', 'needle late error'), ('unknown', 'error', None, 'untimed error')]
    for n, (key, kind, ts, message) in enumerate(rows, 200):
        event_id = f'Module1/20261006/sequence.log:{n}'
        unit.execute('''INSERT INTO parsed_event(job_id,event_id,file_id,byte_offset,ts,event_type,message,parse_status,pm)
            VALUES (?,?,'f1',0,?,'error',?,'ok','Module1')''', (job, event_id, ts, message))
        unit.execute('INSERT INTO incident(job_id,incident_id,candidate_type,metrics_json) VALUES (?,?,?,?)', (job, key, kind, '{}'))
        unit.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)', (job, key, event_id, 'trigger'))


with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps({'total': 127, 'error': 122, 'alarm': 2, 'structure': 1, 'duration': 1, 'parameter': 1, 'untimed': 1}))
