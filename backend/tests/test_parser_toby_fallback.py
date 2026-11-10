"""Unknown error bodies and unpositioned rows must survive the service boundary."""
import json

import pytest

from ai.toby.input_quality import TobyInputError, read_quality
from ai.toby.native_bridge import build_corpus, build_snapshot
from api.analysis_models import AnalysisResponse
from api.toby_response import verify_stored_sources
from parsing.engine import parse_sample_lines
from parsing.models import Level
from parsing.profile import MessageRule
from test_profile_unseen_messages import normal_only
from test_incidents import e, func, build
from test_toby_api import model_server, configure
from test_toby_bridge import prepared, base_prepared
from test_profiles_api import running
from test_analyses_api import BASE, finish
from test_executions_api import event


@pytest.mark.parametrize('kind,message,attrs,basis', [
    (None, 'ERROR [NEW_CODE] controller timed out', {}, 'explicit_error_prefix'),
    ('param', 'Controller ERROR code: 77', {}, 'error_status_field'),
    ('info', 'Controller response delayed', {'observed_header_level':'ERROR'}, 'mapped_header_error'),
])
def test_successful_execution_keeps_independent_error_candidate(kind, message, attrs, basis):
    row = e(2, kind or 'info', 10, sub='Submodule3', level='INFO', message=message, attrs=attrs)
    row.event_type = kind
    candidates = build(func(1, 0, row))
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.metrics['rule_id'] == 'error_signal_candidate'
    assert candidate.metrics['signal_basis'] == basis and candidate.metrics['review_required']
    assert candidate.metrics['parsed_event_type'] == kind
    assert dict(candidate.evidence)['submodule:2'] == 'trigger'
    assert row.event_type == kind  # No rewrite of the DATA parse result.
    aborted = build(func(1, 0, row, status='ABORTED'))
    assert len(aborted) == 1 and aborted[0].metrics['rule_id'] == 'function_aborted'
    assert dict(aborted[0].evidence)['submodule:2'] == 'related'


def test_marker_is_not_a_broad_keyword_or_unapproved_header_guess():
    for message in ('No ERROR occurred', 'Previous ERROR code was cleared', 'error_count: 0'):
        assert build(func(1, 0, e(2,'info',10,sub='Submodule3',message=message))) == []
    assert build(func(1, 0, e(2,'info',10,sub='Submodule3',message='delayed',attrs={'code_level':'E'}))) == []
    sequence = e(1,'info',10,log_type='sequence',message='ERROR : New fault')
    sequence.event_type = None
    assert build([sequence])[0].metrics['rule_id'] == 'error_signal_candidate'


def test_mapped_severity_survives_numeric_rule_without_losing_parameter():
    profile = normal_only()
    profile.level_group = 'code_level'
    profile.level_map = {'E':Level.ERROR}
    profile.rules.append(MessageRule(id='numeric', regex=r'^(?P<param_name>.+) : (?P<param_value>\d+)$',
        template='<*> : <*>', event_type='param'))
    row = '[2026-11-04 10:00:00][PM][UNIT] (E) Controller code : 77'
    parsed = parse_sample_lines([(1,row)],source_file='unit.log',log_profile=profile,profile_version='test')[0]
    assert parsed.event_type.value == 'param' and parsed.params
    assert parsed.level == Level.ERROR and parsed.attrs['observed_header_level'] == 'ERROR'


def add_unknown(runtime):
    def save(unit):
        eid = event(unit)
        unit.execute("UPDATE parsed_event SET ts=NULL,event_type=NULL,pm='Module1',parse_status='unparsed',unparsed_reason='header_mismatch',message='BROKEN_HEADER ERROR: detail' WHERE job_id='j1' AND event_id=?",(eid,))
        return eid
    return runtime.database.write(save)


def test_peripheral_unpositioned_row_is_not_assigned_a_time_or_execution(prepared):
    _, runtime, _ = prepared
    eid = add_unknown(runtime)
    with runtime.database.reader() as unit:
        with pytest.raises(TobyInputError, match='sequence.log'):
            build_corpus(unit,'j1',max_events=100)  # Baselines remain strict.
        snapshot = build_snapshot(unit,'j1','i1',max_events=100)
    try:
        quality = read_quality(snapshot.db)
        assert quality['unpositioned_count'] == 1
        item = quality['samples'][0]
        assert item['event_id'] == eid and item['missing_fields'] == ['ts']
        assert item['association'] == 'unestablished' and item['following'] is None
        assert item['previous']['line_no'] < item['line_no']
        assert eid not in snapshot.event_ids.values()
    finally:
        snapshot.close()


def test_public_analysis_keeps_partial_input_notice_and_validates_physical_neighbors(prepared):
    client, runtime, _ = prepared
    eid = add_unknown(runtime)
    with model_server() as (url, calls, _):
        configure(runtime,url)
        accepted = client.post(BASE,json={'purpose':'explanation'})
        value = finish(client,accepted.headers['location'])
    response = value['response']
    quality = response['toby']['input_quality']
    assert quality['samples'][0]['event_id'] == eid
    assert any('sequence.log' in text for text in response['limitations'])
    assert eid not in {x['event_id'] for x in response['toby']['sources']}
    assert len(calls) == 3  # Includes one repair of the anchor-only answer.
    assert json.JSONDecoder().raw_decode(calls[0]['messages'][1]['content'])[0]['input_quality'] == quality
    assert json.loads(calls[-1]['messages'][1]['content'].split('\n[PREVIOUS ANSWER]')[0])['input_quality'] == quality
    verify_stored_sources(runtime.database,'j1',AnalysisResponse.model_validate(response))
    quality['samples'][0]['previous']['ts'] = '2020-01-01T00:00:00.000'
    with pytest.raises(ValueError,match='neighbor'):
        verify_stored_sources(runtime.database,'j1',AnalysisResponse.model_validate(response))


@pytest.mark.parametrize('boundary', ['trigger','start'])
def test_missing_trigger_fails_but_missing_start_limits_analysis(prepared,boundary):
    client, runtime, _ = prepared
    def remove_time(unit):
        query = ("SELECT event_id FROM incident_evidence WHERE job_id='j1' AND incident_id='i1' AND role='trigger'"
                 if boundary == 'trigger' else "SELECT start_event_id FROM execution WHERE job_id='j1' AND execution_id='p1'")
        eid = unit.scalar(query)
        unit.execute("UPDATE parsed_event SET ts=NULL WHERE job_id='j1' AND event_id=?",(eid,))
        return eid
    eid = runtime.database.write(remove_time)
    with model_server() as (url, calls, _):
        configure(runtime,url)
        accepted = client.post(BASE,json={'purpose':'explanation'})
        value = finish(client,accepted.headers['location'],'failed' if boundary == 'trigger' else 'completed')
    if boundary == 'start':
        assert calls
        toby = value['response']['toby']
        assert toby['result_quality'] == 'limited'
        assert eid not in {row['event_id'] for row in toby['sources']}
        assert any('실행 시작' in text for text in value['response']['limitations'])
        verify_stored_sources(runtime.database,'j1',AnalysisResponse.model_validate(value['response']))
        return
    assert not calls and value['response'] is None
    assert 'sequence.log' in value['error_message']
    with runtime.database.reader() as unit:
        stored = unit.scalar('SELECT error_message FROM ai_analysis WHERE analysis_id=?',(value['analysis_id'],))
    assert stored.startswith('AI_INPUT_INVALID:')
    assert client.get(BASE).json()['items'][0]['error_message'] == value['error_message']
