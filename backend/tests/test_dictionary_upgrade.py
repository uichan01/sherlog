"""Explicit upgrade preserves every pre-existing result and leaves a v2 backup."""
from contextlib import closing
import json
import sqlite3

import pytest

from api import result_snapshot as snapshots
from api import upgrade_results as upgrades
from storage import Database, DatabaseSettings, StorageError
from test_result_preservation import populate, public_results, rows, session


@pytest.fixture
def legacy(tmp_path):
    source = tmp_path / 'results'
    day = tmp_path / 'logs' / '20261006'; day.mkdir(parents=True)
    (day / 'sequence.log').write_text('synthetic original source\n' * 3, encoding='utf-8')
    with session(source) as (client, runtime):
        baseline = populate(client, runtime, day)
        before = rows(runtime)
        before.pop('error_dictionary')
        api = public_results(client, baseline)
    # Build only this temporary legacy fixture; never downgrade a user database.
    with closing(sqlite3.connect(source / 'sherlog.db', isolation_level=None)) as connection:
        connection.execute('DROP TABLE error_dictionary')
        connection.execute('PRAGMA user_version=2')
    return source, before, api, baseline


def test_backed_up_upgrade_preserves_all_old_rows_apis_settings_and_rollback_path(legacy, tmp_path):
    source, before, api, baseline = legacy
    settings = (source / 'sherlog-settings.json').read_bytes()
    with pytest.raises(StorageError, match='지원'):
        with Database(DatabaseSettings(source)):
            pass
    backup = tmp_path / 'before-upgrade'
    assert upgrades.upgrade(source, backup) == {'from_version': 2, 'schema_version': 3}
    assert snapshots.verify_snapshot(backup)['schema_version'] == 2
    with closing(sqlite3.connect(backup / 'sherlog.db')) as old:
        assert old.execute('PRAGMA user_version').fetchone()[0] == 2
        assert not old.execute("SELECT name FROM sqlite_schema WHERE name='error_dictionary'").fetchall()
    with session(source) as (client, runtime):
        after = rows(runtime)
        assert after.pop('error_dictionary') == []
        assert after == before
        assert public_results(client, baseline) == api
        assert client.get('/api/error-dictionaries').json()['items'] == []
    assert (source / 'sherlog-settings.json').read_bytes() == settings
    assert (backup / 'sherlog-settings.json').read_bytes() == settings
    with pytest.raises(StorageError):
        upgrades.upgrade(source, tmp_path / 'second-upgrade')
    assert not (tmp_path / 'second-upgrade').exists()


def test_failure_after_new_ddl_rolls_back_version_and_rows_and_keeps_verified_backup(legacy, tmp_path, monkeypatch):
    source, before, _, _ = legacy
    bad = tmp_path / 'bad.sql'
    bad.write_text(upgrades.MIGRATION.read_text(encoding='utf-8') + '\nSELECT nonexistent_synthetic_function();\n', encoding='utf-8')
    monkeypatch.setattr(upgrades, 'MIGRATION', bad)
    with pytest.raises(sqlite3.Error):
        upgrades.upgrade(source, tmp_path / 'failed-upgrade-backup')
    assert snapshots.verify_snapshot(tmp_path / 'failed-upgrade-backup')['schema_version'] == 2
    with closing(sqlite3.connect(source / 'sherlog.db')) as connection:
        snapshots._check(connection)
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 2
        connection.row_factory = sqlite3.Row
        assert {name: [dict(r) for r in connection.execute('SELECT * FROM ' + name + ' ORDER BY 1,2')]
                for name in before} == before


@pytest.mark.parametrize('failure', ['backup', 'bad_schema', 'bad_fk', 'unsupported'])
def test_preflight_or_backup_failure_never_changes_source(legacy, tmp_path, monkeypatch, failure):
    source, _, _, _ = legacy
    with closing(sqlite3.connect(source / 'sherlog.db')) as connection:
        if failure == 'bad_schema': connection.execute('CREATE TABLE unexpected(x)')
        if failure == 'bad_fk': connection.execute("UPDATE incident SET execution_id='missing'"); connection.commit()
        if failure == 'unsupported': connection.execute('PRAGMA user_version=999')
    original = {name: (source / name).read_bytes() for name in snapshots.FILES}
    if failure == 'backup':
        def fail(*args, **kwargs): raise snapshots.SnapshotError('SNAPSHOT_TIMEOUT')
        monkeypatch.setattr(upgrades, '_snapshot_locked', fail)
    with pytest.raises((StorageError, snapshots.SnapshotError)):
        upgrades.upgrade(source, tmp_path / 'rejected')
    assert {name: (source / name).read_bytes() for name in snapshots.FILES} == original
    assert not (tmp_path / 'rejected').exists()


def test_owner_lock_covers_backup_and_ddl(legacy, tmp_path, monkeypatch):
    source, _, _, _ = legacy
    apply = upgrades._apply
    def checking(connection):
        with pytest.raises(StorageError) as error:
            with Database(DatabaseSettings(source)):
                pass
        assert error.value.code == 'DB_IN_USE'
        apply(connection)
    monkeypatch.setattr(upgrades, '_apply', checking)
    upgrades.upgrade(source, tmp_path / 'locked-backup')


def test_existing_backup_and_overlapping_path_are_rejected(legacy, tmp_path):
    source, _, _, _ = legacy
    existing = tmp_path / 'existing'; existing.mkdir()
    for backup in (existing, source, source / 'nested'):
        with pytest.raises(snapshots.SnapshotError):
            upgrades.upgrade(source, backup)
    with closing(sqlite3.connect(source / 'sherlog.db')) as connection:
        snapshots._check(connection)
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 2
