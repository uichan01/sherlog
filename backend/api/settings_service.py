"""One app-owned coordinator for ETag checks, settings edits and job snapshots."""
import os
from pathlib import Path, PureWindowsPath
import threading
import uuid

from api.errors import ApiError
from api.models import ErrorDetail
from api.settings_models import RootConfig, Settings, initial_settings
from api.settings_store import SettingsStore, etag
from storage import Database

SUPPORTED_RULES = frozenset({'rules-demo-v1'})


def invalid(field: str):
    raise ApiError(422, 'VALIDATION_ERROR', '설정 값 또는 참조를 확인하세요.',
                   details=[ErrorDetail(field=field, reason='설정 형식과 등록된 항목을 확인하세요.')])


def clean_name(value: str):
    return bool(value.strip()) and value == value.strip() and not any(ord(c) < 32 for c in value)


def validate_root(root: RootConfig, field: str):
    text = root.path_template
    windows = PureWindowsPath(text)
    if (text.count('{날짜}') != 1 or '{' in text.replace('{날짜}', '') or '}' in text.replace('{날짜}', '')
            or any(ord(c) < 32 for c in text) or '\x7f' in text
            or text.startswith(('\\\\?', '\\\\.')) or '://' in text
            or not (windows.is_absolute() or (os.name != 'nt' and Path(text).is_absolute()))
            or '..' in windows.parts):
        invalid(field)
    # UNC server/share may not carry URI-style credentials; no network I/O here.
    if windows.drive.startswith('\\\\') and any(c in windows.drive for c in ('@', ':')):
        invalid(field)
    if windows.drive and not windows.drive.startswith('\\\\') and ':' in text[2:]:
        invalid(field)


def find_module(settings: Settings, module_id: str):
    module = next((m for m in settings.modules if m.module_id == module_id), None)
    if module is None:
        raise ApiError(404, 'RESOURCE_NOT_FOUND', '등록된 모듈을 찾을 수 없습니다.')
    return module


def module_alarm_root(settings: Settings, module):
    return module.alarm_root or settings.alarm_roots.get(module.equipment_id)


def module_scope(settings: Settings, module):
    """Roots and alias map of one module. Aliases belong to its equipment only; the alarm log is the module's own
    (-234), else its equipment's legacy one."""
    roots = {module.pm: module.root.model_dump(mode='json')}
    alarm = module_alarm_root(settings, module)
    if alarm is not None:
        roots['alarm'] = alarm.model_dump(mode='json')
    aliases = {alias: m.pm for m in settings.modules if m.equipment_id == module.equipment_id for alias in m.aliases}
    return roots, aliases


class SettingsService:
    def __init__(self, database: Database):
        self.database = database
        self.store = SettingsStore(database.path.parent)
        self.guard = threading.RLock()
        self.on_retention_change = None

    def initialize(self):
        with self.guard:
            if self.store.exists():
                settings = self.store.load()
                self._validate(settings)
            else:
                self.store.save(initial_settings(str(self.database.path.parent)))

    def get(self) -> tuple[Settings, str]:
        with self.guard:
            settings = self.store.load()
            try:
                self._validate(settings)
            except ApiError:
                raise ApiError(500, 'SETTINGS_INVALID', '저장된 설정의 값 또는 참조를 확인하세요.') from None
            return settings, etag(settings)

    def replace(self, settings: Settings, expected: str | None) -> tuple[Settings, str]:
        with self.guard:
            if expected is None:
                raise ApiError(428, 'IF_MATCH_REQUIRED', '최신 설정의 ETag가 필요합니다.')
            previous, current = self.get()
            if expected != current:
                raise ApiError(412, 'EDIT_CONFLICT', '설정이 변경되었습니다. 최신 설정을 다시 읽으세요.')
            known = {module.module_id: module.equipment_id for module in previous.modules}
            for module in settings.modules:
                if module.module_id is None:
                    module.module_id = uuid.uuid4().hex
                # Never adopt a client-made ID. Moving a module to another equipment would
                # silently re-attribute its alarm lines, so that is delete + register instead.
                elif known.get(module.module_id) != module.equipment_id:
                    invalid('modules')
            self._validate(settings, previous)
            self.store.save(settings)
            if settings.retention_count != previous.retention_count and self.on_retention_change is not None:
                self.on_retention_change()
            return settings.model_copy(deep=True), etag(settings)

    def capture(self, module_id: str) -> dict:
        """Copy the module/roots/policy fragment for a new JobConfig; never edit old jobs."""
        with self.guard:
            settings, _ = self.get()
            module = find_module(settings, module_id)
            roots, aliases = module_scope(settings, module)
            return {'equipment_id': module.equipment_id, 'pm': module.pm, 'roots': roots, 'pm_aliases': aliases,
                    'policy': settings.defaults.model_dump(mode='json')}

    def _validate(self, settings: Settings, previous: Settings | None = None):
        modules = settings.modules
        ids = [module.module_id for module in modules]
        if None in ids or len(ids) != len(set(ids)) or any(module.pm == 'alarm' for module in modules):
            invalid('modules')
        names = {}
        for module in modules:
            names.setdefault(module.equipment_id, []).extend([module.pm, *module.aliases])
        for equipment, used in names.items():
            # A PM or alias twice in one equipment is ambiguous; the same name in another equipment is not.
            if not clean_name(equipment) or len(used) != len(set(used)) or not all(map(clean_name, used)):
                invalid('modules')
        if previous is not None and previous.modules and not modules:
            raise ApiError(409, 'RESOURCE_IN_USE', '마지막 PM은 삭제할 수 없습니다.')
        if settings.default_module_id is not None and settings.default_module_id not in ids:
            invalid('default_module_id')
        if settings.defaults.rules_version not in SUPPORTED_RULES:
            invalid('defaults.rules_version')
        # Initial location is selected in bootstrap, before the DB is opened.
        # This API cannot move/rebind a running database, even if it is empty.
        try:
            directory = Path(settings.result_directory)
            matches = directory.is_absolute() and directory.resolve() == self.database.path.parent
        except (OSError, ValueError, RuntimeError):
            invalid('result_directory')
        if not matches:
            raise ApiError(409, 'RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION',
                           '실행 중에는 결과 폴더를 바꿀 수 없습니다. 결과 위치를 확인하세요.')
        for equipment, root in settings.alarm_roots.items():
            if equipment not in names:
                invalid('alarm_roots')
            validate_root(root, f'alarm_roots.{equipment}')
        with self.database.reader() as reader:
            for index, module in enumerate(modules):
                field = f'modules.{index}'
                validate_root(module.root, field + '.root')
                if module.alarm_root is not None:
                    validate_root(module.alarm_root, field + '.alarm_root')
                if len(module.default_baselines) != len(set(module.default_baselines)) or any(not b.strip() for b in module.default_baselines):
                    invalid(field + '.default_baselines')
                profile = module.default_profile_version
                if profile is not None:
                    found = reader.fetchone('SELECT profile_json FROM parsing_profile WHERE profile_version=?', (profile,), json_columns={'profile_json': dict})
                    if found is None or found['profile_json'].get('status') != 'approved':
                        raise ApiError(409, 'PROFILE_NOT_APPROVED', '승인된 기본 프로파일을 선택하세요.',
                                       details=[ErrorDetail(field=field + '.default_profile_version', reason='등록된 승인 버전을 선택하세요.')])
                for baseline in module.default_baselines:
                    found = reader.fetchone('SELECT module_id,profile_version FROM normal_baseline WHERE baseline_id=?', (baseline,))
                    if found is None or found['module_id'] != module.module_id or found['profile_version'] != profile:
                        raise ApiError(409, 'BASELINE_SCOPE_MISMATCH', '기본 정상 기준의 모듈과 프로파일을 확인하세요.',
                                       details=[ErrorDetail(field=field + '.default_baselines', reason='같은 모듈·프로파일의 기준을 선택하세요.')])
