from pathlib import Path

from api.catalog_runner import CatalogRunner
from api.catalog_paging import digest
from api.source_paging import SourceCursors
from api.errors import ApiError
from api.event_models import SourceExcerpt
from api.event_repository import EventRepository

WORKER = Path(__file__).with_name('source_worker.py')
ERRORS = {
    'missing': (410, 'SOURCE_MISSING', '원문 파일을 찾을 수 없습니다.'),
    'changed': (409, 'SOURCE_CHANGED', '원문 파일이 분석 당시와 달라졌습니다.'),
    'denied': (403, 'SOURCE_ACCESS_DENIED', '등록된 원문 파일에 접근할 수 없습니다.'),
    'line_large': (413, 'SOURCE_LINE_TOO_LARGE', '원문 행이 안전한 읽기 한도를 초과합니다.'),
    'unavailable': (503, 'SOURCE_UNAVAILABLE', '원문을 읽을 수 없습니다. 연결 상태를 확인하세요.'),
    'invalid': (500, 'SOURCE_METADATA_INVALID', '저장된 원문 위치와 프로파일을 확인하세요.'),
}


class EventService:
    def __init__(self, database):
        self.repository = EventRepository(database)
        self.runner = CatalogRunner()
        self.cursors = SourceCursors()

    def detail(self, job_id, event_id):
        return self.repository.detail(job_id, event_id)

    async def source(self, job_id, event_id, before, after, cursor=None):
        payload = self.repository.source(job_id, event_id)
        binding = digest({'job': job_id, 'event': event_id, 'source': payload})
        page = self.cursors.resolve(cursor, binding, payload['size']) if cursor else {}
        result = await self.runner.run({**payload, 'before': before, 'after': after, **page}, worker=WORKER)
        if 'error' in result:
            raise ApiError(*ERRORS.get(result['error'], ERRORS['invalid']))
        data = result['data']
        previous, following = data.pop('_before'), data.pop('_after')
        return SourceExcerpt(job_id=job_id, event_id=event_id, source_root=payload['source_root'],
                             source_file=payload['source_file'], **data,
                             before_cursor=self.cursors.create(binding, previous, 'before'),
                             after_cursor=self.cursors.create(binding, following, 'after'))

    async def close(self):
        await self.runner.close()
