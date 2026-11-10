"""Explicit offline DB/settings snapshots; never migrate or replace source data.

Run with the app closed: python -m api.result_snapshot create SOURCE NEW_BACKUP
Verify before restoring both files at their original absolute path: ... verify BACKUP
"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from api.errors import ApiError
from api.settings_store import SettingsStore
from storage import Database, StorageError
from storage.database import SCHEMA_VERSION
from storage.errors import translate_error
from storage.ownership import OwnerLock, ensure_single_file, local_directory

FILES = ('sherlog.db', 'sherlog-settings.json')
MANIFEST = 'snapshot.json'


class SnapshotError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _readonly(path):
    ensure_single_file(path)
    if not path.is_file():
        raise SnapshotError('SNAPSHOT_MISSING_FILE')
    return sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, isolation_level=None, timeout=5)


def _check(connection):
    version = connection.execute('PRAGMA user_version').fetchone()[0]
    if version == 2:
        legacy = Path(__file__).parents[1] / 'storage/migrations/schema_v2.sql'
        Database._verify(connection, legacy.read_text(encoding='utf-8'))
    else:
        Database.verify_existing(connection)
    if connection.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
        raise StorageError('DB_CORRUPT')


def _fingerprint(path):
    ensure_single_file(path)
    digest = sha256()
    size = 0
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return {'sha256': digest.hexdigest(), 'size_bytes': size}


def _write_new(path, data):
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def create_snapshot(source, destination, *, timeout=60):
    """An incomplete new directory has no manifest and is never a valid backup."""
    source = local_directory(source)
    owner = OwnerLock(source / 'sherlog.db.lock')
    owner.acquire()
    try:
        return _snapshot_locked(source, destination, timeout=timeout)
    finally:
        owner.release()


def _snapshot_locked(source, destination, *, timeout=60):
    """Caller holds the source OS owner lock for the entire operation."""
    source, destination = local_directory(source), local_directory(destination)
    if source == destination or source in destination.parents or destination in source.parents:
        raise SnapshotError('SNAPSHOT_PATH_OVERLAP')
    if destination.exists():
        raise SnapshotError('SNAPSHOT_DESTINATION_EXISTS')
    for name in FILES:
        ensure_single_file(source / name)
        if not (source / name).is_file():
            raise SnapshotError('SNAPSHOT_MISSING_FILE')
    with closing(_readonly(source / FILES[0])) as original:
        _check(original)
        SettingsStore(source).load()
        settings = (source / FILES[1]).read_bytes()
        destination.mkdir()  # exclusive; never reuse or overwrite a prior backup
        started = time.monotonic()
        def progress(*_):
            if time.monotonic() - started > timeout:
                raise SnapshotError('SNAPSHOT_TIMEOUT')
        with closing(sqlite3.connect(destination / FILES[0])) as copy:
            original.backup(copy, pages=128, progress=progress)
            # The backup is a standalone DB, including committed WAL pages.
            copy.execute('PRAGMA journal_mode=DELETE')
            _check(copy)
        with (destination / FILES[0]).open('r+b') as stream:
            os.fsync(stream.fileno())
        _write_new(destination / FILES[1], settings)
        manifest = {'format_version': 1, 'schema_version': original.execute('PRAGMA user_version').fetchone()[0],
                    'files': {name: _fingerprint(destination / name) for name in FILES}}
        # Publish completion only after the temporary manifest is fsynced.
        # A failure even after its full write must not look like a backup.
        temporary = destination / (MANIFEST + '.tmp')
        _write_new(temporary, json.dumps(manifest, sort_keys=True).encode('utf-8'))
        os.replace(temporary, destination / MANIFEST)
        return manifest


def verify_snapshot(directory):
    directory = local_directory(directory)
    ensure_single_file(directory / MANIFEST)
    try:
        manifest = json.loads((directory / MANIFEST).read_bytes())
        if (set(manifest) != {'format_version', 'schema_version', 'files'}
                or type(manifest['format_version']) is not int or manifest['format_version'] != 1
                or type(manifest['schema_version']) is not int or manifest['schema_version'] not in (2, SCHEMA_VERSION)
                or set(manifest['files']) != set(FILES)):
            raise SnapshotError('SNAPSHOT_INVALID')
        # Check manifest bytes before opening SQLite; no WAL/SHM needed in a snapshot.
        if any((directory / (FILES[0] + suffix)).exists() for suffix in ('-wal', '-shm')):
            raise SnapshotError('SNAPSHOT_INVALID')
        if any(_fingerprint(directory / name) != manifest['files'][name] for name in FILES):
            raise SnapshotError('SNAPSHOT_INVALID')
        with closing(_readonly(directory / FILES[0])) as connection:
            _check(connection)
            if connection.execute('PRAGMA user_version').fetchone()[0] != manifest['schema_version']:
                raise SnapshotError('SNAPSHOT_INVALID')
        SettingsStore(directory).load()
        return manifest
    except (ValueError, TypeError, KeyError, OSError):
        raise SnapshotError('SNAPSHOT_INVALID') from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('create', 'verify'))
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path, nargs='?')
    args = parser.parse_args(argv)
    if (args.action == 'create') != (args.destination is not None):
        parser.error('create requires a new destination; verify accepts only the snapshot directory')
    try:
        result = (create_snapshot(args.source, args.destination) if args.action == 'create'
                  else verify_snapshot(args.source))
        print(json.dumps({'ok': True, **result}, sort_keys=True))
        return 0
    except (StorageError, ApiError, SnapshotError, OSError, sqlite3.Error) as error:
        code = (error.code if isinstance(error, (StorageError, ApiError, SnapshotError))
                else translate_error(error).code)
        print(json.dumps({'ok': False, 'code': code}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
