"""Real SQLite constraints/rollback/concurrency; only temporary synthetic data."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading

import pytest

from storage import Database, DatabaseSettings, StorageError, decode_json, encode_json, row_to_dict
from storage import database as database_module
from storage import ownership

ROOT = Path(__file__).resolve().parents[2]
PROFILE = json.loads((ROOT / 'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
PROFILE['status'] = 'approved'
PROFILE_ID = PROFILE['name'] + '-v' + str(PROFILE['version'])
NOW = '2026-10-27T00:00:00Z'


def insert_profile(unit, *, version=PROFILE_ID, profile=None):
    unit.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)',
                 (version, encode_json(profile or PROFILE)))


def seed(unit):
    insert_profile(unit)
    unit.execute('INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at) VALUES (?,?,?,?,?,?,?)',
                 ('j1', PROFILE_ID, 'Module1', '20261006', 'queued', '{}', NOW))
    unit.execute('INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime) VALUES (?,?,?,?,?,?,?)',
                 ('j1', 'f1', 'Module1', 'test.log', 'submodule', 1000, 0))
    for number, kind, ts in ((1, 'process_run', '2026-10-06T18:00:00.5'), (2, 'process_end', '2026-10-06T18:00:00.500000')):
        unit.execute('INSERT INTO parsed_event(job_id,event_id,file_id,byte_offset,event_type,process_type,ts,message,parse_status) VALUES (?,?,?,?,?,?,?,?,?)',
                     ('j1', f'Module1/test.log:{number}', 'f1', (number - 1) * 100, kind, 'PROC', ts, 'synthetic', 'ok'))
    unit.execute('INSERT INTO execution(job_id,execution_id,execution_type,ordinal,pairing_status,start_event_id,end_event_id) VALUES (?,?,?,?,?,?,?)',
                 ('j1', 'x1', 'process', 1, 'paired', 'Module1/test.log:1', 'Module1/test.log:2'))
    unit.execute('UPDATE parsed_event SET execution_id=? WHERE job_id=?', ('x1', 'j1'))
    unit.execute('INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json) VALUES (?,?,?,?,?)',
                 ('j1', 'i1', 'x1', 'error', '{}'))


@pytest.fixture
def database(tmp_path):
    with Database(DatabaseSettings(tmp_path)) as db:
        yield db


def test_new_db_exact_structure_pragmas_and_reopen_preserve_values(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings) as db:
        assert db.is_ready()
        db.write(seed)
        for getter in (lambda sql: db.write(lambda unit: unit.scalar(sql)),):
            assert getter('PRAGMA foreign_keys') == 1
            assert getter('PRAGMA busy_timeout') == 5000
            assert getter('PRAGMA synchronous') == 2
            assert getter('PRAGMA user_version') == database_module.SCHEMA_VERSION
            assert getter('PRAGMA journal_mode') == 'wal'
        with db.reader() as reader:
            tables = reader.fetchall("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'")
            assert len(tables) == 12
            assert sum(len(reader.fetchall(f'PRAGMA table_info({row["name"]})')) for row in tables) == 99
            assert reader.scalar("SELECT count(*) FROM sqlite_schema WHERE type='index' AND sql IS NOT NULL") == 11
            assert reader.scalar("SELECT count(*) FROM sqlite_schema WHERE type='trigger'") == 12
            assert sum(len({row['id'] for row in reader.fetchall(f'PRAGMA foreign_key_list({table["name"]})')}) for table in tables) == 19
            assert reader.fetchall('PRAGMA foreign_key_check') == []
    assert not db.is_ready()
    with Database(settings) as reopened:
        with reopened.reader() as reader:
            assert reader.scalar('SELECT count(*) FROM parsed_event') == 2
            assert [r['ts'] for r in reader.fetchall('SELECT ts FROM parsed_event ORDER BY event_id')] == ['2026-10-06T18:00:00.5', '2026-10-06T18:00:00.500000']
    assert (tmp_path / 'sherlog.db.lock').exists()


def test_normal_policy_is_explicit_and_applied_to_writer_and_every_reader(tmp_path):
    with Database(DatabaseSettings(tmp_path, synchronous='NORMAL')) as db:
        assert db.write(lambda unit: unit.scalar('PRAGMA synchronous')) == 1
        for _ in range(3):
            with db.reader() as reader:
                assert reader.scalar('PRAGMA foreign_keys') == 1
                assert reader.scalar('PRAGMA busy_timeout') == 5000
                assert reader.scalar('PRAGMA synchronous') == 1
                assert reader.scalar('PRAGMA query_only') == 1
                assert reader.scalar('PRAGMA journal_mode') == 'wal'
    with pytest.raises(ValueError):
        DatabaseSettings(tmp_path, synchronous='OFF')


def test_only_the_single_writer_gets_the_large_page_cache(tmp_path):
    with Database(DatabaseSettings(tmp_path)) as db:
        cache = db._submit(lambda: db._connection.execute('PRAGMA cache_size').fetchone()[0]).result()
        assert cache == -database_module.WRITER_CACHE_KIB


def test_constraint_midway_rolls_back_every_insert_even_if_callback_catches_it(database):
    def operation(unit):
        insert_profile(unit)
        try:
            unit.execute('INSERT INTO log_file(job_id,file_id,source_root,source_file,size_bytes,mtime) VALUES (?,?,?,?,?,?)',
                         ('missing-job', 'f1', 'M1', 'dummy.log', 1, 0))
        except StorageError:
            pass
    with pytest.raises(StorageError, match='DB 제약') as error:
        database.write(operation)
    assert error.value.code == 'DB_CONSTRAINT'
    with database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM parsing_profile') == 0
        assert reader.scalar('SELECT count(*) FROM log_file') == 0
        assert reader.fetchall('PRAGMA foreign_key_check') == []


def test_arbitrary_callback_failure_rolls_back_and_next_transaction_works(database):
    def operation(unit):
        insert_profile(unit)
        raise RuntimeError('synthetic fault')
    with pytest.raises(RuntimeError, match='synthetic fault'):
        database.write(operation)
    database.write(insert_profile)
    with database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM parsing_profile') == 1


@pytest.mark.parametrize('sql', ['COMMIT', 'ROLLBACK', 'SAVEPOINT partial', 'PRAGMA foreign_keys=OFF',
                                  'PRAGMA user_version=99', "ATTACH DATABASE ':memory:' AS other", 'CREATE TABLE extra(x)'])
def test_repository_cannot_bypass_transaction_or_connection_policy(database, sql):
    with pytest.raises(StorageError) as error:
        database.write(lambda unit: unit.execute(sql))
    assert error.value.code == 'DB_OPERATION_NOT_ALLOWED'
    assert database.write(lambda unit: unit.scalar('PRAGMA foreign_keys')) == 1


def test_readers_have_read_only_snapshots_and_do_not_block_writer(database):
    database.write(insert_profile)
    with database.reader() as reader:
        assert reader.scalar('SELECT validation_json FROM parsing_profile') == '{}'
        database.write(lambda unit: unit.execute('UPDATE parsing_profile SET validation_json=?', ('{"value":1}',)))
        assert reader.scalar('SELECT validation_json FROM parsing_profile') == '{}'
    with database.reader() as reader:
        assert reader.fetchone('SELECT validation_json FROM parsing_profile', json_columns={'validation_json': dict}) == {'validation_json': {'value': 1}}
        with pytest.raises(StorageError) as error:
            reader.execute('DELETE FROM parsing_profile')
        assert error.value.code == 'DB_READ_ONLY'


def test_units_cannot_escape_thread_or_lifetime_and_nested_writer_is_rejected(database):
    stale = database.write(lambda unit: unit)
    with pytest.raises(StorageError):
        stale.scalar('SELECT 1')
    with database.reader() as reader:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(StorageError):
                pool.submit(reader.scalar, 'SELECT 1').result()
    with pytest.raises(StorageError) as error:
        database.write(lambda unit: database.write(lambda inner: inner.scalar('SELECT 1')))
    assert error.value.code == 'DB_OPERATION_NOT_ALLOWED'


def test_concurrent_baseline_versions_and_feedback_have_no_lost_updates(database):
    database.write(seed)
    thread_ids = []
    def save_baseline(number):
        def operation(unit):
            thread_ids.append(threading.get_ident())
            version = unit.scalar('SELECT coalesce(max(version),0)+1 FROM normal_baseline')
            key = f'b{number}'
            unit.execute('INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json) VALUES (?,?,?,?,?,?,?)',
                         (key, PROFILE_ID, 'Module1', 'R1', 'PROC', version, '{}'))
            unit.execute('INSERT INTO baseline_execution(baseline_id,job_id,execution_id,included) VALUES (?,?,?,?)', (key, 'j1', 'x1', 1))
            values = unit.fetchone('SELECT feedback_json FROM incident', json_columns={'feedback_json': list})['feedback_json']
            values.append({'note': f'synthetic-{number}'})
            unit.execute('UPDATE incident SET feedback_json=?', (encode_json(values),))
            return version
        return database.write(operation)
    with ThreadPoolExecutor(max_workers=8) as pool:
        versions = list(pool.map(save_baseline, range(16)))
    assert sorted(versions) == list(range(1, 17)) and len(set(thread_ids)) == 1
    with database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM baseline_execution') == 16
        feedback = reader.fetchone('SELECT feedback_json FROM incident', json_columns={'feedback_json': list})['feedback_json']
        assert {v['note'] for v in feedback} == {f'synthetic-{i}' for i in range(16)}
        assert reader.fetchall('PRAGMA foreign_key_check') == []


def test_external_writer_busy_timeout_is_retryable_and_preserves_atomicity(database):
    locked, release = threading.Event(), threading.Event()
    def external():
        with closing(sqlite3.connect(database.path, isolation_level=None)) as connection:
            connection.execute('BEGIN IMMEDIATE')
            locked.set()
            assert release.wait(15)
            connection.rollback()
    with ThreadPoolExecutor(max_workers=1) as pool:
        blocker = pool.submit(external)
        assert locked.wait(5)
        try:
            with pytest.raises(StorageError) as error:
                database.write(insert_profile)
            assert error.value.code == 'DB_BUSY' and error.value.retryable
        finally:
            release.set()
        blocker.result()
    database.write(insert_profile)


@pytest.mark.parametrize('code,expected', [(sqlite3.SQLITE_FULL, 'DB_DISK_FULL'), (sqlite3.SQLITE_READONLY, 'DB_READ_ONLY'), (sqlite3.SQLITE_IOERR, 'DB_IO_ERROR')])
def test_injected_engine_failure_rolls_back_whole_unit_and_redacts_values(database, code, expected):
    def operation(unit):
        insert_profile(unit)
        error = sqlite3.OperationalError('PRIVATE_RAW_LOG_SQL_KEY')
        error.sqlite_errorcode = code
        raise error
    with pytest.raises(StorageError) as error:
        database.write(operation)
    assert error.value.code == expected and 'PRIVATE' not in str(error.value)
    with database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM parsing_profile') == 0


def test_real_sqlite_full_preserves_committed_data_and_writer_recovers(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings) as database:
        database.write(insert_profile)
        with database.reader() as reader:
            original = reader.fetchone('SELECT * FROM parsing_profile')

        # Configure the real SQLite writer on its owner thread, outside the
        # repository transaction. No disk is filled and no exception is mocked.
        def limit_growth():
            connection = database._connection
            pages = connection.execute('PRAGMA page_count').fetchone()[0]
            original_limit = connection.execute('PRAGMA max_page_count').fetchone()[0]
            assert connection.execute(f'PRAGMA max_page_count={pages}').fetchone()[0] == pages
            return original_limit

        original_limit = database._submit(limit_growth).result()

        def oversized_transaction(unit):
            unit.execute('UPDATE parsing_profile SET validation_json=?', ('{"temporary":true}',))
            candidate = {**PROFILE, 'name': 'full-synthetic', 'padding': 'x' * (1024 * 1024)}
            insert_profile(unit, version='full-synthetic-v1', profile=candidate)

        with pytest.raises(StorageError) as error:
            database.write(oversized_transaction)
        assert error.value.code == 'DB_DISK_FULL'
        assert error.value.status_code == 503 and not error.value.retryable
        assert 'full-synthetic' not in str(error.value)
        assert database.is_ready()
        with database.reader() as reader:
            assert reader.fetchall('SELECT * FROM parsing_profile') == [original]

        database._submit(lambda: database._connection.execute(
            f'PRAGMA max_page_count={original_limit}').fetchone()).result()
        database.write(lambda unit: unit.execute(
            'UPDATE parsing_profile SET validation_json=?', ('{"recovered":true}',)))

    with Database(settings) as reopened:
        with reopened.reader() as reader:
            assert reader.scalar('SELECT count(*) FROM parsing_profile') == 1
            assert reader.scalar('SELECT validation_json FROM parsing_profile') == '{"recovered":true}'
            assert reader.fetchall('PRAGMA foreign_key_check') == []
    with closing(sqlite3.connect(tmp_path / 'sherlog.db')) as check:
        assert check.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


@pytest.mark.parametrize('version', [0, 1, 999])  # 1 = pm-keyed schema before module_id
def test_existing_unsupported_version_is_not_overwritten(tmp_path, version):
    path = tmp_path / 'sherlog.db'
    with closing(sqlite3.connect(path)) as connection:
        connection.execute('CREATE TABLE private_data(value TEXT)')
        connection.execute("INSERT INTO private_data VALUES ('synthetic retained value')")
        connection.execute(f'PRAGMA user_version={version}')
        connection.commit()
    before = path.read_bytes()
    with pytest.raises(StorageError) as error:
        Database(DatabaseSettings(tmp_path)).open()
    assert error.value.code == 'DB_UNSUPPORTED_VERSION'
    assert path.read_bytes() == before


def test_current_version_with_schema_drift_is_rejected_without_repair(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings):
        pass
    path = tmp_path / 'sherlog.db'
    with closing(sqlite3.connect(path)) as connection:
        connection.execute('DROP INDEX ix_analysis_job_1')
        connection.commit()
    before = path.read_bytes()
    with pytest.raises(StorageError) as error:
        Database(settings).open()
    assert error.value.code == 'DB_SCHEMA_MISMATCH'
    assert path.read_bytes() == before


EXECUTION_INDEX = "SELECT sql FROM sqlite_schema WHERE name='ix_parsed_event_3'"
TIMELINE_PROBE = ('SELECT e.ts FROM parsed_event e INDEXED BY ix_parsed_event_3 WHERE e.job_id=? '
                  'AND e.execution_id=? AND e.ts IS NOT NULL ORDER BY e.ts LIMIT 1')


def execution_index(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(EXECUTION_INDEX).fetchone()[0]


def test_a_new_db_indexes_only_events_with_an_execution(tmp_path):
    with Database(DatabaseSettings(tmp_path)) as db:
        with db.reader() as unit:
            assert unit.fetchall(TIMELINE_PROBE, ('job', 'execution')) == []  # `execution_id=?` implies the index's WHERE
    assert execution_index(tmp_path / 'sherlog.db').endswith('WHERE execution_id IS NOT NULL')  # -561: inserts skip it


def test_a_db_with_the_earlier_full_execution_index_opens_unchanged_and_answers_the_same(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings):
        pass
    path = tmp_path / 'sherlog.db'
    with closing(sqlite3.connect(path)) as connection:
        connection.execute('DROP INDEX ix_parsed_event_3')
        connection.execute(database_module.FULL_EXECUTION_INDEX)  # how DBs made before -561 look
        connection.commit()
    with Database(settings) as db:
        with db.reader() as unit:
            assert unit.fetchall(TIMELINE_PROBE, ('job', 'execution')) == []  # the timeline's INDEXED BY still plans
    assert execution_index(path) == database_module.FULL_EXECUTION_INDEX[:-1]  # opened, never rewritten


def test_another_form_of_the_execution_index_is_still_schema_drift(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings):
        pass
    with closing(sqlite3.connect(tmp_path / 'sherlog.db')) as connection:
        connection.execute('DROP INDEX ix_parsed_event_3')
        connection.execute('CREATE INDEX ix_parsed_event_3 ON parsed_event (job_id, execution_id)')
        connection.commit()
    with pytest.raises(StorageError) as error:
        Database(settings).open()
    assert error.value.code == 'DB_SCHEMA_MISMATCH'


def test_failed_initialization_rolls_back_schema_and_version_and_releases_owner(tmp_path, monkeypatch):
    bad = tmp_path / 'bad.sql'
    bad.write_text(database_module.SCHEMA.read_text(encoding='utf-8').replace('CREATE INDEX ix_analysis_job_1', 'INVALID INDEX ix_analysis_job_1'), encoding='utf-8')
    monkeypatch.setattr(database_module, 'SCHEMA', bad)
    db = Database(DatabaseSettings(tmp_path))
    with pytest.raises(StorageError):
        db.open()
    assert not db.is_ready()
    with closing(sqlite3.connect(tmp_path / 'sherlog.db')) as connection:
        assert connection.execute('SELECT count(*) FROM sqlite_schema').fetchone()[0] == 0
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 0
    # Existing version 0 remains a failed file, never silently reinitialized.
    with pytest.raises(StorageError) as error:
        Database(DatabaseSettings(tmp_path)).open()
    assert error.value.code == 'DB_UNSUPPORTED_VERSION'


def test_existing_read_only_and_corrupt_files_are_refused(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings):
        pass
    path = tmp_path / 'sherlog.db'
    path.chmod(0o444)
    try:
        with pytest.raises(StorageError) as error:
            Database(settings).open()
        assert error.value.code == 'DB_READ_ONLY'
    finally:
        path.chmod(0o666)
    path.write_bytes(b'synthetic invalid SQLite file')
    before = path.read_bytes()
    with pytest.raises(StorageError) as error:
        Database(settings).open()
    assert error.value.code == 'DB_CORRUPT' and path.read_bytes() == before


def test_foreign_key_corruption_is_detected_on_startup(tmp_path):
    settings = DatabaseSettings(tmp_path)
    with Database(settings):
        pass
    with closing(sqlite3.connect(tmp_path / 'sherlog.db')) as connection:
        connection.execute('INSERT INTO log_file(job_id,file_id,source_root,source_file,size_bytes,mtime) VALUES (?,?,?,?,?,?)',
                           ('missing-job', 'f1', 'Module1', 'test.log', 1, 0))
        connection.commit()
    with pytest.raises(StorageError) as error:
        Database(settings).open()
    assert error.value.code == 'DB_CORRUPT'


def test_existing_result_startup_stays_within_one_integrity_traversal_work_budget(tmp_path, monkeypatch):
    settings = DatabaseSettings(tmp_path)
    with Database(settings) as db:
        db.write(seed)
        def samples(unit):
            unit.execute("UPDATE log_file SET size_bytes=1000000 WHERE job_id='j1'")
            unit.executemany('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,event_type,ts,message,parse_status)
                VALUES ('j1',?,'f1','x1',?,'param','2026-10-06T18:00:00.5','synthetic','ok')''',
                [(f'Module1/test.log:{number+3}', (number+2)*100) for number in range(8000)])
        db.write(samples)
    single_pass_steps = 0
    def measure():
        nonlocal single_pass_steps
        single_pass_steps += 1000
        return 0
    with closing(sqlite3.connect((tmp_path/'sherlog.db').as_uri()+'?mode=ro', uri=True)) as check:
        check.set_progress_handler(measure, 1000)
        assert check.execute('PRAGMA foreign_key_check').fetchone() is None
    assert single_pass_steps > 50000
    # Bound actual VM work, not wall time: reopening may validate all references
    # once plus metadata/setup work, even as result rows grow. Never skip checks.
    budget = single_pass_steps + max(50000, single_pass_steps//4)
    startup_steps = 0
    def progress():
        nonlocal startup_steps
        startup_steps += 1000
        return int(startup_steps > budget)
    original = Database._connect
    def bounded_connect(self, *args, **kwargs):
        connection = original(self, *args, **kwargs)
        connection.set_progress_handler(progress, 1000)
        return connection
    monkeypatch.setattr(Database, '_connect', bounded_connect)
    with Database(settings) as reopened:
        assert reopened.is_ready()
        with reopened.reader() as reader:
            assert reader.scalar('SELECT count(*) FROM parsed_event') == 8002
            assert reader.scalar("SELECT ts FROM parsed_event WHERE event_id='Module1/test.log:8002'") == '2026-10-06T18:00:00.5'


def test_same_process_and_path_alias_cannot_own_same_db(database):
    alias = database.path.parent / 'unused' / '..'
    with pytest.raises(StorageError) as error:
        Database(DatabaseSettings(alias)).open()
    assert error.value.code == 'DB_IN_USE'
    assert database.is_ready()


def test_crash_releases_cross_process_owner_and_committed_wal_recovers(tmp_path):
    script = '''import json,sys
from storage import Database,DatabaseSettings
from pathlib import Path
data=json.loads(sys.stdin.readline())
with Database(DatabaseSettings(Path(data['directory']))) as db:
    db.write(lambda unit: unit.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)',
        (data['profile_id'], json.dumps(data['profile']))))
    print('owned',flush=True)
    sys.stdin.readline()
'''
    process = subprocess.Popen([sys.executable, '-c', script], cwd=ROOT / 'backend',
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    try:
        process.stdin.write(json.dumps({'directory': str(tmp_path), 'profile_id': PROFILE_ID, 'profile': PROFILE}) + '\n')
        process.stdin.flush()
        ready = []
        thread = threading.Thread(target=lambda: ready.append(process.stdout.readline()), daemon=True)
        thread.start(); thread.join(10)
        assert ready == ['owned\n']
        with pytest.raises(StorageError) as error:
            Database(DatabaseSettings(tmp_path)).open()
        assert error.value.code == 'DB_IN_USE'
    finally:
        process.kill(); process.wait(timeout=5)
        process.stdin.close(); process.stdout.close(); process.stderr.close()
    with Database(DatabaseSettings(tmp_path)) as recovered:
        with recovered.reader() as reader:
            assert reader.fetchone('SELECT profile_json FROM parsing_profile', json_columns={'profile_json': dict})['profile_json'] == PROFILE
            assert reader.fetchall('PRAGMA foreign_key_check') == []


@pytest.mark.parametrize('value', ['relative/results', r'\\server\share\results', '//server/share/results', r'\\?\C:\results', 'file:demo.db', ':memory:'])
def test_nonlocal_or_relative_db_paths_are_rejected(value):
    with pytest.raises(StorageError) as error:
        ownership.local_directory(value)
    assert error.value.code == 'DB_PATH_NOT_LOCAL'


def test_network_volume_detection_is_applied_before_creating_files(tmp_path, monkeypatch):
    if os.name == 'nt':
        monkeypatch.setattr(ownership, '_windows_drive_type', lambda _: 4)
    else:
        monkeypatch.setattr(ownership, '_network_mount', lambda _: True)
    target = tmp_path / 'remote-results'
    with pytest.raises(StorageError) as error:
        Database(DatabaseSettings(target)).open()
    assert error.value.code == 'DB_PATH_NOT_LOCAL' and not target.exists()


def test_hard_link_database_alias_is_refused(tmp_path):
    with Database(DatabaseSettings(tmp_path)):
        pass
    os.link(tmp_path / 'sherlog.db', tmp_path / 'alias.db')
    with pytest.raises(StorageError) as error:
        Database(DatabaseSettings(tmp_path)).open()
    assert error.value.code == 'DB_PATH_NOT_LOCAL'


def test_close_waits_for_reader_and_drains_accepted_writer(database):
    reader_open, release_reader, closed = threading.Event(), threading.Event(), threading.Event()
    def read():
        with database.reader() as reader:
            reader.scalar('SELECT 1')
            reader_open.set()
            assert release_reader.wait(10)
    def close():
        database.close(); closed.set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(read)
        assert reader_open.wait(5)
        closing = pool.submit(close)
        assert not closed.wait(0.05)
        release_reader.set()
        reading.result(); closing.result()
    with pytest.raises(StorageError) as error:
        database.write(insert_profile)
    assert error.value.code == 'DB_NOT_READY'


def test_json_row_helpers_preserve_unicode_raw_ts_and_nullable_json(database):
    value = {'message': '합성 로그', 'ts': '2026-10-06T18:00:00.5', 'nested': [True, None, 1.5]}
    assert decode_json(encode_json(value)) == value
    assert decode_json(encode_json([value]), list) == [value]
    assert row_to_dict({'config_json': encode_json(value), 'error_json': None}, {'config_json': dict, 'error_json': dict}) == {'config_json': value, 'error_json': None}
    assert row_to_dict(None) is None
    assert database.checkpoint()[0] == 0
    with pytest.raises(StorageError):
        encode_json({'nested': {1: 'must not become a string key'}})


def test_shutdown_drains_an_already_accepted_write_before_releasing_owner(tmp_path):
    started, release = threading.Event(), threading.Event()
    db = Database(DatabaseSettings(tmp_path)).open()
    def operation(unit):
        insert_profile(unit)
        started.set()
        assert release.wait(10)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            writing = pool.submit(db.write, operation)
            assert started.wait(5)
            closing_future = pool.submit(db.close)
            assert not closing_future.done()
            release.set()
            writing.result(); closing_future.result()
    finally:
        release.set()
        db.close()
    with Database(DatabaseSettings(tmp_path)) as reopened:
        with reopened.reader() as reader:
            assert reader.scalar('SELECT count(*) FROM parsing_profile') == 1


@pytest.mark.parametrize('value', ['NaN', '{"x":Infinity}', '{"x":1e999}', 'null', '[]', 'not-json'])
def test_invalid_json_is_rejected_without_echoing_values(value):
    with pytest.raises(StorageError) as error:
        decode_json(value)
    assert error.value.code == 'DB_INVALID_JSON'
    with pytest.raises(StorageError):
        encode_json({'value': float('nan')})
