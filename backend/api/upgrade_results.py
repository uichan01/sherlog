"""Explicit, backed-up v2 -> v3 upgrade. Close SHERLOG and external DB tools first.

python -m api.upgrade_results SOURCE_RESULTS NEW_BACKUP_DIRECTORY
The app itself never upgrades an existing database on startup.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from api.errors import ApiError
from api.result_snapshot import SnapshotError, _check, _readonly, _snapshot_locked, verify_snapshot
from storage import Database, StorageError
from storage.errors import translate_error
from storage.ownership import OwnerLock, local_directory

MIGRATION = Path(__file__).parents[1] / 'storage/migrations/2_to_3.sql'


def _statements(sql):
    statement = ''
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            yield statement
            statement = ''
    if statement.strip():
        raise ValueError('Incomplete migration')


def _apply(connection):
    connection.execute('PRAGMA foreign_keys=ON')
    connection.execute('PRAGMA synchronous=FULL')
    connection.execute('PRAGMA busy_timeout=5000')
    connection.execute('BEGIN IMMEDIATE')
    try:
        if connection.execute('PRAGMA user_version').fetchone()[0] != 2:
            raise StorageError('DB_UNSUPPORTED_VERSION')
        _check(connection)  # Validate all legacy DDL/FKs again inside the write lock.
        for statement in _statements(MIGRATION.read_text(encoding='utf-8')):
            connection.execute(statement)
        connection.execute('PRAGMA user_version=3')
        Database.verify_existing(connection)
        if connection.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise StorageError('DB_CORRUPT')
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def upgrade(source, backup, *, timeout=60):
    source = local_directory(source)
    owner = OwnerLock(source / 'sherlog.db.lock')
    owner.acquire()
    try:
        with closing(_readonly(source / 'sherlog.db')) as original:
            if original.execute('PRAGMA user_version').fetchone()[0] != 2:
                raise StorageError('DB_UNSUPPORTED_VERSION')
            _check(original)
        # Keep the owner lock continuously from the first probe through commit.
        manifest = _snapshot_locked(source, backup, timeout=timeout)
        verify_snapshot(backup)
        with closing(sqlite3.connect((source / 'sherlog.db').as_uri() + '?mode=rw',
                                    uri=True, isolation_level=None, timeout=5)) as connection:
            _apply(connection)
        return {'from_version': manifest['schema_version'], 'schema_version': 3}
    finally:
        owner.release()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('backup', type=Path)
    args = parser.parse_args(argv)
    try:
        print(json.dumps({'ok': True, **upgrade(args.source, args.backup)}))
        return 0
    except (StorageError, ApiError, SnapshotError, OSError, sqlite3.Error) as error:
        code = error.code if isinstance(error, (StorageError, ApiError, SnapshotError)) else translate_error(error).code
        print(json.dumps({'ok': False, 'code': code}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
