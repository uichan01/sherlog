"""HTTP -> owned Toby worker -> stored result, with a local mock model server."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

import pytest

from api.toby_provider import TobyProvider
from test_analyses_api import BASE, finish
from test_toby_bridge import prepared, base_prepared
from test_profiles_api import running


@contextmanager
def model_server(*, gate=None, enriched_finding=False, search=False, headers=False,
                 invalid_relation=None):
    calls = []
    entered = threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            value = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if headers:
                value['_test_authorization'] = self.headers.get('Authorization')
            calls.append(value)
            entered.set()
            if gate is not None:
                gate.wait(15)
            if len(calls) == 1:
                answer = (dict(phase='search', requests=[dict(tool='get_process_inventory')], reason='Inspect process')
                          if search else dict(phase='finish', requests=[], reason='No more evidence'))
            else:
                document = json.loads(value['messages'][1]['content'].split('\n[PREVIOUS ANSWER]')[0])
                eid = document['anchor']['id']
                answer = dict(primary_event_id=eid, findings=[dict(event_id=eid, evidence_event_ids=[eid],
                    observation_status='directly_observed', incident_relation='plausible', recovery_status='unknown',
                    description='Test observation')], physical_cause_confirmed=False, limitations=['Synthetic model'],
                    roles=dict(first_observed_signal_id=eid, last_observed_event_id=None,
                        abort_observation_event_ids=[], parallel_context_event_ids=[], cause_status='unknown'))
                if enriched_finding:
                    other = next(e['id'] for e in document['boundary_events'] if e['id'] != eid)
                    answer['findings'][0].update(counter_event_ids=[other], relation_reason='Observed counter evidence')
                    answer['findings'].append(dict(event_id=other, evidence_event_ids=[],
                        observation_status='directly_observed', incident_relation='not_established',
                        recovery_status='unknown', description='Separate observed activity'))
                if invalid_relation:
                    answer['findings'][0]['recovery_status'] = (
                        'unknown' if invalid_relation == 'unrepairable' else 'recovered')
                    answer['findings'][0]['incident_relation'] = (
                        'recovered' if invalid_relation == 'unrepairable' or len(calls) == 2
                        else 'not_established')
            body = json.dumps(dict(usage=dict(prompt_tokens=20, completion_tokens=10), model='test',
                choices=[dict(finish_reason='stop', message=dict(content=json.dumps(answer)))])).encode()
            try:
                self.send_response(200); self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/v1', calls, entered
    finally:
        if gate is not None:
            gate.set()
        server.shutdown(); server.server_close(); thread.join(2)


def configure(runtime, url, counter=None):
    runtime.analyses.provider = TobyProvider(base_url=url, model='test',
        count_tokens=counter or (lambda model, messages: 20), tokenizer_version='synthetic-test-only', rounds=1)


def test_toby_request_is_saved_and_read_without_private_prompts(prepared):
    client, runtime, _ = prepared
    with model_server() as (url, calls, _):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        assert accepted.status_code == 202, accepted.text
        value = finish(client, accepted.headers['location'])
    assert value['response']['engine'] == 'toby'
    assert value['response']['toby']['sources'][0]['job_id'] == 'j1'
    assert value['validation']['evidence_version'] == 'toby-v1'
    assert value['validation']['claims'] == 'not_checked'
    assert value['response']['usage'] == dict(input_tokens=40, output_tokens=20)
    assert len(calls) == 2
    history = value['response']['toby']['retrieval_history']
    assert history['model_calls'] == 2 and history['tool_calls'] == 0
    assert history['calls'] == [] and history['model_visible_raw_count'] > 0
    assert 'private_prompt_audit' not in json.dumps(value)
    with runtime.database.reader() as unit:
        stored = json.loads(unit.scalar('SELECT input_json FROM ai_analysis WHERE analysis_id=?', (value['analysis_id'],)))
    assert len(stored['toby_private_result']['private_prompt_audit']) == 2
    assert stored['search_memory_version'] == 'observed-search-memory-v1'
    assert stored['search_ledger'] is True
    history = client.get(BASE).json()
    assert history['items'][0]['status'] == 'completed'
    feedback_url = '/api/jobs/j1/incidents/i1/feedback'
    note = client.post(feedback_url, json=dict(action='note', analysis_id=value['analysis_id'], note='Reviewed Toby result'))
    assert note.status_code == 201, note.text
    override = client.post(feedback_url, json=dict(action='classification_override',
        analysis_id=value['analysis_id'], classification='anomaly'))
    assert override.status_code == 409
    runtime.database.write(lambda unit: unit.execute("UPDATE ai_analysis SET validation_json=json_set(validation_json,'$.roles','failed') WHERE analysis_id=?",
                                                     (value['analysis_id'],)))
    invalid = client.post(feedback_url, json=dict(action='confirmed', analysis_id=value['analysis_id']))
    assert invalid.status_code == 409


def test_recovered_finding_in_relation_field_keeps_recovery_and_uses_unknown_relation(prepared):
    client, runtime, _ = prepared
    with model_server(invalid_relation='once') as (url, calls, _):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        assert accepted.status_code == 202, accepted.text
        value = finish(client, accepted.headers['location'])
    assert len(calls) == 2  # search, final answer; safe normalization needs no new model call
    assert value['status'] == 'completed'
    finding = value['response']['toby']['findings'][0]
    assert finding['incident_relation'] == 'not_established'
    assert finding['recovery_status'] == 'recovered'
    with runtime.database.reader() as unit:
        stored = json.loads(unit.scalar('SELECT input_json FROM ai_analysis WHERE analysis_id=?',
                                        (value['analysis_id'],)))
    result = stored['toby_private_result']
    assert any('recovered_relation' in warning for warning in result['normalization_warnings'])
    assert any('incident_relation' in issue for issue in result['raw_schema_issues'])


def test_repeated_invalid_relation_is_not_published(prepared):
    client, runtime, _ = prepared
    with model_server(invalid_relation='unrepairable') as (url, calls, _):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        assert accepted.status_code == 202, accepted.text
        value = finish(client, accepted.headers['location'], status='failed')
    assert len(calls) == 3
    assert value['status'] == 'failed'
    assert value['response'] is None
    assert value['error_message'].startswith('AI_RESPONSE_INVALID')
    with runtime.database.reader() as unit:
        stored = json.loads(unit.scalar('SELECT input_json FROM ai_analysis WHERE analysis_id=?',
                                        (value['analysis_id'],)))
    result = stored['toby_private_result']
    assert result['status'] == 'INVALID_SCHEMA'
    assert any('incident_relation' in issue for issue in result['schema_issues'])


def test_toby_executed_tool_history_survives_api_storage_and_legacy_reads(prepared):
    client, runtime, _ = prepared
    with model_server(search=True) as (url, calls, _):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        value = finish(client, accepted.headers['location'])
    history = value['response']['toby']['retrieval_history']
    assert history['model_calls'] == len(calls) == 2
    assert history['tool_calls'] == 1
    assert history['calls'][0]['tool'] == 'get_process_inventory'
    assert history['calls'][0]['status'] == 'succeeded'
    assert history['calls'][0]['rows_scanned'] > 0
    final_input = json.loads(calls[-1]['messages'][1]['content'])
    assert final_input['search_memory']['version'] == 'observed-search-memory-v1'
    assert final_input['search_history'][0]['tool_observations'][0]['tool'] == 'get_process_inventory'
    assert not history['stopped_by_model']  # Final answer followed the one-round search budget.
    assert client.get(accepted.headers['location']).json()['response']['toby']['retrieval_history'] == history
    assert 'private_prompt_audit' not in json.dumps(value)
    # Already stored responses need no migration and no extra LLM call.
    runtime.database.write(lambda unit: unit.execute(
        "UPDATE ai_analysis SET response_json=json_remove(response_json,'$.toby.retrieval_history') WHERE analysis_id=?",
        (value['analysis_id'],)))
    older = client.get(accepted.headers['location'])
    assert older.status_code == 200 and older.json()['status'] == 'completed'
    assert older.json()['response']['toby']['retrieval_history'] is None


def test_toby_enriched_findings_preserve_reason_and_validate_counter_sources(prepared):
    from api.analysis_models import TobyExplanation
    from pydantic import ValidationError
    client, runtime, _ = prepared
    with model_server(enriched_finding=True) as (url, _, _):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        value = finish(client, accepted.headers['location'])
    detail = value['response']['toby']
    finding = detail['findings'][0]
    assert finding['relation_reason'] == 'Observed counter evidence'
    assert finding['counter_event_ids']
    assert set(finding['counter_event_ids']) <= {item['event_id'] for item in detail['sources']}
    assert client.get(accepted.headers['location']).json()['response']['toby'] == detail
    detail['findings'][0]['counter_event_ids'] = ['unknown-counter-source']
    with pytest.raises(ValidationError):
        TobyExplanation.model_validate(detail)


def test_toby_cancel_terminates_model_worker(prepared):
    client, runtime, _ = prepared
    with model_server(gate=threading.Event()) as (url, _, entered):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        assert entered.wait(5)
        duplicate = client.post(BASE, json=dict(purpose='explanation'))
        assert duplicate.status_code == 409
        location = accepted.headers['location']
        assert client.post(location + '/cancel').status_code == 202
        finish(client, location, 'cancelled')
    assert not runtime.analyses.owned


def test_toby_reports_actual_search_stage_while_model_is_waiting(prepared):
    client, runtime, _ = prepared
    gate = threading.Event()
    with model_server(gate=gate, search=True) as (url, _, entered):
        configure(runtime, url)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        assert accepted.status_code == 202
        assert entered.wait(5)
        location = accepted.headers['location']
        progress = None
        for _ in range(100):
            progress = client.get(location).json().get('progress')
            if progress and progress['stage'] == 'searching' and progress['percent'] >= 20:
                break
            time.sleep(.02)
        assert progress is not None
        assert progress['stage'] == 'searching'
        assert progress['round'] == 1
        assert progress['total_rounds'] == 1
        gate.set()
        completed = finish(client, location)
        assert completed['status'] == 'completed'
        assert completed['progress'] is None


def test_toby_token_budget_rejects_before_model_network(prepared):
    client, runtime, _ = prepared
    with model_server() as (url, calls, _):
        configure(runtime, url, counter=lambda model, messages: 30000)
        accepted = client.post(BASE, json=dict(purpose='explanation'))
        value = finish(client, accepted.headers['location'], 'failed')
    assert not calls
    assert value['response'] is None


def test_toby_does_not_claim_selection_support(prepared):
    client, runtime, _ = prepared
    configure(runtime, 'http://127.0.0.1:1')
    response = client.post(BASE, json=dict(purpose='selection'))
    assert response.status_code == 409
    assert response.json()['error']['code'] == 'PURPOSE_NOT_SUPPORTED'
