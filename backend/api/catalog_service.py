from datetime import datetime, timezone
import json
from pathlib import Path
import re

from api.catalog_models import AccessCheck, DateItemPage, LogFilePage, PathTemplateResult, PmCandidateResult, ModuleDiscoveryResult
from api.catalog_paging import CatalogPaging, digest, stale
from api.catalog_runner import CatalogRunner
from api.errors import ApiError, budget_details
from api.settings_models import RootConfig
from api.settings_service import find_module, invalid, module_alarm_root, validate_root

CANDIDATE_WORKER = Path(__file__).with_name('pm_candidate_worker.py')
DISCOVERY_WORKER = Path(__file__).with_name('module_discovery_worker.py')
# -563: discovery walks up to 30 recent date folders; on the mentor's company share that passed the 5 s default
# (loopback 0.7 s). Other share reads were already raised in -549/-550. Electron waits a little longer (35 s).
DISCOVERY_TIMEOUT_S = 30
DEFAULT_PROFILE = Path(__file__).parents[1] / 'parsing/profiles/dummy_etch.json'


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

    def _profile(self, profile_version):
        with self.database.reader() as reader:
            row = reader.fetchone('SELECT profile_json FROM parsing_profile WHERE profile_version=?', (profile_version,),
                                   json_columns={'profile_json': dict})
        if row is None:
            raise ApiError(404, 'RESOURCE_NOT_FOUND', '등록된 프로파일을 찾을 수 없습니다.')
        return row['profile_json']

    def _input(self, module_id, profile_version=None, source='module'):
        settings, tag = self.settings.get()
        module = find_module(settings, module_id)
        if source not in ('module', 'alarm'):
            invalid('source')
        root = module.root
        pm = module.pm
        if source == 'alarm':
            root = module_alarm_root(settings, module)
            if root is None:
                raise ApiError(409, 'ALARM_ROOT_NOT_CONFIGURED', '선택한 모듈의 알람 경로를 먼저 등록하세요.')
            pm = 'alarm'
        profile = None if profile_version is None else self._profile(profile_version)
        context = digest({'settings': tag, 'module_id': module_id, 'source': source,
                          'root': root.model_dump(mode='json'), 'profile': profile})
        return pm, root.path_template, profile, context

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
                raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '찾은 파일 목록이 한도보다 큽니다.', details=budget_details('size_limit'),
                               retryable=True, action='날짜·모듈 범위를 좁혀 다시 조회하세요.')
            raise ApiError(503, 'ROOT_UNAVAILABLE', '로그 경로 조회를 완료할 수 없습니다.', retryable=True)
        data = result['data']
        if data.get('changed'):
            stale()
        return data

    async def check(self, module_id):
        _, template, _, context = self._input(module_id)
        result = await self.runner.run({'operation': 'check', 'template': template})
        if result.get('data', {}).get('changed'):
            stale()
        if self._input(module_id)[3] != context:
            stale()
        kind = result.get('error')
        state = {'denied': 'denied', 'missing': 'missing'}.get(kind, 'error' if kind else 'available')
        return AccessCheck(module_id=module_id, state=state,
                           checked_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                           message=None if state == 'available' else '로그 기준 경로의 위치와 접근 권한을 확인하세요.')

    async def infer(self, request):
        date_value(request.target_date)
        text = request.selected_path
        if '{' in text or '}' in text or re.search(r'(^|[\\/])\(?MOCK\)?([\\/]|$)', text, re.I):
            invalid('selected_path')
        validate_root(RootConfig(path_template=text + '/{날짜}'), 'selected_path')
        result = await self.runner.run({'operation': 'infer', 'selected_path': text, 'target_date': request.target_date})
        if result.get('error') == 'invalid':
            invalid('selected_path')
        return PathTemplateResult(**self._result(result))

    async def pm_candidates(self, request):
        """Names a module's lines carry, from a bounded head sample. Only a hint: the user confirms before PUT."""
        date_value(request.target_date)
        validate_root(RootConfig(path_template=request.path_template), 'path_template')
        # Before any profile is approved for a new module, the shipped profile's `[time][module]` header applies.
        profile = (json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')) if request.profile_version is None
                   else self._profile(request.profile_version))
        result = await self.runner.run({'template': request.path_template, 'target_date': request.target_date,
                                        'profile': profile}, worker=CANDIDATE_WORKER)
        return PmCandidateResult(**self._result(result))

    async def discover(self, request):
        if request.target_date is not None:
            date_value(request.target_date)
        text = request.selected_path
        if '{' in text or '}' in text or re.search(r'(^|[\\/])\(?MOCK\)?([\\/]|$)', text, re.I):
            invalid('selected_path')
        validate_root(RootConfig(path_template=text + '/{날짜}'), 'selected_path')
        result = await self.runner.run(request.model_dump(mode='json'), worker=DISCOVERY_WORKER, timeout=DISCOVERY_TIMEOUT_S)
        return ModuleDiscoveryResult(**self._result(result))

    async def listing(self, *, operation, module_id, limit, cursor=None, month=None, target_date=None, profile_version=None,
                      source='module'):
        date_value(month if operation == 'dates' else target_date, month=operation == 'dates')
        binding = digest({'operation': operation, 'module_id': module_id, 'month': month, 'target_date': target_date,
                          'profile_version': profile_version, 'source': source, 'limit': limit})
        sid = None
        offset = 0
        snapshot = None
        if cursor is not None:
            sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
        try:
            pm, template, profile, context = self._input(module_id, profile_version, source)
        except ApiError as error:
            if snapshot is not None and (error.status_code == 404 or error.code == 'ALARM_ROOT_NOT_CONFIGURED'):
                stale()
            raise
        if snapshot is not None and snapshot.context != context:
            stale()
        result = await self.runner.run({'operation': operation, 'template': template, 'pm': pm,
                                        'month': month, 'target_date': target_date, 'profile': profile},
                                       # -549: 달력 한 달은 날짜 30개를 확인해 Wi-Fi 공유에서 2~3초, 지연이 튀면 5초를 넘었다. 화면 요청 제한(10초) 안 여유
                                       timeout=8 if operation == 'dates' else None)
        data = self._result(result, cursor=cursor is not None)
        if cursor is not None:
            # It may have expired/been evicted while filesystem work was in flight.
            sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
        try:
            current = self._input(module_id, profile_version, source)[3]
        except ApiError as error:
            if error.status_code == 404 or error.code == 'ALARM_ROOT_NOT_CONFIGURED':
                stale()
            raise
        if current != context:
            stale()
        items = data['items']
        if operation == 'dates':
            with self.database.reader() as reader:
                analyzed = {row['target_date'] for row in reader.fetchall(
                    "SELECT DISTINCT target_date FROM analysis_job WHERE module_id=? AND status='completed' "
                    "AND json_extract(config_json,'$.mode')='full' AND target_date LIKE ?", (module_id, month + '%'))}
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
