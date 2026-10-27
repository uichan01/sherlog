from datetime import datetime, timezone
import re

from api.catalog_models import AccessCheck, DateItemPage, LogFilePage, PathTemplateResult
from api.catalog_paging import CatalogPaging, digest, stale
from api.catalog_runner import CatalogRunner
from api.errors import ApiError
from api.settings_models import RootConfig
from api.settings_service import clean_name, invalid, validate_root


def date_value(value, month=False):
    try:
        datetime.strptime(value, '%Y%m' if month else '%Y%m%d')
    except ValueError:
        invalid('month' if month else 'target_date')


class CatalogService:
    def __init__(self, settings, database):
        self.settings = settings
        self.database = database
        self.runner = CatalogRunner()
        self.paging = CatalogPaging()

    def _input(self, pm, profile_version=None):
        settings, tag = self.settings.get()
        canonical = settings.pm_aliases.get(pm, pm)
        module = next((m for m in settings.modules if m.pm == canonical), None)
        if module is None:
            raise ApiError(404, 'RESOURCE_NOT_FOUND', '등록된 PM을 찾을 수 없습니다.')
        profile = None
        if profile_version is not None:
            with self.database.reader() as reader:
                row = reader.fetchone('SELECT profile_json FROM parsing_profile WHERE profile_version=?', (profile_version,),
                                       json_columns={'profile_json': dict})
            if row is None:
                raise ApiError(404, 'RESOURCE_NOT_FOUND', '등록된 프로파일을 찾을 수 없습니다.')
            profile = row['profile_json']
        context = digest({'settings': tag, 'pm': canonical, 'root': module.root.model_dump(mode='json'), 'profile': profile})
        return canonical, module.root.path_template, profile, context

    def _result(self, result, *, cursor=False):
        if result.get('error'):
            kind = result['error']
            if kind == 'denied':
                raise ApiError(403, 'ROOT_ACCESS_DENIED', '로그 경로에 접근할 권한이 없습니다.')
            if kind == 'missing':
                if cursor:
                    stale()
                raise ApiError(404, 'ROOT_NOT_FOUND', '로그 기준 경로를 찾을 수 없습니다.')
            if kind == 'invalid':
                raise ApiError(422, 'UNSUPPORTED_PROFILE', '경로 또는 프로파일의 파일 분류 규칙을 확인하세요.')
            if kind == 'budget':
                raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '조회 크기 한도를 초과했습니다.', retryable=True)
            raise ApiError(503, 'ROOT_UNAVAILABLE', '로그 경로 조회를 완료할 수 없습니다.', retryable=True)
        data = result['data']
        if data.get('changed'):
            stale()
        return data

    async def check(self, pm):
        canonical, template, _, context = self._input(pm)
        result = await self.runner.run({'operation': 'check', 'template': template})
        if result.get('data', {}).get('changed'):
            stale()
        if self._input(pm)[3] != context:
            stale()
        kind = result.get('error')
        state = {'denied': 'denied', 'missing': 'missing'}.get(kind, 'error' if kind else 'available')
        return AccessCheck(pm=canonical, state=state,
                           checked_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                           message=None if state == 'available' else '로그 기준 경로의 위치와 접근 권한을 확인하세요.')

    async def infer(self, pm, request):
        if not clean_name(pm) or pm == 'alarm':
            invalid('pm')
        date_value(request.target_date)
        text = request.selected_path
        if '{' in text or '}' in text or re.search(r'(^|[\\/])\(?MOCK\)?([\\/]|$)', text, re.I):
            invalid('selected_path')
        validate_root(RootConfig(path_template=text + '/{날짜}', source_type='SYNTHETIC', masking_scope='unknown'), 'selected_path')
        result = await self.runner.run({'operation': 'infer', 'selected_path': text, 'target_date': request.target_date})
        if result.get('error') == 'invalid':
            invalid('selected_path')
        return PathTemplateResult(**self._result(result))

    async def listing(self, *, operation, pm, limit, cursor=None, month=None, target_date=None, profile_version=None):
        date_value(month if operation == 'dates' else target_date, month=operation == 'dates')
        binding = digest({'operation': operation, 'pm': pm, 'month': month, 'target_date': target_date,
                          'profile_version': profile_version, 'limit': limit})
        sid = None
        offset = 0
        snapshot = None
        if cursor is not None:
            sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
        try:
            canonical, template, profile, context = self._input(pm, profile_version)
        except ApiError as error:
            if snapshot is not None and error.status_code == 404:
                stale()
            raise
        if snapshot is not None and snapshot.context != context:
            stale()
        result = await self.runner.run({'operation': operation, 'template': template, 'pm': canonical,
                                        'month': month, 'target_date': target_date, 'profile': profile})
        data = self._result(result, cursor=cursor is not None)
        if cursor is not None:
            # It may have expired/been evicted while filesystem work was in flight.
            sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
        if self._input(pm, profile_version)[3] != context:
            stale()
        items = data['items']
        if operation == 'dates':
            with self.database.reader() as reader:
                analyzed = {row['target_date'] for row in reader.fetchall(
                    "SELECT DISTINCT target_date FROM analysis_job WHERE pm=? AND status='completed' "
                    "AND json_extract(config_json,'$.mode')='full' AND target_date LIKE ?", (canonical, month + '%'))}
            items = [{'date': date, 'analyzed': date in analyzed} for date in items]
        signature = digest({'items': items, 'identity': data['identity']})
        if snapshot is not None:
            if snapshot.signature != signature:
                stale()
        else:
            sid = self.paging.create(binding, context, signature, items)
        page_items, page = self.paging.page(sid, offset, limit)
        if operation == 'dates':
            return DateItemPage(items=page_items, page=page)
        return LogFilePage(items=page_items, page=page, total_files=len(items))

    async def close(self):
        await self.runner.close()
        self.paging.close()
