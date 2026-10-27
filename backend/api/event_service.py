from pathlib import Path

from api.catalog_runner import CatalogRunner
from api.errors import ApiError
from api.event_models import SourceExcerpt
from api.event_repository import EventRepository

WORKER = Path(__file__).with_name('source_worker.py')
ERRORS = {
    'missing': (410, 'SOURCE_MISSING', '원문 파일을 찾을 수 없습니다.'),
    'changed': (409, 'SOURCE_CHANGED', '원문 파일이 분석 당시와 달라졌습니다.'),
    'denied': (403, 'SOURCE_ACCESS_DENIED', '등록된 원문 파일에 접근할 수 없습니다.'),
    'line_large': (413, 'SOURCE_LINE_TOO_LARGE', '원문 대상 행이 64KiB 한도를 초과합니다.'),
    'unavailable': (503, 'SOURCE_UNAVAILABLE', '원문을 읽을 수 없습니다. 연결 상태를 확인하세요.'),
    'invalid': (500, 'SOURCE_METADATA_INVALID', '저장된 원문 위치와 프로파일을 확인하세요.'),
}


class EventService:
    def __init__(self, database):
        self.repository = EventRepository(database)
        self.runner = CatalogRunner()

    def detail(self, job_id, event_id):
        return self.repository.detail(job_id, event_id)

    async def source(self, job_id, event_id, before, after):
        payload = self.repository.source(job_id, event_id)
        result = await self.runner.run({**payload, 'before': before, 'after': after}, worker=WORKER)
        if 'error' in result:
            raise ApiError(*ERRORS.get(result['error'], ERRORS['invalid']))
        return SourceExcerpt(job_id=job_id, event_id=event_id, source_root=payload['source_root'],
                             source_file=payload['source_file'], **result['data'])

    async def close(self):
        await self.runner.close()
