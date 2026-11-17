"""One writer thread, thread-owned read snapshots and versioned shipped DDL."""
import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import stat
import threading
import time
from typing import Callable, Literal, TypeVar

from storage.codec import row_to_dict
from storage.errors import StorageError, translate_error
from storage.ownership import OwnerLock, ensure_single_file, local_directory

SCHEMA = Path(__file__).with_name('schema.sql')
SCHEMA_VERSION = 3
WRITER_CACHE_KIB = 64 * 1024
# -561: new result DBs index only rows that have an execution (event inserts skip the index). DBs made
# before keep the full index and stay valid at the same version: the app never rewrites existing data.
PARTIAL_EXECUTION_INDEX = 'CREATE INDEX ix_parsed_event_3 ON parsed_event (job_id, execution_id, ts) WHERE execution_id IS NOT NULL;'
FULL_EXECUTION_INDEX = 'CREATE INDEX ix_parsed_event_3 ON parsed_event (job_id, execution_id, ts);'
T = TypeVar('T')


@dataclass(frozen=True)
class DatabaseSettings:
    result_directory: Path
    synchronous: Literal['FULL', 'NORMAL'] = 'FULL'

    def __post_init__(self):
        if self.synchronous not in ('FULL', 'NORMAL'):
            raise ValueError('SQLite synchronous must be FULL or NORMAL.')


def _repository_authorizer(action, first, second, database, trigger):
    # Repositories cannot commit half a unit, disable constraints, attach another
    # DB, or change the schema. Trigger DML remains under the same transaction.
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_INSERT,
               sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_FUNCTION,
               sqlite3.SQLITE_RECURSIVE}
    if action == sqlite3.SQLITE_PRAGMA:
        safe = {'table_info', 'table_xinfo', 'foreign_key_list', 'index_list', 'index_info', 'foreign_key_check'}
        settings = {'foreign_keys', 'busy_timeout', 'journal_mode', 'synchronous', 'user_version', 'query_only'}
        return sqlite3.SQLITE_OK if first in safe or (first in settings and second is None) else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


class UnitOfWork:
    """No connection/cursor escapes its owner thread or transaction lifetime."""
    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection
        self._thread = threading.get_ident()
        self._active = True
        self._error = None
        self._deadline = None

    @contextmanager
    def query_budget(self, seconds):
        """A read snapshot can bound SQLite VM work and Python hydration together."""
        self._check()
        if self._deadline is not None:
            raise StorageError('DB_OPERATION_NOT_ALLOWED')
        self._deadline = time.monotonic() + seconds
        self._connection.set_progress_handler(lambda: int(time.monotonic() >= self._deadline), 1000)
        try:
            yield
            self._check()
        finally:
            self._connection.set_progress_handler(None, 0)
            self._deadline = None

    def _check(self):
        if not self._active or threading.get_ident() != self._thread:
            raise StorageError('DB_OPERATION_NOT_ALLOWED')
        if self._error is not None:
            raise self._error
        if self._deadline is not None and time.monotonic() >= self._deadline:
            raise StorageError('DB_QUERY_TIMEOUT')

    def _run(self, sql, parameters, fetch=None, many=False, json_columns=None):
        self._check()
        cursor = None
        try:
            cursor = self._connection.executemany(sql, parameters) if many else self._connection.execute(sql, parameters)
            if fetch == 'one':
                return row_to_dict(cursor.fetchone(), json_columns)
            if fetch == 'all':
                return [row_to_dict(row, json_columns) for row in cursor.fetchall()]
            if fetch == 'scalar':
                row = cursor.fetchone()
                return None if row is None else row[0]
            return cursor.rowcount
        except sqlite3.Error as error:
            self._fail(error)
        except StorageError as error:
            self._error = error
            raise
        finally:
            if cursor is not None:
                cursor.close()

    def _fail(self, error):
        self._error = (StorageError('DB_QUERY_TIMEOUT')
                       if (getattr(error, 'sqlite_errorcode', 0) & 0xff) == sqlite3.SQLITE_INTERRUPT
                       and self._deadline is not None else translate_error(error))
        raise self._error from None

    def iterate(self, sql: str, parameters=()):
        """Rows one at a time inside this unit; a caller that stops early never hydrates the rest (-300)."""
        self._check()
        cursor = None
        try:
            cursor = self._connection.execute(sql, parameters)
            yield from cursor
        except sqlite3.Error as error:
            self._fail(error)
        finally:
            if cursor is not None:
                cursor.close()

    def execute(self, sql: str, parameters=()) -> int:
        return self._run(sql, parameters)

    def executemany(self, sql: str, parameters) -> int:
        return self._run(sql, parameters, many=True)

    def fetchone(self, sql: str, parameters=(), *, json_columns=None) -> dict | None:
        return self._run(sql, parameters, fetch='one', json_columns=json_columns)

    def fetchall(self, sql: str, parameters=(), *, json_columns=None) -> list[dict]:
        return self._run(sql, parameters, fetch='all', json_columns=json_columns)

    def scalar(self, sql: str, parameters=()):
        return self._run(sql, parameters, fetch='scalar')


class Database:
    def __init__(self, settings: DatabaseSettings):
        self.settings = settings
        self.path: Path | None = None
        self._owner = None
        self._executor = None
        self._connection = None
        self._writer_thread = None
        self._condition = threading.Condition()
        self._readers: dict[int, int] = {}
        self._job_leases: dict[str, set] = {}
        self._state = 'new'

    def is_ready(self) -> bool:
        with self._condition:
            return self._state == 'open'

    def open(self):
        with self._condition:
            if self._state != 'new':
                raise StorageError('DB_OPERATION_NOT_ALLOWED')
            self._state = 'opening'
        try:
            directory = local_directory(self.settings.result_directory)
            directory.mkdir(parents=True, exist_ok=True)
            self.path = directory / 'sherlog.db'
            ensure_single_file(self.path)
            self._owner = OwnerLock(directory / 'sherlog.db.lock')
            self._owner.acquire()
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='sherlog-sqlite-writer')
            self._executor.submit(self._initialize).result()
            with self._condition:
                self._state = 'open'
            return self
        except BaseException as error:
            try:
                if self._executor is not None:
                    try:
                        self._executor.submit(self._finish_writer).result()
                    finally:
                        self._executor.shutdown(wait=True)
            finally:
                if self._owner is not None:
                    self._owner.release()
                with self._condition:
                    self._state = 'closed'
                    self._condition.notify_all()
            if isinstance(error, (sqlite3.Error, OSError)):
                raise translate_error(error) from None
            raise

    def _connect(self, readonly=False, check_wal=True):
        connection = sqlite3.connect(self.path.as_uri() + ('?mode=ro' if readonly else '?mode=rw'),
                                     uri=True, isolation_level=None, cached_statements=0, timeout=5)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA busy_timeout=5000')
            connection.execute('PRAGMA synchronous=' + self.settings.synchronous)
            if connection.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
                raise StorageError('DB_UNSUPPORTED_SQLITE')
            if not readonly:
                # -553: the day's event inserts and execution_id fill touch time-ordered index pages all
                # over the file; the 2 MiB default cache re-reads them. Only the single writer gets 64 MiB.
                connection.execute(f'PRAGMA cache_size=-{WRITER_CACHE_KIB}')
            if readonly:
                connection.execute('PRAGMA query_only=ON')
                if check_wal and connection.execute('PRAGMA journal_mode').fetchone()[0] != 'wal':
                    raise StorageError('DB_NOT_READY')
            return connection
        except BaseException:
            connection.close()
            raise

    @staticmethod
    def _signature(connection):
        return [tuple(row) for row in connection.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name")]

    def _initialize(self):
        self._writer_thread = threading.get_ident()
        if sqlite3.sqlite_version_info < (3, 38, 0):
            raise StorageError('DB_UNSUPPORTED_SQLITE')
        created = False
        try:
            with self.path.open('xb'):
                created = True
        except FileExistsError:
            ensure_single_file(self.path)
            if not self.path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
                raise StorageError('DB_READ_ONLY')
        sql = SCHEMA.read_text(encoding='utf-8')
        if not created:
            # Probe an existing DB read-only before opening any writable handle.
            with closing(self._connect(readonly=True, check_wal=False)) as probe:
                self.verify_existing(probe, sql)
        connection = self._connection = self._connect()
        if connection.execute("SELECT json_valid('{}')").fetchone()[0] != 1:
            raise StorageError('DB_UNSUPPORTED_SQLITE')
        if created:
            if connection.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
                raise StorageError('DB_NOT_READY')
            # Stamp only a newly created DB, inside the DDL's own transaction.
            head, tail = sql.rsplit('COMMIT;', 1)
            try:
                connection.executescript(head + f'PRAGMA user_version={SCHEMA_VERSION};\nCOMMIT;' + tail)
            except BaseException:
                connection.rollback()
                raise
            self._verify(connection, sql)
        # Existing results were fully checked by the read-only probe while the
        # owner lock is held, before any writable handle or repository access.
        # Do not scan all stored foreign-key references a second time here.
        if connection.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
            raise StorageError('DB_NOT_READY')
        # Connection-local guards disappear at close; shipped main DDL/version
        # stay unchanged. Even a future purge using generic SQL honors leases.
        def leased(job_id):
            with self._condition:
                return int(bool(self._job_leases.get(job_id)))
        connection.create_function('sherlog_job_leased', 1, leased)
        for table in ('analysis_job', 'log_file', 'parsed_event', 'execution'):
            for action in ('INSERT','UPDATE','DELETE'):
                condition = ("sherlog_job_leased(NEW.job_id)" if action=='INSERT' else
                    "sherlog_job_leased(OLD.job_id) OR sherlog_job_leased(NEW.job_id)" if action=='UPDATE' else
                    "sherlog_job_leased(OLD.job_id)")
                connection.execute(f'''CREATE TEMP TRIGGER sherlog_export_{table}_{action}
                    BEFORE {action} ON main.{table} WHEN {condition}
                    BEGIN SELECT RAISE(ABORT,'sherlog_export_in_use'); END''')

    @contextmanager
    def job_lease(self, job_id, *, timeout=5):
        """Serialize acquisition with deletes; hold no read connection or writer."""
        token = object()
        cancelled = False
        future = None
        def acquire(unit):
            with self._condition:
                if not cancelled:
                    self._job_leases.setdefault(job_id, set()).add(token)
        try:
            future = self._submit(lambda: self._transaction(acquire))
            try:
                future.result(timeout=timeout)
            except FutureTimeout:
                raise StorageError('DB_BUSY') from None
            yield
        finally:
            if future is not None:
                future.cancel()
            with self._condition:
                cancelled = True
                tokens = self._job_leases.get(job_id)
                if tokens is not None:
                    tokens.discard(token)
                    if not tokens:
                        del self._job_leases[job_id]

    @classmethod
    def verify_existing(cls, connection, sql=None):
        """Read-only compatibility check shared by startup and offline snapshots."""
        if connection.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
            raise StorageError('DB_UNSUPPORTED_VERSION')
        cls._verify(connection, SCHEMA.read_text(encoding='utf-8') if sql is None else sql)

    @classmethod
    def _verify(cls, connection, sql):
        actual = cls._signature(connection)
        # Either form of the per-execution index is the shipped schema (-561); nothing else may differ.
        for text in dict.fromkeys((sql, sql.replace(PARTIAL_EXECUTION_INDEX, FULL_EXECUTION_INDEX),
                                   sql.replace(FULL_EXECUTION_INDEX, PARTIAL_EXECUTION_INDEX))):
            with closing(sqlite3.connect(':memory:', isolation_level=None)) as expected:
                expected.executescript(text)
                if actual == cls._signature(expected):
                    break
        else:
            raise StorageError('DB_SCHEMA_MISMATCH')
        if connection.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise StorageError('DB_CORRUPT')

    def _submit(self, action):
        if threading.get_ident() == self._writer_thread:
            raise StorageError('DB_OPERATION_NOT_ALLOWED')
        with self._condition:
            if self._state != 'open':
                raise StorageError('DB_NOT_READY')
            return self._executor.submit(action)

    def _transaction(self, operation):
        connection = self._connection
        unit = UnitOfWork(connection)
        try:
            connection.execute('BEGIN IMMEDIATE')
            connection.set_authorizer(_repository_authorizer)
            result = operation(unit)
            if unit._error is not None:
                raise unit._error
            connection.set_authorizer(None)
            connection.commit()
            return result
        except BaseException as error:
            connection.set_authorizer(None)
            try:
                connection.rollback()
            except sqlite3.Error:
                with self._condition:
                    self._state = 'failed'
                raise StorageError('DB_NOT_READY') from None
            if isinstance(error, sqlite3.Error):
                raise translate_error(error) from None
            raise
        finally:
            unit._active = False

    def write(self, operation: Callable[[UnitOfWork], T]) -> T:
        return self._submit(lambda: self._transaction(operation)).result()

    async def awrite(self, operation: Callable[[UnitOfWork], T]) -> T:
        # Cancelling the await cannot undo a transaction already executing.
        return await asyncio.wrap_future(self._submit(lambda: self._transaction(operation)))

    @contextmanager
    def reader(self):
        ident = threading.get_ident()
        with self._condition:
            if self._state != 'open':
                raise StorageError('DB_NOT_READY')
            self._readers[ident] = self._readers.get(ident, 0) + 1
        connection = unit = None
        try:
            connection = self._connect(readonly=True)
            connection.execute('BEGIN')
            connection.set_authorizer(_repository_authorizer)
            unit = UnitOfWork(connection)
            yield unit
        except (sqlite3.Error, OSError) as error:
            raise translate_error(error) from None
        finally:
            try:
                if unit is not None:
                    unit._active = False
                if connection is not None:
                    connection.set_authorizer(None)
                    try:
                        connection.rollback()
                    finally:
                        connection.close()
            finally:
                with self._condition:
                    self._readers[ident] -= 1
                    if not self._readers[ident]:
                        del self._readers[ident]
                    self._condition.notify_all()

    def checkpoint(self):
        def checkpoint():
            try:
                return tuple(self._connection.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone())
            except sqlite3.Error as error:
                raise translate_error(error) from None
        return self._submit(checkpoint).result()

    def _finish_writer(self):
        if self._connection is not None:
            try:
                self._connection.execute('PRAGMA wal_checkpoint(PASSIVE)')
            except sqlite3.Error:
                # Failed startup/IO can prevent a checkpoint; never delete WAL.
                pass
            finally:
                self._connection.close()
                self._connection = None

    def close(self):
        ident = threading.get_ident()
        with self._condition:
            if self._state in ('new', 'closed'):
                return
            if self._state == 'opening' or ident == self._writer_thread or ident in self._readers:
                raise StorageError('DB_OPERATION_NOT_ALLOWED')
            if self._state == 'closing':
                self._condition.wait_for(lambda: self._state == 'closed')
                return
            self._state = 'closing'
            self._condition.wait_for(lambda: not self._readers)
        try:
            try:
                self._executor.submit(self._finish_writer).result()
            finally:
                self._executor.shutdown(wait=True)
        finally:
            self._owner.release()
            with self._condition:
                self._state = 'closed'
                self._condition.notify_all()

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()
