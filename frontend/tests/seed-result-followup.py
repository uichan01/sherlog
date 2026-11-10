"""Isolated FE fixture: stored synthetic incidents/AI, never an actual AI/provider result."""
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
    fixture = runpy.run_path(str(Path(__file__).with_name('seed-result-api.py')))
data = json.loads(payload)
error = fixture['error']
record = next(x for x in fixture['records'] if x['id'] == error)
citation = dict(job_id='synthetic-result-job', event_id=error, source_root='Module1', source_file='20261006/sequence.log', line_no=int(error.rsplit(':', 1)[1]), ts=record['ts'])
ref = dict(job_id='synthetic-result-job', event_id=error)
response = dict(classification='core_error', selection_reason='합성 저장 응답 · 실제 AI 결과 아님', observed_facts=[dict(text='합성 오류 기록이 있어요.', evidence_refs=[ref])], suspected_points=[], evidence=[citation], limitations=['실제 AI 제공자를 호출하지 않은 합성 저장 응답이에요.'], next_checks=['원문 시각과 행을 확인해 주세요.'], usage=dict(input_tokens=None, output_tokens=None), selection_evidence_refs=[ref])

def seed(unit):
    # Synthetic child and standalone executions reproduce incident-to-timeline routing.
    for execution_id, parent in [('f-child', 's1'), ('f-orphan', None)]:
        unit.execute("INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,pairing_status,metrics_json) VALUES ('synthetic-result-job',?,?,'function',1,'missing_end','{}')", (execution_id, parent))
    for i in range(102):
        key = f'i{i:03}'
        unit.execute('INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json,feedback_json) VALUES (?,?,?,?,?,?)', ('synthetic-result-job', key, {1: 's1', 2: 'f-orphan', 3: 'f-child', 4: None}.get(i, 'p1'), 'parameter' if i == 101 else 'error', encode_json({'fixture': True, 'count': 1}), '[]'))
        unit.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)', ('synthetic-result-job', key, error, 'trigger'))
    unit.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)', ('synthetic-result-job', 'i000', fixture['start'], 'preceding'))
    for key, status, purpose, requested, body, validation in [
        ('stored-completed', 'completed', 'selection', '2026-10-28T00:00:03Z', response, {'schema': 'passed', 'citations': 'passed', 'numbers': 'passed', 'claims': 'passed', 'evidence_version': 'evidence-v1'}),
        ('latest-failed', 'failed', 'explanation', '2026-10-28T00:00:05Z', None, {})]:
        unit.execute('''INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,response_json,validation_json,error_message,requested_at,finished_at)
            VALUES ('synthetic-result-job',?,'i000',?,?,?,?,?,?,?,'2026-10-28T00:00:06Z')''', (key,purpose,status,encode_json({'model':'synthetic-stored-only','prompt_version':'fixture-v1'}),encode_json(body) if body else None,encode_json(validation),'AI_UNAVAILABLE' if status == 'failed' else None,requested))

with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps(dict(error=error,incidents=102,source=str(fixture['source']))))
