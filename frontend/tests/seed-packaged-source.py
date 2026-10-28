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


with Database(DatabaseSettings(Path(data['results']))) as database:
    database.write(seed)
print(json.dumps({'event_id': events[0].event_id}))
