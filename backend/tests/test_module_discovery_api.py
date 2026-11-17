"""Unregistered HTTP discovery uses actual isolated DATA, preserving its result."""
import pytest
from jsonschema import Draft202012Validator

from api import catalog_service, module_discovery_worker
from parsing.catalog import discover_modules
from parsing.profile import ParsingProfile
from test_catalog_api import running, error, CONTRACT, ROOT
from test_discover_modules import make_site


PROFILE=ParsingProfile.model_validate_json((ROOT/'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))


def discover(client, selected, **options):
    return client.post('/api/modules/discover',json={'selected_path':str(selected),**options})


def test_unregistered_real_worker_matches_data_and_never_registers(running,tmp_path):
    client,runtime,_=running
    settings,_=runtime.settings.get()
    settings.modules=[];settings.default_module_id=None
    runtime.settings.store.save(settings)
    before=client.get('/api/settings').json()
    base=make_site(tmp_path/'EQLog',{'20261006':{'PM1':'Module1','PM2':'Module2'},'20261007':{'PM1':'Module1'}})
    response=discover(client,base)
    assert response.status_code==200,response.text
    assert response.json()==discover_modules(str(base),PROFILE)
    assert response.headers['cache-control']=='no-store'
    Draft202012Validator({'$ref':'#/components/schemas/ModuleDiscoveryResult','components':CONTRACT['components']}).validate(response.json())
    assert client.get('/api/settings').json()==before
    assert not runtime.catalog.runner.children and runtime.catalog.runner.active==0


def test_date_recent_and_date_folder_selection(running,tmp_path):
    client,_,_=running
    base=make_site(tmp_path/'EQLog',{'20250101':{'PM1':'Module1'},'20261006':{'PM2':'Module2'},'20261007':{'PM3':'Module3'}})
    for selected,options in ((base,{'recent':2}),(base,{'target_date':'20250101'}),(base,{'target_date':None}),(base/'20261006',{})):
        response=discover(client,selected,**options)
        assert response.status_code==200,response.text
        assert response.json()==discover_modules(str(selected),PROFILE,**options)
    assert discover(client,base,recent=1).json()['scanned_dates']==['20261007']


@pytest.mark.parametrize('state',['no_dates','no_modules','date_missing'])
def test_empty_candidates_are_successful_states(running,tmp_path,state):
    client,_,_=running
    base=tmp_path/'empty';base.mkdir()
    if state!='no_dates':(base/'20261006').mkdir()
    options={'target_date':'20261005'} if state=='date_missing' else {}
    response=discover(client,base,**options)
    assert response.status_code==200 and response.json()['state']==state
    assert response.json()['modules']==[]


def test_default_uses_thirty_most_recent_folders_not_thirty_days(running,tmp_path):
    client,_,_=running
    base=tmp_path/'EQLog';base.mkdir()
    for year in range(1980,2012):(base/f'{year}0101').mkdir()
    data=discover(client,base).json()
    assert data['scanned_dates']==[f'{year}0101' for year in range(1982,2012)]
    assert data['date_count']==32 and data['state']=='no_modules'


def test_missing_path_returns_real_worker_404(running,tmp_path):
    client,_,_=running
    error(discover(client,tmp_path/'missing'),404,'ROOT_NOT_FOUND')


@pytest.mark.parametrize('failure,kind,status,code',[
    (FileNotFoundError,'missing',404,'ROOT_NOT_FOUND'),
    (PermissionError,'denied',403,'ROOT_ACCESS_DENIED'),
    (ValueError,'unavailable',503,'ROOT_UNAVAILABLE'),
    (NotADirectoryError,'unavailable',503,'ROOT_UNAVAILABLE'),
    (RuntimeError,'unavailable',503,'ROOT_UNAVAILABLE')])
def test_worker_exception_codes_and_http_redaction(running,tmp_path,monkeypatch,failure,kind,status,code):
    client,runtime,_=running
    def fail(_):raise failure('PRIVATE_SYNTHETIC_PATH_AND_TOKEN')
    monkeypatch.setattr(module_discovery_worker,'discover',fail)
    output=module_discovery_worker.respond({'selected_path':str(tmp_path)})
    assert output=={'error':kind}
    async def run(data,*,worker=None,timeout=None):
        assert worker==catalog_service.DISCOVERY_WORKER and timeout==catalog_service.DISCOVERY_TIMEOUT_S
        return output
    monkeypatch.setattr(runtime.catalog.runner,'run',run)
    error(discover(client,tmp_path),status,code)


@pytest.mark.parametrize('values',[
    {},{'selected_path':''},{'selected_path':'relative/path'},
    {'selected_path':'https://PRIVATE_SYNTHETIC/path'},
    {'selected_path':'D:/MOCK/logs'}, {'selected_path':'D:/{날짜}/PM1'},
    {'target_date':'20260230'},{'target_date':'2026-10-06'},
    {'recent':0},{'recent':-1},{'recent':True},{'recent':1.5},{'recent':'30'},{'recent':None},
    {'module_id':'not-required'},{'profile_version':'not-an-input'}])
def test_invalid_inputs_are_rejected_before_worker(running,tmp_path,monkeypatch,values):
    client,runtime,_=running
    async def unexpected(*args,**kwargs):pytest.fail('must validate before child process')
    monkeypatch.setattr(runtime.catalog.runner,'run',unexpected)
    body={'selected_path':str(tmp_path),**values} if values else {}
    response=client.post('/api/modules/discover',json=body)
    error(response,422,'VALIDATION_ERROR')


def test_session_and_query_rules(running,tmp_path):
    client,_,_=running
    error(client.post('/api/modules/discover?module_id=bad',json={'selected_path':str(tmp_path)}),422,'VALIDATION_ERROR')
    error(client.post('/api/modules/discover',json={'selected_path':str(tmp_path)},headers={'X-Sherlog-Session':'wrong'}),401,'SESSION_REQUIRED')


def test_timeout_kills_and_reaps_discovery_child(running,tmp_path,monkeypatch):
    client,runtime,_=running
    worker=tmp_path/'slow_worker.py';worker.write_text('import time\ntime.sleep(30)\n',encoding='utf-8')
    monkeypatch.setattr(catalog_service,'DISCOVERY_WORKER',worker)
    monkeypatch.setattr(catalog_service,'DISCOVERY_TIMEOUT_S',.2)  # -563: discovery has its own limit
    error(discover(client,tmp_path),503,'QUERY_BUDGET_EXCEEDED')
    assert runtime.catalog.runner.active==0 and not runtime.catalog.runner.children
