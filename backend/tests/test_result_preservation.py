"""Deployment schema v3: source-safe backups and complete result/API reopening."""
from contextlib import closing, contextmanager
import errno
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from api import LocalConfig, create_app
from api import result_snapshot as snapshots
from api.settings_models import Settings, initial_settings
from api.settings_store import SettingsStore
from storage import Database, DatabaseSettings, StorageError, encode_json
from test_baselines_api import request as baseline_request
from test_executions_api import seed, run
from test_incidents_api import candidate, analysis
from test_profiles_api import MODULE, profile


@contextmanager
def session(directory):
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=directory)
    app = create_app(config)
    with TestClient(app, base_url='http://127.0.0.1',
                    headers={'X-Sherlog-Session': config.session_token}) as client:
        yield client, app.state.runtime


def rows(runtime):
    with runtime.database.reader() as u:
        names = [r['name'] for r in u.fetchall("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name")]
        assert len(names) == 12
        return {name: u.fetchall('SELECT * FROM ' + name + ' ORDER BY 1,2') for name in names}


def populate(client, runtime, day):
    settings = runtime.settings.get()[0].model_dump(mode='json')
    settings.update(modules=[dict(module_id=MODULE, equipment_id='EQ1', pm='Module1', aliases=['PM6'],
        root=dict(path_template=str(day.parent / '{날짜}'), source_type='SYNTHETIC', masking_scope='synthetic'),
        default_profile_version=None, default_baselines=[])], default_module_id=MODULE)
    runtime.settings.store.save(Settings.model_validate(settings))
    seed(runtime, day)
    def save(u):
        u.execute("UPDATE log_file SET parse_stats_json=json_set(parse_stats_json,'$.stats.elapsed_ms',1)")
        first, last = run(u, start='2026-10-06T18:00:00', end='2026-10-06T18:00:00.100')
        trigger = candidate(u)
        u.execute("UPDATE parsed_event SET pm='Module1'")
        u.execute("INSERT INTO event_link VALUES ('j1',?,?,'context','confirmed','synthetic')", (first, last))
        analysis(u, 'a')
        ref = dict(job_id='j1', event_id=trigger)
        response = dict(classification='core_error', selection_reason='synthetic stored selection',
            observed_facts=[], suspected_points=[], evidence=[dict(**ref, source_root='Module1',
                source_file='20261006/sequence.log', line_no=3, ts='2026-10-06T18:00:00.5')],
            limitations=['Synthetic preservation fixture, not AI quality verification.'], next_checks=[],
            usage=dict(input_tokens=None, output_tokens=None), selection_evidence_refs=[ref])
        u.execute("UPDATE ai_analysis SET response_json=? WHERE analysis_id='a'", (encode_json(response),))
    runtime.database.write(save)
    body = baseline_request(); body['samples'][0]['reason'] = '합성 표본 검토'
    response = client.post('/api/normal-baselines', json=body)
    assert response.status_code == 201, response.text
    baseline = response.json()['baseline_id']
    settings, tag = runtime.settings.get()
    data = settings.model_dump(mode='json')
    data['modules'][0].update(default_profile_version='synthetic-v1', default_baselines=[baseline])
    assert client.put('/api/settings', json=data, headers={'If-Match': tag}).status_code == 200
    assert client.post('/api/jobs/j1/incidents/i1/feedback', json=dict(action='note', note='보존 메모')).status_code == 201
    return baseline


def public_results(client, baseline):
    urls = ['/api/settings', '/api/jobs', '/api/jobs/j1', '/api/jobs/j1/files',
            '/api/jobs/j1/executions/p1', '/api/jobs/j1/incidents/i1', '/api/jobs/j1/analyses/a',
            '/api/profiles/detail?profile_version=synthetic-v1', '/api/normal-baselines/' + baseline]
    result = {}
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, (url, response.text)
        result[url] = response.json()
    return result


def test_reinstall_and_verified_restore_preserve_all_relations_and_api(tmp_path):
    source = tmp_path / 'results'; day = tmp_path / 'logs' / '20261006'; day.mkdir(parents=True)
    (day / 'sequence.log').write_text('synthetic original source\n' * 3, encoding='utf-8')
    with session(source) as (client, runtime):
        baseline = populate(client, runtime, day)
        from test_error_dictionaries_api import EXAMPLE
        assert client.post('/api/error-dictionaries', json={'dictionary': EXAMPLE}).status_code == 201
        before, api_before = rows(runtime), public_results(client, baseline)
        settings_before = (source / 'sherlog-settings.json').read_bytes()
        assert all(before.values())  # every one of the 12 tables has retained data
        with pytest.raises(StorageError) as error:
            snapshots.create_snapshot(source, tmp_path / 'while-running')
        assert error.value.code == 'DB_IN_USE'
        assert not (tmp_path / 'while-running').exists()
    # A new app/runtime over the same result directory models code replacement.
    with session(source) as (client, runtime):
        assert client.get('/api/error-dictionaries/detail?dictionary_version=dummy-errors-v1').status_code == 200
        assert rows(runtime) == before
        assert public_results(client, baseline) == api_before
        assert (source / 'sherlog-settings.json').read_bytes() == settings_before
    backup = tmp_path / 'verified-backup'
    original_db = (source / 'sherlog.db').read_bytes()
    manifest = snapshots.create_snapshot(source, backup)
    assert snapshots.verify_snapshot(backup) == manifest
    assert (source / 'sherlog.db').read_bytes() == original_db
    assert (source / 'sherlog-settings.json').read_bytes() == settings_before
    # Restore both files to the SAME absolute path, keeping the original folder.
    archived = tmp_path / 'original-retained'
    source.rename(archived); source.mkdir()
    for name in snapshots.FILES:
        shutil.copyfile(backup / name, source / name)
    with session(source) as (client, runtime):
        assert client.get('/api/error-dictionaries/detail?dictionary_version=dummy-errors-v1').status_code == 200
        assert rows(runtime) == before
        assert public_results(client, baseline) == api_before
        with runtime.database.reader() as u:
            assert u.fetchall('PRAGMA foreign_key_check') == []
        assert (source / 'sherlog-settings.json').read_bytes() == settings_before
    assert (archived / 'sherlog.db').read_bytes() == original_db
    assert snapshots.verify_snapshot(backup) == manifest


@pytest.fixture
def empty_results(tmp_path):
    source = tmp_path / 'results'
    with Database(DatabaseSettings(source)):
        SettingsStore(source).save(initial_settings(str(source)))
    return source


def test_snapshot_includes_committed_wal_without_touching_original(empty_results, tmp_path):
    source = empty_results
    with closing(sqlite3.connect(source / 'sherlog.db')) as external:
        external.execute('PRAGMA wal_autocheckpoint=0')
        external.execute("INSERT INTO parsing_profile(profile_version,profile_json) VALUES ('wal-v1',?)", (encode_json(profile('wal')),))
        external.commit()
        assert (source / 'sherlog.db-wal').stat().st_size > 0
        before = (source / 'sherlog.db').read_bytes()
        snapshots.create_snapshot(source, tmp_path / 'wal-backup')
        assert (source / 'sherlog.db').read_bytes() == before
    with closing(sqlite3.connect(tmp_path / 'wal-backup' / 'sherlog.db')) as copy:
        assert copy.execute('SELECT profile_version FROM parsing_profile').fetchall() == [('wal-v1',)]


@pytest.mark.parametrize('failure', ['disk_full', 'timeout'])
def test_failed_backup_has_no_completion_manifest_and_source_is_recoverable(empty_results, tmp_path, monkeypatch, failure):
    source, destination = empty_results, tmp_path / 'incomplete'
    before = {name: (source / name).read_bytes() for name in snapshots.FILES}
    if failure == 'disk_full':
        original = snapshots._write_new
        def fail(path, data):
            if path.name == snapshots.MANIFEST + '.tmp':
                original(path, data)  # failure after a complete temporary write
                raise OSError(errno.ENOSPC, 'synthetic full')
            original(path, data)
        monkeypatch.setattr(snapshots, '_write_new', fail)
        with pytest.raises(OSError): snapshots.create_snapshot(source, destination)
        monkeypatch.setattr(snapshots, '_write_new', original)
    else:
        with pytest.raises(snapshots.SnapshotError, match='SNAPSHOT_TIMEOUT'):
            snapshots.create_snapshot(source, destination, timeout=-1)
    assert not (destination / snapshots.MANIFEST).exists()
    with pytest.raises(snapshots.SnapshotError): snapshots.verify_snapshot(destination)
    assert {name: (source / name).read_bytes() for name in snapshots.FILES} == before
    with Database(DatabaseSettings(source)) as db:
        assert db.is_ready()
    snapshots.create_snapshot(source, tmp_path / 'retry-new-directory')


@pytest.mark.parametrize('version', [0, 1, 4, 999])
def test_unsupported_snapshot_preserves_original_and_does_not_stamp_version(empty_results, tmp_path, version):
    source = empty_results
    with closing(sqlite3.connect(source / 'sherlog.db')) as connection:
        connection.execute(f'PRAGMA user_version={version}')
    before = {name: (source / name).read_bytes() for name in snapshots.FILES}
    with pytest.raises(StorageError) as error:
        snapshots.create_snapshot(source, tmp_path / 'unsupported')
    assert error.value.code == 'DB_UNSUPPORTED_VERSION'
    assert not (tmp_path / 'unsupported').exists()
    assert {name: (source / name).read_bytes() for name in snapshots.FILES} == before


def test_manifest_tampering_incomplete_and_existing_destination_are_refused(empty_results, tmp_path):
    source, destination = empty_results, tmp_path / 'backup'
    snapshots.create_snapshot(source, destination)
    with pytest.raises(snapshots.SnapshotError, match='DESTINATION_EXISTS'):
        snapshots.create_snapshot(source, destination)
    with pytest.raises(snapshots.SnapshotError, match='PATH_OVERLAP'):
        snapshots.create_snapshot(source, source / 'backup')
    with (destination / 'sherlog-settings.json').open('ab') as stream:
        stream.write(b' ')
    with pytest.raises(snapshots.SnapshotError, match='SNAPSHOT_INVALID'):
        snapshots.verify_snapshot(destination)


def test_cli_verifies_and_reports_only_safe_error_code(empty_results, tmp_path):
    destination = tmp_path / 'cli-backup'
    command = [sys.executable, '-m', 'api.result_snapshot']
    created = subprocess.run([*command, 'create', str(empty_results), str(destination)], capture_output=True, text=True, timeout=20)
    assert created.returncode == 0, created.stderr
    assert json.loads(created.stdout)['schema_version'] == 3
    verified = subprocess.run([*command, 'verify', str(destination)], capture_output=True, text=True, timeout=20)
    assert json.loads(verified.stdout)['ok'] is True and verified.returncode == 0
    rejected = subprocess.run([*command, 'create', str(empty_results), str(destination)], capture_output=True, text=True, timeout=20)
    assert json.loads(rejected.stderr) == {'ok': False, 'code': 'SNAPSHOT_DESTINATION_EXISTS'}
    assert str(tmp_path) not in rejected.stdout + rejected.stderr


def test_snapshot_format_version_is_not_a_boolean(empty_results, tmp_path):
    destination = tmp_path / 'backup'
    manifest = snapshots.create_snapshot(empty_results, destination)
    manifest['format_version'] = True
    (destination / snapshots.MANIFEST).write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(snapshots.SnapshotError, match='SNAPSHOT_INVALID'):
        snapshots.verify_snapshot(destination)


def test_installer_identity_and_data_retention_remain_pinned():
    root = Path(__file__).resolve().parents[2]
    package = json.loads((root / 'frontend/package.json').read_text(encoding='utf-8'))
    assert package['name'] == 'sherlog-frontend'
    assert package['build']['appId'] == 'com.sherlog.desktop'
    assert package['build']['productName'] == 'SHERLOG'
    assert package['build']['nsis']['deleteAppDataOnUninstall'] is False
