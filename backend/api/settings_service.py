"""One app-owned coordinator for ETag checks, settings edits and job snapshots."""
import os
from pathlib import Path, PureWindowsPath
import threading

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
            or '..' in windows.parts or not root.masking_scope.strip()):
        invalid(field)
    # UNC server/share may not carry URI-style credentials; no network I/O here.
    if windows.drive.startswith('\\\\') and any(c in windows.drive for c in ('@', ':')):
        invalid(field)
    if windows.drive and not windows.drive.startswith('\\\\') and ':' in text[2:]:
        invalid(field)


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
            self._validate(settings, previous)
            self.store.save(settings)
            if settings.retention_count != previous.retention_count and self.on_retention_change is not None:
                self.on_retention_change()
            return settings.model_copy(deep=True), etag(settings)

    def capture(self, pm: str) -> dict:
        """Copy the roots/policy fragment for a new JobConfig; never edit old jobs."""
        with self.guard:
            settings, _ = self.get()
            module = next((m for m in settings.modules if m.pm == pm), None)
            if module is None:
                invalid('pm')
            roots = {pm: module.root.model_dump(mode='json')}
            if settings.alarm_root is not None:
                roots['alarm'] = settings.alarm_root.model_dump(mode='json')
            return {'roots': roots, 'pm_aliases': dict(settings.pm_aliases),
                    'policy': settings.defaults.model_dump(mode='json')}

    def _validate(self, settings: Settings, previous: Settings | None = None):
        modules = settings.modules
        names = [module.pm for module in modules]
        if len(names) != len(set(names)) or any(not clean_name(n) or n == 'alarm' for n in names):
            invalid('modules')
        if previous is not None and previous.modules and not modules:
            raise ApiError(409, 'RESOURCE_IN_USE', '마지막 PM은 삭제할 수 없습니다.')
        if settings.default_pm is not None and settings.default_pm not in names:
            invalid('default_pm')
        for alias, target in settings.pm_aliases.items():
            if not clean_name(alias) or target not in names or (alias in names and alias != target):
                invalid('pm_aliases')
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
        if settings.alarm_root is not None:
            validate_root(settings.alarm_root, 'alarm_root')
        with self.database.reader() as reader:
            for index, module in enumerate(modules):
                field = f'modules.{index}'
                validate_root(module.root, field + '.root')
                if len(module.default_baselines) != len(set(module.default_baselines)) or any(not b.strip() for b in module.default_baselines):
                    invalid(field + '.default_baselines')
                profile = module.default_profile_version
                if profile is not None:
                    found = reader.fetchone('SELECT profile_json FROM parsing_profile WHERE profile_version=?', (profile,), json_columns={'profile_json': dict})
                    if found is None or found['profile_json'].get('status') != 'approved':
                        raise ApiError(409, 'PROFILE_NOT_APPROVED', '승인된 기본 프로파일을 선택하세요.',
                                       details=[ErrorDetail(field=field + '.default_profile_version', reason='등록된 승인 버전을 선택하세요.')])
                for baseline in module.default_baselines:
                    found = reader.fetchone('SELECT pm,profile_version FROM normal_baseline WHERE baseline_id=?', (baseline,))
                    if found is None or found['pm'] != module.pm or found['profile_version'] != profile:
                        raise ApiError(409, 'BASELINE_SCOPE_MISMATCH', '기본 정상 기준의 PM과 프로파일을 확인하세요.',
                                       details=[ErrorDetail(field=field + '.default_baselines', reason='같은 PM·프로파일의 기준을 선택하세요.')])
