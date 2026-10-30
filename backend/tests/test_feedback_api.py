"""User judgments append atomically; synthetic code evidence/AI remain frozen."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading

from jsonschema import Draft202012Validator
import pytest

from api.errors import ApiError
from storage import encode_json
from test_profiles_api import running, error, CONTRACT
from test_executions_api import seed, run, valid
from test_incidents_api import candidate, analysis

BASE = '/api/jobs/j1/incidents'
URL = BASE + '/i1/feedback'


@pytest.fixture
def stored(running):
    client, runtime, day = running
    seed(runtime, day)
    runtime.database.write(lambda u: run(u))
    runtime.database.write(candidate)
    return client, runtime, day


def send(client, action='confirmed', **values):
    return client.post(URL, json={'action': action, **values})


def accepted(response):
    assert response.status_code == 201, response.text
    Draft202012Validator({'$ref':'#/components/schemas/Feedback','components':CONTRACT['components']}).validate(response.json())
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['location'].startswith(BASE + '/i1#feedback-')
    return response.json()


def history(runtime):
    with runtime.database.reader() as u:
        return json.loads(u.scalar("SELECT feedback_json FROM incident WHERE job_id='j1' AND incident_id='i1'"))


def frozen(runtime):
    with runtime.database.reader() as u:
        return {table:u.fetchall('SELECT * FROM ' + table + ' ORDER BY 1,2') for table in (
            'analysis_job','log_file','parsed_event','execution','event_link','incident_evidence','ai_analysis')}


def test_append_judgments_server_time_and_originals_survive(stored, monkeypatch):
    client, runtime, day = stored
    runtime.database.write(lambda u: analysis(u, 'a'))
    before = frozen(runtime)
    source = (day / 'sequence.log').read_bytes()
    monkeypatch.setattr('api.feedback_service.now', lambda:'2026-10-30T00:00:01Z')
    for action, values in [('confirmed',{}),('irrelevant',{}),('note',{'note':'  확인한 메모\n두 번째 줄  '})]:
        value = accepted(send(client, action, **values))
        assert value['created_at'] == '2026-10-30T00:00:01Z'
        assert value['analysis_id'] is value['before'] is value['after'] is None
    assert len(history(runtime)) == 3
    assert history(runtime)[-1]['note'] == '확인한 메모\n두 번째 줄'
    detail = valid(client.get(BASE + '/i1'), 'IncidentDetail')
    assert detail['incident']['feedback'] == history(runtime)
    assert detail['incident']['classification'] == 'core_error'
    assert frozen(runtime) == before
    assert (day / 'sequence.log').read_bytes() == source
    assert client.get(client.post(URL,json={'action':'confirmed'}).headers['location']).status_code == 200


@pytest.mark.parametrize('status', ['completed','failed','cancelled'])
def test_terminal_partial_results_accept_judgments(stored, status):
    client, runtime, _ = stored
    runtime.database.write(lambda u:u.execute('UPDATE analysis_job SET status=? WHERE job_id=\'j1\'',(status,)))
    accepted(send(client))
    assert len(history(runtime)) == 1


@pytest.mark.parametrize('status', ['queued','parsing','analyzing'])
def test_active_work_rejects_append_without_mutation(stored, status):
    client, runtime, _ = stored
    def save(u):
        u.execute('UPDATE analysis_job SET status=?,finished_at=NULL,started_at=? WHERE job_id=\'j1\'',
                  (status,None if status == 'queued' else '2026-10-30T00:00:00Z'))
    runtime.database.write(save)
    error(send(client),409,'JOB_ACTIVE')
    assert history(runtime) == []


@pytest.mark.parametrize('body', [
    {}, {'action':'other'}, {'action':'note'}, {'action':'note','note':None},
    {'action':'note','note':''}, {'action':'note','note':' \n\t'},
    {'action':'note','note':1}, {'action':'note','note':'가'*2001},
    {'action':'confirmed','note':''}, {'action':'confirmed','classification':'anomaly'},
    {'action':'classification_override','classification':'anomaly'},
    {'action':'classification_override','analysis_id':'a'},
    {'action':'classification_override','analysis_id':None,'classification':'anomaly'},
    {'action':'classification_override','analysis_id':'a','classification':'normal'},
    {'action':'confirmed','analysis_id':''}, {'action':'confirmed','created_at':'PRIVATE_MARKER'},
    {'action':'confirmed','before':'core_error'}, {'action':'confirmed','after':'anomaly'},
])
def test_invalid_requests_preserve_history_and_use_common_errors(stored, body):
    client, runtime, _ = stored
    error(client.post(URL,json=body),422,'VALIDATION_ERROR')
    assert history(runtime) == []


def test_optional_nulls_and_nonempty_note_limit(stored):
    client, _, _ = stored
    accepted(send(client,note=None,analysis_id=None,classification=None))
    assert len(accepted(send(client,'note',note='가'*2000))['note']) == 2000


def test_override_before_after_follows_each_target_without_changing_latest_ai(stored):
    client, runtime, _ = stored
    runtime.database.write(lambda u:analysis(u,'a'))
    first = accepted(send(client,'classification_override',analysis_id='a',classification='anomaly'))
    assert (first['before'],first['after']) == ('core_error','anomaly')
    runtime.database.write(lambda u:analysis(u,'b',classification='related_alarm',requested='2026-10-30T00:00:00Z'))
    second = accepted(send(client,'classification_override',analysis_id='b',classification='reference_alarm'))
    assert (second['before'],second['after']) == ('related_alarm','reference_alarm')
    third = accepted(send(client,'classification_override',analysis_id='a',classification='reference_alarm'))
    assert (third['before'],third['after']) == ('anomaly','reference_alarm')
    summary = client.get(BASE).json()['items'][0]
    assert (summary['classification'],summary['classification_analysis_id']) == ('related_alarm','b')
    with runtime.database.reader() as u:
        assert json.loads(u.scalar("SELECT response_json FROM ai_analysis WHERE analysis_id='a'"))['classification'] == 'core_error'
    assert len(history(runtime)) == 3


@pytest.mark.parametrize('change', ['missing','queued','running','failed','cancelled','unvalidated','old_version','explanation','no_classification','other_incident','other_job'])
def test_override_requires_valid_same_incident_selection(stored, change):
    client, runtime, day = stored
    if change not in ('missing','other_job','other_incident'):
        values = {}
        if change in ('queued','running','failed','cancelled'): values['status'] = change
        if change == 'unvalidated': values['validation'] = {}
        if change == 'old_version': values['validation'] = dict(schema='passed',citations='passed',numbers='passed',claims='passed',evidence_version='old')
        if change == 'explanation': values['purpose'] = 'explanation'
        if change == 'no_classification': values['classification'] = None
        runtime.database.write(lambda u:analysis(u,'a',**values))
    elif change == 'other_incident':
        runtime.database.write(lambda u:candidate(u,'other'))
        runtime.database.write(lambda u:analysis(u,'a',incident='other'))
    elif change == 'other_job':
        seed(runtime,day,job='other')
        runtime.database.write(lambda u:run(u,job='other'))
        runtime.database.write(lambda u:candidate(u,job='other'))
        runtime.database.write(lambda u:analysis(u,'a',job='other'))
    error(send(client,'classification_override',analysis_id='a',classification='anomaly'),409,'FEEDBACK_ANALYSIS_INVALID')
    assert history(runtime) == []


def test_nonoverride_analysis_reference_is_also_validated_and_can_annotate_explanation(stored):
    client, runtime, _ = stored
    error(send(client,'note',analysis_id='missing',note='확인'),409,'FEEDBACK_ANALYSIS_INVALID')
    runtime.database.write(lambda u:analysis(u,'a',purpose='explanation',classification=None))
    value = accepted(send(client,'note',analysis_id='a',note='설명 검토'))
    assert value['analysis_id'] == 'a' and value['before'] is value['after'] is None


def test_consecutive_normalized_retry_is_idempotent_but_intervening_judgment_is_preserved(stored):
    client, runtime, _ = stored
    first = send(client,'note',note=' 검토 완료 ')
    second = send(client,'note',note='검토 완료')
    assert accepted(first) == accepted(second)
    assert first.headers['location'] == second.headers['location']
    assert len(history(runtime)) == 1
    accepted(send(client,'irrelevant'))
    accepted(send(client,'note',note='검토 완료'))
    assert [r['action'] for r in history(runtime)] == ['note','irrelevant','note']


@pytest.mark.parametrize('same',[True,False])
def test_concurrent_append_and_duplicate_click_do_not_lose_records(stored, same):
    client, runtime, _ = stored
    gate = threading.Barrier(2)
    def add(i):
        gate.wait(timeout=5)
        return send(client,'note',note='같은 메모' if same else f'메모 {i}')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(add,(1,2)))
    for response in results: accepted(response)
    assert len(history(runtime)) == (1 if same else 2)
    if same:
        assert results[0].json() == results[1].json()
    else:
        assert {r['note'] for r in history(runtime)} == {'메모 1','메모 2'}


def test_concurrent_overrides_form_a_serial_before_after_chain(stored):
    client, runtime, _ = stored
    runtime.database.write(lambda u:analysis(u,'a'))
    gate = threading.Barrier(2)
    def add(classification):
        gate.wait(timeout=5)
        return send(client,'classification_override',analysis_id='a',classification=classification)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(add,('anomaly','reference_alarm')))
    for response in results: accepted(response)
    entries = history(runtime)
    assert len(entries) == 2 and entries[0]['before'] == 'core_error'
    assert entries[1]['before'] == entries[0]['after']


def test_snapshot_failure_and_response_budget_roll_back_append(stored, monkeypatch):
    client, runtime, _ = stored
    original = runtime.feedback._validate_snapshot
    def fail(*args): raise ApiError(500,'FEEDBACK_FAILED','합성 실패')
    monkeypatch.setattr(runtime.feedback,'_validate_snapshot',fail)
    error(send(client,'note',note='보존'),500,'FEEDBACK_FAILED')
    assert history(runtime) == []
    monkeypatch.setattr(runtime.feedback,'_validate_snapshot',original)
    detail = client.get(BASE + '/i1').json()
    runtime.incidents.budget.max_response_bytes = len(json.dumps(detail,ensure_ascii=False,separators=(',',':')).encode()) + 20
    error(send(client,'note',note='가'*2000),503,'QUERY_BUDGET_EXCEEDED')
    assert history(runtime) == []
    assert client.get(BASE + '/i1').status_code == 200


def test_maximum_history_keeps_duplicate_retry_and_preserves_previous_records(stored):
    client, runtime, _ = stored
    runtime.feedback.max_entries = 1
    first = accepted(send(client))
    assert accepted(send(client)) == first
    error(send(client,'irrelevant'),409,'FEEDBACK_LIMIT_REACHED')
    assert history(runtime) == [first]


def test_no_evidence_or_corrupt_saved_feedback_cannot_be_extended(stored):
    client, runtime, _ = stored
    runtime.database.write(lambda u:candidate(u,'broken',evidence=False))
    error(client.post(BASE+'/broken/feedback',json={'action':'confirmed'}),500,'INCIDENT_EVIDENCE_INVALID')
    runtime.database.write(lambda u:u.execute("UPDATE incident SET feedback_json='[{}]' WHERE incident_id='i1'"))
    error(send(client),500,'INCIDENT_EVIDENCE_INVALID')
    assert history(runtime) == [{}]


def test_feedback_keeps_code_caches_and_incident_cursor_and_allows_csv_lease(stored):
    client, runtime, _ = stored
    runtime.database.write(lambda u:candidate(u,'i2'))
    valid(client.get('/api/jobs/j1/summary'),'JobSummary')
    assert client.get('/api/jobs/j1/timeline/overview',params={'execution_id':'p1'}).status_code == 200
    cached = dict(runtime.executions.cache)
    minimap = dict(runtime.timeline.overviews.cache)
    cursor = client.get(BASE,params={'limit':1}).json()['page']['next_cursor']
    with runtime.database.job_lease('j1'):
        accepted(send(client,'note',note='원문 내보내는 중 검토'))
    assert runtime.executions.cache == cached and runtime.timeline.overviews.cache == minimap
    assert client.get(BASE,params={'limit':1,'cursor':cursor}).status_code == 200


def test_feedback_and_delete_are_writer_serialized(stored):
    client, runtime, _ = stored
    accepted(send(client))
    assert client.delete('/api/jobs/j1').status_code == 204
    error(send(client,'note',note='삭제 후'),404,'RESOURCE_NOT_FOUND')


def test_pending_ai_is_not_cancelled_or_reclassified_by_feedback(stored):
    client, runtime, _ = stored
    runtime.database.write(lambda u:analysis(u,'a',status='running'))
    before = frozen(runtime)
    accepted(send(client))
    assert frozen(runtime) == before


def test_bad_query_missing_incident_and_query_budget_preserve_history(stored):
    client, runtime, _ = stored
    error(client.post(URL+'?unexpected=1',json={'action':'confirmed'}),422,'VALIDATION_ERROR')
    error(client.post(BASE+'/missing/feedback',json={'action':'confirmed'}),404,'RESOURCE_NOT_FOUND')
    runtime.incidents.budget.query_seconds = 0
    error(send(client),503,'QUERY_BUDGET_EXCEEDED')
    assert history(runtime) == []
