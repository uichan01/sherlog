"""HTTP + real isolated metadata workers, synthetic files, no equipment data."""
import asyncio
import copy
import json
import os
from pathlib import Path
import secrets

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from api import LocalConfig, create_app
from api import catalog_runner, catalog_worker
from api.catalog_routes import connected
from api.catalog_runner import CatalogRunner
from api.errors import ApiError
from parsing import catalog

ROOT = Path(__file__).resolve().parents[2]
PROFILE = json.loads((ROOT / 'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
PROFILE['status'] = 'draft'
PROFILE_ID = PROFILE['name'] + '-v' + str(PROFILE['version'])
CONTRACT = json.loads((ROOT / 'docs/api/API_CONTRACT.json').read_text(encoding='utf-8'))
MODULE = 'mod-1'


@pytest.fixture
def running(tmp_path):
    logs = tmp_path / 'synthetic-logs'
    for day in ('20261006', '20261007', '20240229', '20260230', '20261301'):
        (logs / day).mkdir(parents=True)
    for name in ('FUNC_FNC_PROC_18.log', 'Submodule13_18.log', 'notes.txt', 'sequence_18.log'):
        (logs / '20261006' / name).write_bytes(b'PRIVATE_SYNTHETIC_CONTENT_NOT_FOR_METADATA')
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path / 'results')
    app = create_app(config)
    with TestClient(app, base_url='http://127.0.0.1', headers={'X-Sherlog-Session': config.session_token}) as client:
        runtime = app.state.runtime
        settings, tag = runtime.settings.get()
        body = settings.model_dump(mode='json')
        body.update(modules=[{'module_id':MODULE, 'equipment_id':'EQ1', 'pm':'Module1', 'aliases':['PM6'],
            'root':{'path_template':str(logs / '{날짜}'), 'source_type':'SYNTHETIC', 'masking_scope':'synthetic'},
            'default_profile_version':None, 'default_baselines':[]}], default_module_id=MODULE)
        from api.settings_models import Settings
        runtime.settings.store.save(Settings.model_validate(body))  # known module_id; PUT issues random ones
        runtime.database.write(lambda unit: unit.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)',
                               (PROFILE_ID, json.dumps(PROFILE))))
        yield client, runtime, logs


def files(client, **extra):
    return client.get('/api/modules/files', params={'module_id':MODULE, 'target_date':'20261006', **extra})


def error(response, status, code):
    assert response.status_code == status, response.text
    Draft202012Validator({'$ref':'#/components/schemas/ErrorResponse', 'components':CONTRACT['components']}).validate(response.json())
    assert response.json()['error']['code'] == code
    assert response.json()['error']['request_id'] == response.headers['x-request-id']
    assert 'PRIVATE_SYNTHETIC' not in response.text


def test_no_profile_first_use_preserves_all_files_and_data_fields(running):
    client, _, _ = running
    response = files(client)
    assert response.status_code == 200
    body = response.json()
    Draft202012Validator({'$ref':'#/components/schemas/LogFilePage', 'components':CONTRACT['components']}).validate(body)
    assert body['total_files'] == len(body['items']) == 4
    assert all(item['log_type'] is None and item['hour'] is None and item['is_process_file'] is False for item in body['items'])
    assert all(item['source_root'] == 'Module1' for item in body['items'])
    assert 'first_ts' not in body and 'recipes' not in body
    assert response.headers['cache-control'] == 'no-store'


def test_draft_profile_uses_data_filename_rules_and_keeps_unknown_file(running):
    client, _, logs = running
    response = files(client, profile_version=PROFILE_ID)
    assert response.status_code == 200
    expected = [row.model_dump(mode='json') for row in catalog.list_files(str(logs / '{날짜}'), '20261006',
                catalog.ParsingProfile.model_validate(PROFILE), 'Module1')]
    assert response.json()['items'] == expected
    unknown = next(item for item in expected if item['source_file'].endswith('notes.txt'))
    assert unknown['log_type'] is None
    assert any(item['is_process_file'] for item in expected) and response.json()['total_files'] == 4
    error(files(client, profile_version='missing'), 404, 'RESOURCE_NOT_FOUND')


def test_module_id_selects_module_and_access_checks_are_not_cached(running):
    client, _, logs = running
    response = client.post('/api/modules/check', params={'module_id':MODULE})
    assert response.status_code == 200
    assert response.json()['module_id'] == MODULE and response.json()['state'] == 'available'
    assert response.json()['checked_at'].endswith('Z') and response.json()['message'] is None
    # source_root stays the name written in the logs.
    assert files(client).json()['items'][0]['source_root'] == 'Module1'
    logs.rename(logs.with_name('moved-logs'))
    assert client.post('/api/modules/check', params={'module_id':MODULE}).json()['state'] == 'missing'
    error(files(client), 404, 'ROOT_NOT_FOUND')
    # Names and aliases are not IDs.
    for name in ('Module1', 'PM6', 'missing'):
        error(files(client, module_id=name), 404, 'RESOURCE_NOT_FOUND')


def test_dates_filter_real_calendar_days_and_completed_full_jobs_only(running):
    client, runtime, _ = running
    approved = {**PROFILE, 'status':'approved'}
    runtime.database.write(lambda unit: unit.execute('UPDATE parsing_profile SET profile_json=? WHERE profile_version=?',
                           (json.dumps(approved), PROFILE_ID)))
    def jobs(unit):
        for key, day, mode, owner in [('full','20261006','full',MODULE), ('index','20261007','process_index',MODULE),
                                   ('foreign','20261007','full','mod-2')]:  # same PM name, other equipment
            unit.execute('INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at,started_at,finished_at) VALUES (?,?,?,?,?,?,?,?,?)',
                (key, PROFILE_ID, owner, day, 'completed', json.dumps({'mode':mode}), *(['2026-10-27T00:00:00Z']*3)))
    runtime.database.write(jobs)
    response = client.get('/api/modules/dates', params={'module_id':MODULE,'month':'202610'})
    assert response.status_code == 200
    assert response.json()['items'] == [{'date':'20261006','analyzed':True},{'date':'20261007','analyzed':False}]
    assert client.get('/api/modules/dates', params={'module_id':MODULE,'month':'202402'}).json()['items'] == [{'date':'20240229','analyzed':False}]
    assert client.get('/api/modules/dates', params={'module_id':MODULE,'month':'202602'}).json()['items'] == []


@pytest.mark.parametrize('field,value', [('target_date','20260229'),('target_date','20261301'),('target_date','20260001'),
    ('target_date','2026106'),('limit','0'),('limit','501'),('limit','1.0'),('limit','true'),('limit','-1'),('cursor','')])
def test_invalid_dates_limits_and_empty_cursor(running, field, value):
    client, _, _ = running
    error(files(client, **{field:value}), 422, 'VALIDATION_ERROR')


@pytest.mark.parametrize('month', ['202600','202613','000010','20261'])
def test_invalid_months(running, month):
    error(running[0].get('/api/modules/dates', params={'module_id':MODULE,'month':month}), 422, 'VALIDATION_ERROR')


def test_no_files_is_success_and_default_limit_100_max_500(running):
    client, _, logs = running
    empty = files(client, target_date='20261008')
    assert empty.status_code == 200 and empty.json() == {'items':[], 'total_files':0,
        'page':{'next_cursor':None,'previous_cursor':None,'provisional':False}}
    for number in range(105):
        (logs / '20261006' / f'extra-{number:03}.txt').write_bytes(b'x')
    response = files(client)
    assert len(response.json()['items']) == 100 and response.json()['total_files'] == 109
    assert len(files(client, limit=500).json()['items']) == 109


def test_forward_backward_pages_have_no_duplicate_or_missing_files(running):
    client, _, _ = running
    first = files(client, limit=2).json()
    second = files(client, limit=2, cursor=first['page']['next_cursor']).json()
    assert first['total_files'] == second['total_files'] == 4
    names = [row['source_file'] for page in (first, second) for row in page['items']]
    assert names == sorted(set(names)) and len(names) == 4
    assert second['page']['next_cursor'] is None
    assert files(client, limit=2, cursor=second['page']['previous_cursor']).json()['items'] == first['items']


@pytest.mark.parametrize('change', ['limit','date','module','profile','route','tamper'])
def test_cursor_cannot_be_reused_with_other_filters_or_endpoint(running, change):
    client, _, _ = running
    token = files(client, limit=1).json()['page']['next_cursor']
    params = {'limit':1,'cursor':token}
    if change == 'limit': params['limit'] = 2
    if change == 'date': params['target_date'] = '20261007'
    if change == 'module': params['module_id'] = 'mod-2'
    if change == 'profile': params['profile_version'] = PROFILE_ID
    if change == 'tamper': params['cursor'] = token[:-1] + ('A' if token[-1] != 'A' else 'B')
    response = client.get('/api/modules/dates', params={'module_id':MODULE,'month':'202610',**params}) if change == 'route' else files(client, **params)
    error(response, 400, 'INVALID_CURSOR')


@pytest.mark.parametrize('change', ['add','remove','mtime','replace','settings','profile','expiry','eviction'])
def test_snapshot_changes_make_cursor_stale(running, change):
    client, runtime, logs = running
    params = {'limit':1}
    if change == 'profile': params['profile_version'] = PROFILE_ID
    token = files(client, **params).json()['page']['next_cursor']
    path = logs / '20261006' / 'notes.txt'
    if change == 'add': (path.parent / 'new.txt').write_bytes(b'new')
    elif change == 'remove': path.unlink()
    elif change == 'mtime': os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000_000))
    elif change == 'replace': path.unlink(); path.write_bytes(b'replaced')
    elif change == 'settings':
        settings, tag = runtime.settings.get(); settings.retention_count += 1
        runtime.settings.replace(settings, tag)
    elif change == 'profile':
        changed = {**PROFILE,'description':'changed synthetic profile'}
        runtime.database.write(lambda unit: unit.execute('UPDATE parsing_profile SET profile_json=? WHERE profile_version=?', (json.dumps(changed), PROFILE_ID)))
    elif change == 'expiry': runtime.catalog.paging.ttl = 0
    elif change == 'eviction':
        runtime.catalog.paging.max_entries = 1
        files(client, target_date='20261007')
    error(files(client, cursor=token, **params), 409, 'CURSOR_STALE')


def test_dates_pages_and_new_completed_job_invalidate_snapshot(running):
    client, runtime, _ = running
    params = {'module_id':MODULE,'month':'202610','limit':1}
    first = client.get('/api/modules/dates', params=params).json()
    second = client.get('/api/modules/dates', params={**params,'cursor':first['page']['next_cursor']}).json()
    assert second['items'][0]['date'] == '20261007' and second['page']['previous_cursor']
    def finish(unit):
        unit.execute('UPDATE parsing_profile SET profile_json=? WHERE profile_version=?', (json.dumps({**PROFILE,'status':'approved'}), PROFILE_ID))
        unit.execute('INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at,started_at,finished_at) VALUES (?,?,?,?,?,?,?,?,?)',
            ('finished', PROFILE_ID,MODULE,'20261006','completed','{"mode":"full"}', *(['2026-10-27T00:00:00Z']*3)))
    runtime.database.write(finish)
    error(client.get('/api/modules/dates', params={**params,'cursor':first['page']['next_cursor']}), 409, 'CURSOR_STALE')


def test_path_template_inference_preserves_candidates_without_saving(running):
    client, runtime, logs = running
    before = runtime.settings.get()[1]
    selected = logs / '20261006'
    def infer(path, day='20261006'):
        return client.post('/api/modules/path-template', json={'selected_path':str(path),'target_date':day})
    assert infer(selected).json() == {'state':'matched','candidates':[str(logs / '{날짜}')]}
    ambiguous = selected / 'copy_20261006'; ambiguous.mkdir()
    response = infer(ambiguous)
    assert response.status_code == 200 and response.json()['state'] == 'ambiguous' and len(response.json()['candidates']) == 2
    assert infer(logs).json() == {'state':'not_found','candidates':[]}
    error(infer(logs / 'missing'), 404, 'ROOT_NOT_FOUND')
    error(infer(selected, '20260229'), 422, 'VALIDATION_ERROR')
    error(infer(r'D:\MOCK\20261006'), 422, 'VALIDATION_ERROR')
    error(infer('relative/20261006'), 422, 'VALIDATION_ERROR')
    assert runtime.settings.get()[1] == before


def test_pm_candidates_cite_file_and_line_and_never_register(running, monkeypatch):
    client, runtime, logs = running
    before = runtime.settings.get()[1]
    root = logs.parent / 'new-equipment'
    day = root / '20261006'; day.mkdir(parents=True)
    run = '[2026/10/06 18:00:00.000][PM2] [Submodule4] ===> Run FUNCTION3 mode.\n'
    (day / 'sequence_18.log').write_text('not a header\n' + run * 2, encoding='utf-8')
    (day / 'Submodule10_18.log').write_text('[2026/10/06 18:00:00.000][PM2] (  622-I-Func_code.cpp ) [Submodule10] ===> Run FUNCTION28 mode.\n', encoding='utf-8')
    (day / 'notes.txt').write_text('no header here\n', encoding='utf-8')
    def find(**extra):
        return client.post('/api/modules/pm-candidates', json={'path_template':str(root / '{날짜}'), 'target_date':'20261006', **extra})
    single = find()
    assert single.status_code == 200, single.text
    Draft202012Validator({'$ref':'#/components/schemas/PmCandidateResult', 'components':CONTRACT['components']}).validate(single.json())
    assert single.json() == {'state':'single', 'sampled_files':3, 'sampled_lines':5, 'candidates':[{'pm':'PM2', 'line_count':3, 'evidence':[
        {'source_file':'20261006/Submodule10_18.log', 'line_no':1}, {'source_file':'20261006/sequence_18.log', 'line_no':2},
        {'source_file':'20261006/sequence_18.log', 'line_no':3}]}]}
    assert find(profile_version=PROFILE_ID).json() == single.json()
    (day / 'sequence_19.log').write_text(run.replace('[PM2]', '[PM2 ]'), encoding='utf-8')
    multiple = find().json()
    # Exact text, not a normalized guess: 'PM2 ' would not match logs written as 'PM2'.
    assert multiple['state'] == 'multiple' and [c['pm'] for c in multiple['candidates']] == ['PM2', 'PM2 ']
    (root / '20261007').mkdir(); (root / '20261007' / 'notes.txt').write_text('no header\n', encoding='utf-8')
    assert find(target_date='20261007').json() == {'state':'none', 'candidates':[], 'sampled_files':1, 'sampled_lines':1}
    assert find(target_date='20261008').json() == {'state':'none', 'candidates':[], 'sampled_files':0, 'sampled_lines':0}
    error(client.post('/api/modules/pm-candidates', json={'path_template':str(logs.parent / 'missing' / '{날짜}'), 'target_date':'20261006'}),
          404, 'ROOT_NOT_FOUND')
    error(find(target_date='20260229'), 422, 'VALIDATION_ERROR')
    error(find(path_template=str(day)), 422, 'VALIDATION_ERROR')
    error(find(profile_version='missing'), 404, 'RESOURCE_NOT_FOUND')
    error(client.post('/api/modules/pm-candidates', params={'module_id':MODULE}, json={'path_template':str(root / '{날짜}'), 'target_date':'20261006'}),
          422, 'VALIDATION_ERROR')
    async def denied(*_, **__): return {'error':'denied'}
    monkeypatch.setattr(runtime.catalog.runner, 'run', denied)
    error(find(), 403, 'ROOT_ACCESS_DENIED')
    assert runtime.settings.get()[1] == before


@pytest.mark.parametrize('kind,status,code,state', [('denied',403,'ROOT_ACCESS_DENIED','denied'),
    ('missing',404,'ROOT_NOT_FOUND','missing'),('unavailable',503,'ROOT_UNAVAILABLE','error')])
def test_filesystem_errors_are_not_empty_success_or_cached_access(running, monkeypatch, kind, status, code, state):
    client, runtime, _ = running
    async def fail(_, **__): return {'error':kind}
    monkeypatch.setattr(runtime.catalog.runner, 'run', fail)
    error(files(client), status, code)
    error(client.get('/api/modules/dates', params={'module_id':MODULE,'month':'202610'}), status, code)
    assert client.post('/api/modules/check', params={'module_id':MODULE}).json()['state'] == state


def test_folder_identity_ignores_folder_size_that_shares_report_inconsistently():
    # -549: SMB는 같은 폴더 크기를 0과 1,048,576으로 번갈아 준다. 그걸 '바뀜'으로 보면 목록·검증·접수가 가끔 409로 끊긴다
    import stat as mode
    from types import SimpleNamespace

    class Entry:
        def __init__(self, kind, size):
            self.info = SimpleNamespace(st_mode=kind, st_dev=1, st_ino=2, st_size=size, st_mtime_ns=3)
        def stat(self):
            return self.info
        def resolve(self, strict=False):
            return 'resolved'

    assert catalog_worker.identity(Entry(mode.S_IFDIR, 0)) == catalog_worker.identity(Entry(mode.S_IFDIR, 1048576))
    assert catalog_worker.identity(Entry(mode.S_IFREG, 0)) != catalog_worker.identity(Entry(mode.S_IFREG, 5))  # 파일 크기는 그대로 본다


def test_worker_reads_only_metadata_even_with_profile_and_partial_failure_is_raised(running, monkeypatch):
    _, _, logs = running
    payload = {'operation':'files','template':str(logs / '{날짜}'),'target_date':'20261006','profile':PROFILE,'pm':'Module1'}
    original_open = Path.open
    # -475: Windows에서 작업자는 확장 경로(\\?\)로 연다. 접두사를 떼고 비교해야 이 감시가 조용히 꺼지지 않는다
    def refuse(self, *args, **kwargs):
        if catalog.plain_path(self).is_relative_to(logs): raise AssertionError('Log content read')
        return original_open(self,*args,**kwargs)
    monkeypatch.setattr(Path,'open',refuse)
    result = catalog_worker.dispatch(payload)
    assert len(result['items']) == 4
    original_scandir = os.scandir
    class Partial:  # -510: 목록은 os.scandir로 폴더를 한 번 읽는다. 읽는 도중 실패하면 부분 목록이 아니라 오류다
        def __init__(self, path): self.path, self.inner = path, original_scandir(path)
        def __enter__(self):
            if catalog.plain_path(Path(self.path)) != logs / '20261006': return self.inner
            def entries():
                yield next(e for e in self.inner if e.name == 'notes.txt')
                raise PermissionError('PRIVATE_SYNTHETIC_PARTIAL_FAILURE')
            return entries()
        def __exit__(self, *exc): self.inner.close()
    monkeypatch.setattr(catalog.os,'scandir',Partial)
    with pytest.raises(PermissionError): catalog_worker.dispatch(payload)


@pytest.mark.parametrize('operation', ['files', 'dates'])
def test_path_removed_after_listing_asks_to_look_again_not_root_missing(running, monkeypatch, operation):
    # 로그 정리로 목록을 만든 직후 파일·날짜 폴더가 지워지면 기준 경로는 그대로다. 404 ROOT_NOT_FOUND가 아니라 다시 조회(changed)다
    _, _, logs = running
    payload = {'operation':operation, 'template':str(logs / '{날짜}'), 'target_date':'20261006', 'month':'202610',
               'profile':PROFILE, 'pm':'Module1'}
    name = 'list_files' if operation == 'files' else 'dated_paths'  # -549: dates 작업은 날짜와 stat을 함께 받는다
    original = getattr(catalog, name)
    def listed_then_removed(*args):
        result = original(*args)
        if operation == 'files':
            (logs / '20261006' / 'notes.txt').unlink()
        else:
            (logs / '20261007').rmdir()
        return result
    monkeypatch.setattr(catalog, name, listed_then_removed)
    assert catalog_worker.dispatch(payload) == {'changed': True}


def test_slow_worker_timeout_busy_cancellation_and_shutdown_leave_no_children(tmp_path, monkeypatch):
    slow = tmp_path / 'slow.py'
    slow.write_text('import sys,time\nsys.stdin.buffer.read()\ntime.sleep(60)\n',encoding='utf-8')
    monkeypatch.setattr(catalog_runner,'WORKER',slow)
    async def run():
        runner = CatalogRunner(timeout=.2, max_workers=1)
        with pytest.raises(ApiError) as failure: await runner.run({})
        assert failure.value.code == 'QUERY_BUDGET_EXCEEDED'
        assert runner.active == 0 and not runner.children
        runner.timeout = 30
        task = asyncio.create_task(runner.run({}))
        for _ in range(200):
            if runner.children: break
            await asyncio.sleep(.01)
        assert runner.children
        children = tuple(runner.children)
        with pytest.raises(ApiError) as failure: await runner.run({})
        assert failure.value.code == 'BUSY'
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert all(child.returncode is not None for child in children)
        assert not runner.children and runner.active == 0
        await runner.close()
        with pytest.raises(ApiError): await runner.run({})
    asyncio.run(run())


def test_disconnect_cancels_actual_child_and_cannot_publish_a_late_snapshot(running, tmp_path, monkeypatch):
    _, runtime, _ = running
    slow = tmp_path / 'slow.py'; slow.write_text('import sys,time\nsys.stdin.buffer.read()\ntime.sleep(60)\n',encoding='utf-8')
    monkeypatch.setattr(catalog_runner,'WORKER',slow)
    async def run():
        class Request:
            async def is_disconnected(self): return bool(runtime.catalog.runner.children)
        with pytest.raises(ApiError) as failure:
            await connected(Request(),runtime.catalog.listing(operation='files',module_id=MODULE,target_date='20261006',limit=1))
        assert failure.value.code == 'REQUEST_CANCELLED'
        assert not runtime.catalog.runner.children and not runtime.catalog.paging.snapshots
    asyncio.run(run())


def test_path_change_during_lookup_rejects_late_result_without_caching(running, monkeypatch):
    _, runtime, logs = running
    async def run():
        started, release = asyncio.Event(), asyncio.Event()
        async def delayed(_, **__):
            started.set(); await release.wait()
            return {'data':{'items':[], 'identity':[]}}
        monkeypatch.setattr(runtime.catalog.runner,'run',delayed)
        task = asyncio.create_task(runtime.catalog.listing(operation='files',module_id=MODULE,target_date='20261006',limit=1))
        await started.wait()
        settings,tag=runtime.settings.get();settings.modules[0].root.path_template=str(logs / 'different' / '{날짜}')
        runtime.settings.replace(settings,tag)
        release.set()
        with pytest.raises(ApiError) as failure: await task
        assert failure.value.code == 'CURSOR_STALE' and not runtime.catalog.paging.snapshots
    asyncio.run(run())


def test_request_boundaries_and_unknown_pm(running):
    client, _, _ = running
    error(files(client, unexpected='PRIVATE_SYNTHETIC'), 422, 'VALIDATION_ERROR')
    error(client.get('/api/modules/files',params=[('module_id',MODULE),('module_id',MODULE),('target_date','20261006')]),422,'VALIDATION_ERROR')
    error(client.request('GET','/api/modules/files',params={'module_id':MODULE,'target_date':'20261006'},content=b'{}'),422,'VALIDATION_ERROR')
    error(client.post('/api/modules/check',params={'module_id':MODULE},json={}),422,'VALIDATION_ERROR')
    error(client.get('/api/modules/files',headers={'X-Sherlog-Session':'wrong'}),401,'SESSION_REQUIRED')


def test_cancellation_while_os_creates_child_still_reaps_it(tmp_path, monkeypatch):
    slow = tmp_path / 'slow.py'; slow.write_text('import time\ntime.sleep(60)\n',encoding='utf-8')
    monkeypatch.setattr(catalog_runner,'WORKER',slow)
    original = asyncio.create_subprocess_exec
    async def run():
        created = asyncio.Event()
        children = []
        async def delayed(*args, **kwargs):
            process = await original(*args, **kwargs)
            children.append(process); created.set()
            await asyncio.sleep(.1)
            return process
        monkeypatch.setattr(asyncio,'create_subprocess_exec',delayed)
        runner = CatalogRunner()
        task = asyncio.create_task(runner.run({}))
        await created.wait(); task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert children[0].returncode is not None and not runner.children and runner.active == 0
    asyncio.run(run())


def test_snapshot_evicted_during_lookup_returns_stale_not_internal_error(running, monkeypatch):
    client, runtime, logs = running
    token = files(client, limit=1).json()['page']['next_cursor']
    data = catalog_worker.dispatch({'operation':'files','template':str(logs / '{날짜}'),'target_date':'20261006','profile':None,'pm':'Module1'})
    async def run():
        started, release = asyncio.Event(), asyncio.Event()
        async def delayed(_, **__):
            started.set(); await release.wait(); return {'data':data}
        monkeypatch.setattr(runtime.catalog.runner,'run',delayed)
        task = asyncio.create_task(runtime.catalog.listing(operation='files',module_id=MODULE,target_date='20261006',limit=1,cursor=token))
        await started.wait();runtime.catalog.paging.snapshots.clear();release.set()
        with pytest.raises(ApiError) as failure: await task
        assert failure.value.code == 'CURSOR_STALE'
    asyncio.run(run())


def test_cursor_cannot_cross_app_sessions(running):
    from api.catalog_paging import CatalogPaging
    client, runtime, _ = running
    token = files(client, limit=1).json()['page']['next_cursor']
    binding = next(iter(runtime.catalog.paging.snapshots.values())).binding
    with pytest.raises(ApiError) as failure:
        CatalogPaging().resolve(token,binding,1)
    assert failure.value.code == 'INVALID_CURSOR'


def test_shutdown_during_child_creation_waits_for_cleanup(tmp_path, monkeypatch):
    slow = tmp_path / 'slow.py';slow.write_text('import time\ntime.sleep(60)\n',encoding='utf-8')
    monkeypatch.setattr(catalog_runner,'WORKER',slow)
    original = asyncio.create_subprocess_exec
    async def run():
        created = asyncio.Event();children=[]
        async def delayed(*args,**kwargs):
            process=await original(*args,**kwargs);children.append(process);created.set()
            await asyncio.sleep(.1)
            return process
        monkeypatch.setattr(asyncio,'create_subprocess_exec',delayed)
        runner=CatalogRunner()
        task=asyncio.create_task(runner.run({}))
        await created.wait();await runner.close()
        assert task.cancelled() and children[0].returncode is not None
        assert not runner.children and not runner.tasks and runner.active==0
    asyncio.run(run())
