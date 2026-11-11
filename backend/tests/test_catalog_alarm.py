"""Equipment alarm metadata uses the same API with an independent source/cursor."""
import asyncio
import copy
import os
import sys

import pytest

from api.errors import ApiError
from api.settings_models import RootConfig
from test_catalog_api import MODULE, error, files, running


@pytest.fixture
def alarms(running, tmp_path):
    client, runtime, logs = running
    root = tmp_path / 'equipment-alarm'
    day = root / '20261006'
    day.mkdir(parents=True)
    for name in ('a.log', 'b.log', 'c.log'):
        (day / name).write_bytes(b'PRIVATE_SYNTHETIC_ALARM_CONTENT')
    settings, tag = runtime.settings.get()
    settings.alarm_roots['EQ1'] = RootConfig(
        path_template=str(root / '{날짜}'), source_type='SYNTHETIC', masking_scope='synthetic')
    other = copy.deepcopy(settings.modules[0])
    other.module_id, other.equipment_id = 'mod-2', 'EQ2'  # Same PM, separate equipment.
    settings.modules.append(other)
    runtime.settings.store.save(settings)  # Seed known IDs, as in the base catalog fixture.
    return client, runtime, logs, root


def test_alarm_source_is_equipment_scoped_metadata_and_default_is_unchanged(alarms):
    client, runtime, logs, root = alarms
    default = files(client).json()
    assert default == files(client, source='module').json()
    assert default['total_files'] == 4
    assert all(item['source_root'] == 'Module1' for item in default['items'])
    response = files(client, source='alarm')
    assert response.status_code == 200, response.text
    alarm = response.json()
    assert response.headers['cache-control'] == 'no-store'
    assert alarm['total_files'] == len(alarm['items']) == 3
    assert [item['source_file'] for item in alarm['items']] == [f'20261006/{x}.log' for x in 'abc']
    assert all(item['source_root'] == 'alarm' and item['log_type'] is None for item in alarm['items'])
    assert 'PRIVATE_SYNTHETIC' not in response.text and str(root) not in response.text
    error(files(client, module_id='mod-2', source='alarm'), 409, 'ALARM_ROOT_NOT_CONFIGURED')
    # Module-root availability does not control the registered alarm root.
    logs.rename(logs.with_name('moved-module'))
    assert files(client, source='alarm').json()['total_files'] == 3


def test_module_alarm_root_wins_over_the_equipment_one_and_pms_of_one_equipment_read_their_own(alarms, tmp_path):
    """-234: an alarm log per PM. Two PMs of one equipment each read their own alarm folder; a PM without one still
    falls back to the equipment's legacy alarm root, and the module scope used by analyses carries the same root."""
    from api.settings_service import module_scope
    client, runtime, _, _ = alarms
    folders = {}
    for name in ('pm1-alarm', 'pm2-alarm'):
        folders[name] = tmp_path / name
        folders[name].mkdir()
        (folders[name] / '20261006.log').write_bytes(b'PRIVATE_SYNTHETIC_ALARM')
    (folders['pm2-alarm'] / '20261007.log').write_bytes(b'PRIVATE_SYNTHETIC_ALARM')
    settings, tag = runtime.settings.get()
    second = settings.modules[0].model_copy(deep=True)
    second.module_id, second.pm, second.aliases = 'mod-3', 'Module3', []  # same equipment EQ1, other PM
    settings.modules.append(second)
    runtime.settings.store.save(settings)
    settings, tag = runtime.settings.get()
    settings.modules[2].alarm_root = RootConfig(path_template=str(folders['pm2-alarm'] / '{날짜}.log'))
    runtime.settings.replace(settings, tag)
    listed = lambda module, date='20261006': [x['source_file'] for x in files(client, module_id=module, source='alarm', target_date=date).json()['items']]
    assert listed('mod-3') == ['20261006.log'] and listed('mod-3', '20261007') == ['20261007.log']
    assert listed(MODULE) == [f'20261006/{x}.log' for x in 'abc']                 # no own root: the equipment's
    settings, tag = runtime.settings.get()
    settings.modules[0].alarm_root = RootConfig(path_template=str(folders['pm1-alarm'] / '{날짜}.log'))
    runtime.settings.replace(settings, tag)
    assert listed(MODULE) == ['20261006.log']
    settings, _ = runtime.settings.get()
    scopes = [module_scope(settings, m)[0].get('alarm', {}).get('path_template') for m in settings.modules]
    assert scopes == [str(folders['pm1-alarm'] / '{날짜}.log'), None, str(folders['pm2-alarm'] / '{날짜}.log')]


def test_missing_registration_empty_date_and_missing_root_are_distinct(running):
    client, runtime, logs = running
    error(files(client, source='alarm'), 409, 'ALARM_ROOT_NOT_CONFIGURED')
    assert files(client).status_code == 200
    settings, tag = runtime.settings.get()
    settings.alarm_roots['EQ1'] = settings.modules[0].root.model_copy(deep=True)
    runtime.settings.replace(settings, tag)
    empty = files(client, source='alarm', target_date='20261008')
    assert empty.status_code == 200 and empty.json()['total_files'] == 0 and empty.json()['items'] == []
    logs.rename(logs.with_name('missing-root'))
    error(files(client, source='alarm'), 404, 'ROOT_NOT_FOUND')


def test_date_file_template_and_equipment_alarm_roots_are_not_mixed(alarms, tmp_path):
    client, runtime, _, _ = alarms
    root = tmp_path / 'other-equipment-alarm'
    root.mkdir()
    (root / '20261006.log').write_bytes(b'PRIVATE_SYNTHETIC_OTHER_ALARM')
    settings, tag = runtime.settings.get()
    settings.alarm_roots['EQ2'] = RootConfig(
        path_template=str(root / '{날짜}.log'), source_type='SYNTHETIC', masking_scope='synthetic')
    runtime.settings.replace(settings, tag)
    response = files(client, module_id='mod-2', source='alarm')
    assert response.status_code == 200, response.text
    assert response.json()['total_files'] == 1
    assert [(item['source_root'], item['source_file']) for item in response.json()['items']] == [('alarm', '20261006.log')]
    assert files(client, source='alarm').json()['total_files'] == 3


def test_module_106_files_do_not_hide_the_alarm_listing(alarms):
    client, _, logs, _ = alarms
    for number in range(102):
        (logs / '20261006' / f'extra-{number:03}.log').write_bytes(b'x')
    first = files(client).json()
    assert first['total_files'] == 106 and len(first['items']) == 100
    last = files(client, cursor=first['page']['next_cursor']).json()
    assert last['total_files'] == 106 and len(last['items']) == 6
    assert files(client, source='alarm').json()['total_files'] == 3


@pytest.mark.skipif(sys.platform != 'win32', reason='requires Windows ACLs')
def test_actual_alarm_directory_access_denial_is_not_empty(alarms):
    from test_job_failure_integration import deny_read_data
    client, _, _, root = alarms
    with deny_read_data(root / '20261006'):
        error(files(client, source='alarm'), 403, 'ROOT_ACCESS_DENIED')
        assert files(client).status_code == 200


@pytest.mark.parametrize('kind,status,code', [
    ('denied', 403, 'ROOT_ACCESS_DENIED'), ('unavailable', 503, 'ROOT_UNAVAILABLE'),
    ('budget', 503, 'QUERY_BUDGET_EXCEEDED'),
])
def test_alarm_lookup_errors_never_become_empty_success(alarms, monkeypatch, kind, status, code):
    client, runtime, _, _ = alarms
    async def failure(payload, **_):
        assert payload['pm'] == 'alarm'
        return {'error': kind}
    monkeypatch.setattr(runtime.catalog.runner, 'run', failure)
    error(files(client, source='alarm'), status, code)
    assert not runtime.catalog.paging.snapshots


def test_alarm_pages_and_counts_are_separate_from_module_cursors(alarms):
    client, _, _, _ = alarms
    first = files(client, source='alarm', limit=2).json()
    token = first['page']['next_cursor']
    last = files(client, source='alarm', limit=2, cursor=token).json()
    assert first['total_files'] == last['total_files'] == 3
    names = [row['source_file'] for page in (first, last) for row in page['items']]
    assert len(names) == len(set(names)) == 3
    assert last['page']['next_cursor'] is None
    assert files(client, source='alarm', limit=2, cursor=last['page']['previous_cursor']).json()['items'] == first['items']
    error(files(client, limit=2, cursor=token), 400, 'INVALID_CURSOR')
    module_token = files(client, limit=2).json()['page']['next_cursor']
    error(files(client, source='alarm', limit=2, cursor=module_token), 400, 'INVALID_CURSOR')
    error(files(client, source='alarm', module_id='mod-2', limit=2, cursor=token), 400, 'INVALID_CURSOR')


@pytest.mark.parametrize('change', ['add', 'mtime', 'root', 'unregister', 'missing'])
def test_alarm_snapshot_changes_require_restart(alarms, change):
    client, runtime, _, root = alarms
    token = files(client, source='alarm', limit=1).json()['page']['next_cursor']
    if change == 'add':
        (root / '20261006/new.log').write_bytes(b'x')
    elif change == 'mtime':
        path = root / '20261006/a.log'
        os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000_000))
    elif change == 'missing':
        root.rename(root.with_name('moved-alarm'))
    else:
        settings, tag = runtime.settings.get()
        if change == 'unregister':
            settings.alarm_roots.pop('EQ1')
        else:
            settings.alarm_roots['EQ1'].path_template = str(root / 'other' / '{날짜}')
        runtime.settings.replace(settings, tag)
    error(files(client, source='alarm', limit=1, cursor=token), 409, 'CURSOR_STALE')


def test_alarm_unregistered_during_lookup_rejects_late_result(alarms, monkeypatch):
    _, runtime, _, _ = alarms
    async def run():
        started, release = asyncio.Event(), asyncio.Event()
        async def delayed(payload, **_):
            started.set()
            await release.wait()
            return {'data': {'items': [], 'identity': []}}
        monkeypatch.setattr(runtime.catalog.runner, 'run', delayed)
        task = asyncio.create_task(runtime.catalog.listing(
            operation='files', module_id=MODULE, target_date='20261006', source='alarm', limit=1))
        await started.wait()
        settings, tag = runtime.settings.get()
        settings.alarm_roots.clear()
        runtime.settings.replace(settings, tag)
        release.set()
        with pytest.raises(ApiError) as failure:
            await task
        assert failure.value.code == 'CURSOR_STALE' and not runtime.catalog.paging.snapshots
    asyncio.run(run())


@pytest.mark.parametrize('source', ['', 'EQ1', 'Module1', 'ALARM', 'C:/private', '../alarm'])
def test_alarm_source_does_not_accept_paths_equipment_ids_or_pm_names(alarms, source):
    error(files(alarms[0], source=source), 422, 'VALIDATION_ERROR')


def test_duplicate_source_query_is_rejected(alarms):
    client = alarms[0]
    response = client.get('/api/modules/files', params=[
        ('module_id', MODULE), ('target_date', '20261006'), ('source', 'module'), ('source', 'alarm')])
    error(response, 422, 'VALIDATION_ERROR')
