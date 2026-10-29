"""Synthetic stored evidence fixture; not an implementation of the -84 executor."""
import json
from pathlib import Path
import sys

from parsing.engine import _LineParser
from parsing.profile import ParsingProfile
from storage import Database, DatabaseSettings, encode_json

data = json.load(sys.stdin)
path = Path(data['file'])
profile = ParsingProfile.model_validate(data['profile'])
parser = _LineParser(path.name, 'Module1', '20261006/' + path.name,
                     profile.log_types[0], profile.version_id, 'Module1', {})
events = parser.parse_chunk(path.read_bytes(), offset=0, line_no=1, mark_incomplete_tail=True)
assert len(events) == 1


def seed(unit):
    info = path.stat()
    unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime)
                    VALUES (?,'synthetic-file','Module1',?,'sequence',?,?)''',
                 (data['job'], '20261006/' + path.name, info.st_size, info.st_mtime))
    fields = events[0].model_dump(mode='json')
    columns, values = ['job_id', 'file_id'], [data['job'], 'synthetic-file']
    for key in ('event_id','byte_offset','pm','ts','submodule','function','status','event_type',
                'process_type','level','level_source','message','parse_status','unparsed_reason'):
        columns.append(key); values.append(fields[key])
    for key in ('args', 'params', 'attrs'):
        columns.append(key + '_json'); values.append(encode_json(fields[key]))
    unit.execute('INSERT INTO parsed_event (' + ','.join(columns) + ') VALUES (' + ','.join('?' for _ in values) + ')', values)
    unit.execute('''INSERT INTO execution(job_id,execution_id,execution_type,ordinal,pairing_status)
                    VALUES (?,'synthetic-process','process',1,'range_cut')''', (data['job'],))
    unit.execute("UPDATE parsed_event SET execution_id='synthetic-process' WHERE job_id=? AND event_id=?",
                 (data['job'], events[0].event_id))
    unit.execute('''INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json)
                    VALUES (?,'synthetic-incident','synthetic-process','structure','{"fixture":true}')''', (data['job'],))
    unit.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)',
                 (data['job'], 'synthetic-incident', events[0].event_id, 'boundary'))
    event = events[0]
    reference = dict(job_id=data['job'], event_id=event.event_id)
    # Stored response fixture for read/cancel bridge checks, never a model call.
    response = dict(classification=None, selection_reason=None, selection_evidence_refs=[],
        observed_facts=[dict(text='synthetic stored observation', evidence_refs=[reference])], suspected_points=[],
        evidence=[dict(**reference, source_root=event.source_root, source_file=event.source_file, line_no=event.line_no, ts=event.ts)],
        limitations=['Fixture only; no AI provider execution.'], next_checks=[], usage=dict(input_tokens=None, output_tokens=None))
    unit.execute('''INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,response_json,validation_json,requested_at,finished_at)
                    VALUES (?,'synthetic-analysis','synthetic-incident','explanation','completed',?,?,?,'2026-10-29T00:00:00Z','2026-10-29T00:00:01Z')''',
                 (data['job'], encode_json({'model': 'synthetic-read-fixture', 'prompt_version': 'fixture-only'}),
                  encode_json(response), encode_json({'schema': 'passed', 'citations': 'passed', 'numbers': 'passed', 'claims': 'passed', 'evidence_version': 'evidence-v1'})))


with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps({'event_id': events[0].event_id}))
