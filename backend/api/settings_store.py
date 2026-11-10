"""UTF-8 settings, fsync before atomic replacement, no fallback over corruption."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from pydantic import ValidationError

from api.errors import ApiError
from api.settings_models import Settings
from storage.ownership import ensure_single_file
from storage import StorageError


def encoded(settings: Settings) -> bytes:
    return json.dumps(settings.model_dump(mode='json'), ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(',', ':')).encode('utf-8')


def etag(settings: Settings) -> str:
    return '"' + sha256(encoded(settings)).hexdigest() + '"'


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate key.')
        result[key] = value
    return result


class SettingsStore:
    def __init__(self, directory: Path):
        self.path = directory / 'sherlog-settings.json'

    def exists(self):
        # A dangling symlink is still an existing file to reject, not initialize.
        return self.path.exists() or self.path.is_symlink()

    def load(self) -> Settings:
        try:
            ensure_single_file(self.path)
            data = json.loads(self.path.read_bytes(), object_pairs_hook=unique_object)
            return Settings.model_validate(data)
        except (ValueError, TypeError, RecursionError, ValidationError, StorageError):
            raise ApiError(500, 'SETTINGS_INVALID', '저장된 설정이 올바르지 않습니다. 기존 파일을 확인하세요.') from None
        except OSError:
            raise ApiError(500, 'SETTINGS_UNAVAILABLE', '설정 파일을 읽을 수 없습니다.') from None

    def save(self, settings: Settings):
        temporary = None
        try:
            ensure_single_file(self.path)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix='.sherlog-settings-',
                                             suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(encoded(settings))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            # Replacement is the publication point. Do not report a failed edit
            # after it: directory fsync is best effort on supported platforms.
            if os.name != 'nt':
                try:
                    descriptor = os.open(self.path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
                    try:
                        os.fsync(descriptor)
                    finally:
                        os.close(descriptor)
                except OSError:
                    pass
        except (OSError, StorageError):
            raise ApiError(500, 'SETTINGS_WRITE_FAILED', '설정을 저장할 수 없습니다. 권한과 저장 공간을 확인하세요.') from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
