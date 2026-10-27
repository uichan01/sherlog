"""Read evidence in one short DB snapshot, without touching source files."""
from api.errors import ApiError
from api.event_models import EventDetail, EventRecord
from api.profile_repository import load_profile
from parsing.models import ParsedEvent
from storage import decode_json


def event_row(unit, job_id, event_id):
    row = unit.fetchone('''SELECT e.*, f.source_root, f.source_file, f.log_type,
                                  f.size_bytes, f.mtime, j.profile_version
                           FROM parsed_event e
                           JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id
                           JOIN analysis_job j ON j.job_id=e.job_id
                           WHERE e.job_id=? AND e.event_id=?''', (job_id, event_id))
    if row is None:
        raise ApiError(404, 'RESOURCE_NOT_FOUND', '이벤트를 찾을 수 없습니다.')
    return row


def restore_event(row):
    # A source filename can itself contain colons. Only the final suffix is a line number.
    line_no = int(row['event_id'].rsplit(':', 1)[1])
    fields = {name: row[name] for name in ParsedEvent.model_fields
              if name in row and name not in {'args', 'params', 'attrs'}}
    fields.update(line_no=line_no, args=decode_json(row['args_json'], list),
                  params=decode_json(row['params_json'], list), attrs=decode_json(row['attrs_json']))
    return ParsedEvent.model_validate(fields)


class EventRepository:
    def __init__(self, database):
        self.database = database

    def detail(self, job_id, event_id):
        with self.database.reader() as unit:
            row = event_row(unit, job_id, event_id)
            # Each arm uses its own endpoint index. Self-links are forbidden by DDL,
            # so UNION ALL cannot duplicate an edge and needs no distinct pass.
            links = unit.fetchall('''SELECT from_event_id,to_event_id,link_type,certainty,reason
                                      FROM event_link WHERE job_id=? AND from_event_id=?
                                      UNION ALL
                                      SELECT from_event_id,to_event_id,link_type,certainty,reason
                                      FROM event_link WHERE job_id=? AND to_event_id=?
                                      ORDER BY from_event_id,to_event_id,link_type''', (job_id, event_id, job_id, event_id))
            return EventDetail(record=EventRecord(job_id=job_id, file_id=row['file_id'],
                                                 execution_id=row['execution_id'], event=restore_event(row)), links=links)

    def source(self, job_id, event_id):
        with self.database.reader() as unit:
            row = event_row(unit, job_id, event_id)
            config = decode_json(unit.scalar('SELECT config_json FROM analysis_job WHERE job_id=?', (job_id,)))
            profile = load_profile(unit.fetchone('SELECT profile_json FROM parsing_profile WHERE profile_version=?',
                                                (row['profile_version'],)))
            kind = next((kind for kind in profile.log_types if kind.log_type == row['log_type']), None)
            root = config.get('roots', {}).get(row['source_root'])
            if kind is None or not isinstance(root, dict) or not isinstance(root.get('path_template'), str):
                raise ApiError(500, 'SOURCE_METADATA_INVALID', '저장된 원문 위치와 프로파일을 확인하세요.')
            return {'template': root['path_template'], 'source_file': row['source_file'],
                    'offset': row['byte_offset'], 'line_no': int(event_id.rsplit(':', 1)[1]),
                    'size': row['size_bytes'], 'mtime': row['mtime'], 'encodings': kind.encodings,
                    'source_root': row['source_root']}
