"""Read-only discovery uses the same scope and observations as normal baseline statistics."""
import pytest

from storage import encode_json
from test_baselines_api import prepared, request, valid
from test_profiles_api import profile, running
from test_executions_api import event, run

URL = '/api/normal-baselines/parameters'


def body():
    value = request()
    value.pop('items')
    return value


def parameters(runtime, *, conflict=False):
    def save(unit):
        run(unit, 'f1', execution_type='function', group=None, ordinal=2,
            start='2026-10-06T18:00:00.001', end='2026-10-06T18:00:00.090', attrs={})
        ids = []
        for name, pm, ts, owner, unit_name in [
            ('Pressure', 'Module1', '2026-10-06T18:00:00.020', 'f1', 'Pa'),
            ('Pressure', 'Module1', '2026-10-06T18:00:00.040', 'f1', 'kPa' if conflict else 'Pa'),
            ('Foreign', 'Module2', '2026-10-06T18:00:00.020', 'f1', 'V'),
            ('Outside', 'Module1', '2026-10-06T18:00:00.110', 'f1', 'V'),
            ('Unassigned', 'Module1', '2026-10-06T18:00:00.020', None, 'V'),
        ]:
            eid = event(unit, owner=owner, kind='param', ts=ts, attrs={'owner': 'sensor-A'})
            unit.execute('UPDATE parsed_event SET pm=?,params_json=? WHERE job_id=? AND event_id=?',
                         (pm, encode_json([{'name': name, 'value': 10.0, 'unit': unit_name}]), 'j1', eid))
            ids.append(eid)
        return ids
    return runtime.database.write(save)


def test_discovery_filters_like_calculation_and_does_not_save(prepared):
    client, runtime, _ = prepared
    ids = parameters(runtime)
    response = valid(client.post(URL, json=body()), 'BaselineParameters')
    assert response['total_candidates'] == 1 and not response['truncated']
    sensor = response['candidates'][0]
    assert sensor['key'] == 'param:sensor-A:Pressure'
    assert sensor['units'] == ['Pa']
    assert sensor['sample_count'] == sensor['observation_count'] == 1
    assert sensor['selectable'] and sensor['reason'] is None
    assert {r['event_id'] for r in sensor['sample_refs']} == set(ids[:2])
    creation = request(items=[dict(key=sensor['key'], occurrence=1, kind='parameter',
                                  unit=sensor['units'][0], range=dict(mode='percent', percent=5))])
    preview = valid(client.post('/api/normal-baselines/preview', json=creation), 'BaselinePreview')
    assert preview['items'][0]['mean'] == 10
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM normal_baseline') == 0


def test_conflicting_units_remain_visible_but_are_not_auto_selectable(prepared):
    client, runtime, _ = prepared
    parameters(runtime, conflict=True)
    sensor = valid(client.post(URL, json=body()), 'BaselineParameters')['candidates'][0]
    assert sensor['units'] == ['Pa', 'kPa']
    assert not sensor['selectable'] and sensor['reason'] == 'unit_conflict'


def test_empty_parameters_is_a_successful_empty_result(prepared):
    client, _, _ = prepared
    result = valid(client.post(URL, json=body()), 'BaselineParameters')
    assert result['candidates'] == [] and result['total_candidates'] == 0


@pytest.mark.parametrize('field,value', [('recipe', 'foreign'), ('profile_version', 'absent')])
def test_discovery_validates_requested_scope(prepared, field, value):
    client, _, _ = prepared
    data = body(); data[field] = value
    assert client.post(URL, json=data).status_code in (404, 409)


def test_discovery_rejects_duplicate_or_no_included_samples(prepared):
    client, _, _ = prepared
    data = body(); data['samples'] *= 2
    assert client.post(URL, json=data).status_code == 422
    data = body(); data['samples'][0]['included'] = False
    assert client.post(URL, json=data).status_code == 422


def test_read_budget_failure_is_explicit_not_an_empty_list(prepared, monkeypatch):
    client, runtime, _ = prepared
    parameters(runtime)
    monkeypatch.setattr('api.baseline_parameters.MAX_EVENTS', 1)
    response = client.post(URL, json=body())
    assert response.status_code == 503
    assert response.json()['error']['code'] == 'QUERY_BUDGET_EXCEEDED'


@pytest.mark.parametrize(('source_file', 'state', 'failure', 'allowed'), [
    ('20261006/submodule_17.log', 'failed', 'FILE_TOO_LARGE', True),
    ('20261006/submodule_19.log', 'failed', 'FILE_TOO_LARGE', True),
    ('20261006/submodule_18.log', 'failed', 'FILE_TOO_LARGE', False),
    ('20261007/submodule_00.log', 'failed', 'FILE_TOO_LARGE', True),
    ('20261006/submodule.log', 'failed', 'FILE_TOO_LARGE', False),
    ('20261006/submodule_24.log', 'failed', 'FILE_TOO_LARGE', False),
    ('unknown/submodule_19.log', 'failed', 'FILE_TOO_LARGE', False),
    ('20261006/submodule_19.log', 'failed', 'FILE_PARSE_FAILED', False),
    ('20261006/submodule_19.log', 'parsed', None, False),
])
def test_oversize_file_must_be_outside_the_sample_window(prepared, source_file, state, failure, allowed):
    client, runtime, _ = prepared
    ids = parameters(runtime)

    def add_file(unit):
        value = profile(version=2)
        value['status'] = 'approved'
        value['log_types'][1]['file_patterns'].append(r'^submodule_(?P<hour>\d{2})\.log$')
        unit.execute("INSERT INTO parsing_profile(profile_version,profile_json) VALUES ('synthetic-v2',?)",
                     (encode_json(value),))
        unit.execute("UPDATE analysis_job SET profile_version='synthetic-v2' WHERE job_id='j1'")
        unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,
            mtime,read_offset,line_count,parse_stats_json) VALUES ('j1','skipped','Module1',?,'submodule',?,0,0,0,?)''',
            (source_file, 10 * 1024 * 1024, encode_json({'state': state, 'error': failure})))

    runtime.database.write(add_file)
    discovery = client.post(URL, json={**body(), 'profile_version': 'synthetic-v2'})
    preview = client.post('/api/normal-baselines/preview', json={**request(), 'profile_version': 'synthetic-v2'})
    if allowed:
        sensor, = valid(discovery, 'BaselineParameters')['candidates']
        assert {ref['event_id'] for ref in sensor['sample_refs']} == set(ids[:2])
        assert valid(preview, 'BaselinePreview')['items'][0]['mean'] == 100
        return

    for response in (discovery, preview):
        assert response.status_code == 409, response.text
        error = response.json()['error']
        assert error['code'] == 'BASELINE_SAMPLE_INVALID'
        assert error['details'] == [{'field': 'samples', 'reason': 'required_file_incomplete'}]
