import errno
import sqlite3


ERRORS = {
    'DB_PATH_NOT_LOCAL': (422, '결과 DB는 로컬 고정 디스크의 절대 경로에 저장해야 합니다.', False),
    'DB_IN_USE': (409, '다른 앱이 같은 결과 DB를 사용하고 있습니다.', False),
    'DB_NOT_READY': (503, '결과 DB가 준비되지 않았습니다.', True),
    'DB_UNSUPPORTED_VERSION': (503, '지원하지 않는 결과 DB 버전입니다. 마이그레이션이 필요합니다.', False),
    'DB_SCHEMA_MISMATCH': (503, '결과 DB 구조가 현재 버전과 일치하지 않습니다.', False),
    'DB_UNSUPPORTED_SQLITE': (503, '필요한 SQLite 버전 또는 JSON 기능을 사용할 수 없습니다.', False),
    'DB_BUSY': (503, '결과 DB가 사용 중입니다. 잠시 후 다시 시도하세요.', True),
    'DB_READ_ONLY': (503, '결과 DB에 쓸 수 없습니다.', False),
    'DB_ACCESS_DENIED': (503, '결과 DB 경로에 접근할 수 없습니다.', False),
    'DB_DISK_FULL': (503, '결과 DB를 저장할 공간이 부족합니다.', False),
    'DB_CORRUPT': (503, '결과 DB의 무결성을 확인할 수 없습니다.', False),
    'DB_IO_ERROR': (503, '결과 DB 입출력에 실패했습니다.', True),
    'DB_CONSTRAINT': (409, '저장할 값 또는 참조가 DB 제약과 일치하지 않습니다.', False),
    'DB_OPERATION_NOT_ALLOWED': (500, '허용하지 않는 DB 작업입니다.', False),
    'DB_INVALID_JSON': (422, '저장된 JSON 또는 저장할 JSON 형식이 올바르지 않습니다.', False),
    'DB_QUERY_ERROR': (500, '결과 DB 작업을 처리할 수 없습니다.', False),
    'DB_QUERY_TIMEOUT': (503, '결과 조회 제한 시간을 초과했습니다.', True),
    'DB_JOB_IN_USE': (409, 'CSV 내보내기 중인 작업의 근거는 변경하거나 삭제할 수 없습니다.', True),
}


class StorageError(Exception):
    def __init__(self, code: str):
        self.code = code
        self.status_code, self.message, self.retryable = ERRORS[code]
        super().__init__(self.message)


def translate_error(error: Exception) -> StorageError:
    """Never return SQL, bound values, paths or SQLite's raw error message."""
    if isinstance(error, OSError):
        if error.errno == errno.ENOSPC:
            return StorageError('DB_DISK_FULL')
        if error.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            return StorageError('DB_ACCESS_DENIED')
        return StorageError('DB_IO_ERROR')
    primary = getattr(error, 'sqlite_errorcode', 0) & 0xff
    if primary == sqlite3.SQLITE_CONSTRAINT and str(error) == 'sherlog_export_in_use':
        return StorageError('DB_JOB_IN_USE')
    code = {
        sqlite3.SQLITE_BUSY: 'DB_BUSY', sqlite3.SQLITE_LOCKED: 'DB_BUSY',
        sqlite3.SQLITE_READONLY: 'DB_READ_ONLY', sqlite3.SQLITE_FULL: 'DB_DISK_FULL',
        sqlite3.SQLITE_PERM: 'DB_ACCESS_DENIED', sqlite3.SQLITE_CANTOPEN: 'DB_ACCESS_DENIED',
        sqlite3.SQLITE_CORRUPT: 'DB_CORRUPT', sqlite3.SQLITE_NOTADB: 'DB_CORRUPT',
        sqlite3.SQLITE_IOERR: 'DB_IO_ERROR', sqlite3.SQLITE_CONSTRAINT: 'DB_CONSTRAINT',
        sqlite3.SQLITE_AUTH: 'DB_OPERATION_NOT_ALLOWED',
    }.get(primary, 'DB_QUERY_ERROR')
    return StorageError(code)
