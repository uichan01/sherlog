"""Active desktop profile provider: actual header preview and granular repair."""
import asyncio
import json
import re

import httpx
import pytest

from api.config import AiConnection
from api.proposal_provider import InvalidProposalResponse, MAX_GENERATION_CALLS, MAX_REPAIRS, ProposalBudgetExceeded
from ai.toby.profile_staged import StagedProfileProposalProvider
from ai.toby.profile_staged_prompt import PROMPT_VERSION
from parsing.profile import ParsingProfile
from parsing.proposal_stages import ProfileSettings,inspect_settings,complete_source_header,complete_observed_header
from parsing.proposal_stages import preserve_alarm_payload
from test_profile_model_provider import KEY,completion,request,prepare
from test_profile_repairs import ERROR_RULE,PARAM_RULE,sample
from test_profile_proposals import post,count,StubProvider
from test_profiles_api import running,error


def settings(kind='sequence'):
    profile=json.loads(completion(kind)['choices'][0]['message']['content'])['profile']['log_types'][0]
    return {key:value for key,value in profile.items() if key not in ('rules','log_type')}


def test_partial_generation_retries_once_then_returns_best_actual_sample():
    value=request().model_copy(update={'sample':sample(['OK V1']*9+['Unknown payload'])})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:
            return response(dict(settings=settings(),reasons=['header']))
        return response(dict(groups=[dict(group_id=group['group_id'],rules=(
            [dict(id='ok',regex=r'^OK (?P<value>\w+)$',event_type='info')]
            if group['lines'][0]['message'].startswith('OK ') else []))
            for group in data['message_groups']],reasons=['검사 가능한 규칙 유지']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert len(calls)==3  # Header + initial rules + one non-improving repair.
    assert output.selection==dict(attempt=2,reason='no_improvement',total=10,passed=9)
    assert output.field_validation.review_required['unparsed_sample_rows']==1
    assert output.attempts[-1].outcome=='sample_invalid'


def test_partial_scoped_repair_returns_best_without_inventing_matching_rule():
    value=request().model_copy(update={'sample':sample(['OK V1']*9+['Unknown payload'])})
    previous=ParsingProfile.model_validate(json.loads(completion()['choices'][0]['message']['content'])['profile'])
    calls=[]
    def handler(req):
        calls.append(req)
        return response(dict(reasons=['추가 규칙 미확인']))
    output=asyncio.run(impl(handler).repair(value,previous,max_output_tokens=8000))
    assert len(calls)==2
    assert output.selection==dict(attempt=1,reason='no_improvement',total=10,passed=9)
    assert ParsingProfile.model_validate_json(output.profile_json).log_types[0].rules==previous.log_types[0].rules


def response(value):
    data=completion()
    data['choices'][0]['message']['content']=json.dumps(value)
    return httpx.Response(200,json=data)


def impl(handler,counter=lambda model,messages:100):
    return StagedProfileProposalProvider(AiConnection('https://host/v1','gpt-4o',KEY),counter,
                                         transport=httpx.MockTransport(handler))


def test_header_first_then_actual_message_with_same_counted_first_prompt():
    calls=[]
    counted=[]
    def handler(req):
        payload=json.loads(req.content)
        data=json.loads(payload['messages'][1]['content'])
        calls.append(payload)
        assert KEY not in json.dumps(payload)
        if len(calls)==1:
            config=settings()
            config['header']['regex']=config['header']['regex'].removesuffix(r'\s*')
            return response(dict(settings=config,reasons=['header']))
        line=data['message_groups'][0]['lines'][0]
        assert line['message']=='OK V1' and line['text'].startswith('[2026-10-06')
        return response(dict(groups=[dict(group_id='G001',rules=[dict(id='ok',regex=r'^OK (?P<value>\w+)$',event_type='info')])],reasons=['message']))
    def counter(model,messages):
        counted.append(messages)
        return 100
    async def run():
        provider=impl(handler,counter)
        assert await provider.count_input_tokens(request())==100
        return await provider.generate(request(),max_output_tokens=8000)
    output=asyncio.run(run())
    assert counted[0]==counted[1]==calls[0]['messages']
    assert [a.phase for a in output.attempts]==['settings','rules']
    assert output.prompt_version==PROMPT_VERSION
    assert json.loads(output.profile_json)['log_types'][0]['rules'][0]['template']=='OK <*>'


def test_full_trial_repair_adds_only_failed_message_rule_and_keeps_verified_rule():
    initial=json.loads(completion()['choices'][0]['message']['content'])['profile']
    previous=ParsingProfile.model_validate(initial)
    value=request()
    extra=value.sample.block[0].model_copy(update={'line_no':2,
        'text':'[2026-10-06 18:00:01] OTHER FOO','shape':'OTHER FOO'})
    value.sample.lines=[extra]
    seen=[]
    def handler(req):
        payload=json.loads(req.content)
        data=json.loads(payload['messages'][1]['content'])
        seen.append(data)
        assert data['locked_rule_ids']==['ok']
        assert data['allowed_rule_ids']==[]
        assert len(data['allowed_add_group_ids'])==1
        assert all('OTHER FOO' in group['lines'][0]['text'] for group in data['message_groups'])
        return response(dict(additions=[dict(group_id=data['allowed_add_group_ids'][0],
            rules=[dict(id='other',regex=r'^OTHER FOO$',event_type='info')])],
            reasons=['새 문장만 추가']))
    output=asyncio.run(impl(handler).repair(value,previous,max_output_tokens=8000))
    revised=ParsingProfile.model_validate_json(output.profile_json)
    assert len(seen)==1
    assert revised.log_types[0].rules[0]==previous.log_types[0].rules[0]
    assert {rule.id for rule in revised.log_types[0].rules}=={'ok','other'}


def test_full_trial_repair_replaces_failed_rule_without_changing_verified_peer():
    initial=json.loads(completion()['choices'][0]['message']['content'])['profile']
    initial['log_types'][0]['rules'].append(dict(id='bad_error',
        regex=r'^ERROR : (?P<error>.+)$',template='ERROR : <*>',event_type='info'))
    previous=ParsingProfile.model_validate(initial)
    value=request()
    value.sample.lines=[value.sample.block[0].model_copy(update={'line_no':2,
        'text':'[2026-10-06 18:00:01] ERROR : Jam detected','shape':'ERROR : <*>'})]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        assert data['allowed_rule_ids']==['bad_error']
        assert data['locked_rule_ids']==['ok']
        return response(dict(replacements=[dict(rule_id='bad_error',rules=[dict(
            id='bad_error',regex=r'^ERROR : (?P<error>.+)$',event_type='error',level='ERROR')])],
            reasons=['오류 역할 수정']))
    output=asyncio.run(impl(handler).repair(value,previous,max_output_tokens=8000))
    revised=ParsingProfile.model_validate_json(output.profile_json)
    assert revised.log_types[0].rules[0]==previous.log_types[0].rules[0]
    assert revised.log_types[0].rules[1].event_type.value=='error'


def test_one_invalid_rule_preserves_valid_peer_and_repairs_only_failed_group():
    value=request().model_copy(update={'sample':sample(['ERROR : Jam detected','Latency = 80 ms'])})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1: return response(dict(settings=settings(),reasons=['header']))
        if len(calls)==2:
            return response(dict(groups=[dict(group_id='G001',rules=[ERROR_RULE]),
                dict(group_id='G002',rules=[{**PARAM_RULE,'regex':'('}])],reasons=['initial']))
        assert [g['group_id'] for g in data['message_groups']]==['G002']
        assert data['locked_rule_ids']==['G001:err']
        assert data['validation_feedback']['rule_errors']
        return response(dict(groups=[dict(group_id='G002',rules=[PARAM_RULE])],reasons=['repair one']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert [a.outcome for a in output.attempts]==['valid','schema_invalid','valid']
    assert output.attempts[1].sample_passed==1
    rules=json.loads(output.profile_json)['log_types'][0]['rules']
    assert {rule['id'] for rule in rules}=={'G001:err','G002:value'}
    assert next(rule for rule in rules if rule['id']=='G001:err')['event_type']=='error'


def test_bad_header_is_repaired_before_any_message_rule_generation():
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:
            broken=settings()
            broken['header']['regex']=r'^NO_MATCH (?P<ts>.+)$'
            return response(dict(settings=broken,reasons=['bad']))
        if len(calls)==2:
            assert data['validation_feedback']['failures'][0]['problems']==['header_mismatch']
            assert data['validation_feedback']['current_settings']['header']['regex'].startswith('(?:^NO_MATCH')
            assert data['file_match_targets']==['sequence.log']
            return response(dict(settings=settings(),reasons=['fixed']))
        return response(dict(groups=[dict(group_id='G001',rules=[dict(id='ok',regex=r'^OK (?P<v>\w+)$',event_type='info')])],reasons=['rule']))
    output=asyncio.run(impl(handler).generate(request(),max_output_tokens=8000))
    assert [a.phase for a in output.attempts]==['settings','settings','rules']


def test_header_cannot_consume_registered_pm_as_a_literal():
    rows=sample(['[CELL_7] [DEVICE_A] Run TASK mode.'])
    config=settings()
    config['header']['regex']=r'^\[(?P<ts>[^\]]+)\]\[CELL_7\]\s*'
    # Input has a space before PM; use the exact prefix while still omitting module.
    config['header']['regex']=r'^\[(?P<ts>[^\]]+)\] \[CELL_7\]\s*'
    checked=inspect_settings(ProfileSettings.model_validate(config),rows,dict(selected_pm='CELL_7'))
    assert 'consumed_without_capture:module' in checked['issues'][0]['problems']


def test_source_location_is_saved_in_header_and_not_duplicated_in_message_rules():
    rows=sample(['( 12-I-first.cpp ) [UNIT_A] Run TASK_A mode.',
                 '( 905-W-other.hpp ) [UNIT_A] Run TASK_A mode.'])
    value=request().model_copy(update={'sample':rows})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:
            return response(dict(settings=settings(),reasons=['header']))
        row=data['message_groups'][0]['lines'][0]
        assert row['message']=='[UNIT_A] Run TASK_A mode.'
        assert row['header_captures']['code_file'] in ('first.cpp','other.hpp')
        rules=[dict(group_id=group['group_id'],rules=[dict(id='run',
            regex=r'^\[(?P<submodule>\w+)\] Run (?P<function>\w+) mode\.$',event_type='function_run')])
            for group in data['message_groups']]
        return response(dict(groups=rules,reasons=['body']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    profile=ParsingProfile.model_validate_json(output.profile_json)
    from parsing.engine import parse_sample_lines
    events=parse_sample_lines([(row.line_no,row.text) for row in rows.block],source_file=rows.block[0].source_file,
                              log_profile=profile.log_types[0],profile_version=profile.version_id)
    assert [event.function for event in events]==['TASK_A','TASK_A']
    assert [event.attrs['code_line'] for event in events]==['12','905']
    assert [event.attrs['code_file'] for event in events]==['first.cpp','other.hpp']
    assert [event.attrs['code_level'] for event in events]==['I','W']
    assert output.attempts[-1].sample_passed==2


def test_mixed_or_unrecognized_source_prefix_does_not_change_header():
    config=ProfileSettings.model_validate(settings())
    for messages in (['( 12-I-first.cpp ) OK','OK'],['( free prose ) OK'],['OK']):
        result=complete_source_header(config,sample(messages))
        assert result==config


def test_header_metadata_completion_is_idempotent_and_actual_error_role_is_checked():
    from parsing.proposal_validation import check_sample
    rows=sample(['( 12-I-first.cpp ) ERROR : Motor stalled'])
    config=complete_source_header(ProfileSettings.model_validate(settings()),rows)
    assert complete_source_header(config,rows)==config
    kind=dict(log_type='sequence',**config.model_dump(mode='json'),rules=[dict(id='wrong',
              regex=r'^ERROR : (?P<detail>.+)$',template='ERROR : <*>',event_type='info')])
    profile=ParsingProfile.model_validate(dict(name='metadata',version=1,status='draft',source='llm',log_types=[kind]))
    checked=check_sample(rows,profile)
    assert not checked['complete']
    assert 'wrong_role:explicit_error' in checked['issues'][0]['problems']


def test_known_header_uses_observed_timestamp_and_pm_spans_without_fixing_pm_name():
    rows=sample(['[CELL_7] [DEVICE_A] Run TASK_A mode.','[CELL_7] [DEVICE_A] Run TASK_B mode.'])
    config=ProfileSettings.model_validate(settings())
    config.header.regex=r'(?P<ts>[^\]]+)\]\[CELL_7\]'
    result=complete_observed_header(config,rows,dict(selected_pm='CELL_7'))
    checked=inspect_settings(result,rows,dict(selected_pm='CELL_7'))
    assert checked['complete'],checked['issues']
    assert 'CELL_7' not in result.header.regex
    assert re.match(result.header.regex,rows.block[0].text).group('module')=='CELL_7'


def test_header_reconstruction_does_not_guess_unknown_layouts_or_discard_other_fields():
    config=ProfileSettings.model_validate(settings())
    rows=sample(['[CELL_7] OK'])
    assert complete_observed_header(config,rows,dict(selected_pm='OTHER'))==config
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] (?P<level>\w+)'
    assert complete_observed_header(config,rows,dict(selected_pm='CELL_7'))==config


def test_alarm_observed_header_generalizes_pm_and_keeps_actions_in_message():
    rows=sample(['[CELL_7] ACT alarm_id=A1 message=Warning',
                 '[CELL_7] CLR alarm_id=A1'],kind='alarm')
    config=ProfileSettings.model_validate(settings('alarm'))
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] \[(?P<module>CELL_7)\]\s*'
    context=dict(log_type='alarm',selected_pm='CELL_7')
    fixed=complete_observed_header(config,rows,context)
    assert fixed!=config and 'CELL_7' not in fixed.header.regex
    assert inspect_settings(fixed,rows,context)['complete']
    for row in rows.block:
        changed=row.text.replace('[CELL_7]','[CHAMBER_B]')
        found=re.match(fixed.header.regex,changed)
        assert found.group('module')=='CHAMBER_B'
        assert changed[found.end():].startswith(('ACT ','CLR '))
    assert complete_observed_header(fixed,rows,context)==fixed


def test_overlong_alarm_header_cannot_swallow_action_id_or_pm_as_constants():
    import re
    value=sample(['[ACTIVE][708][CELL_7][New message]',
                  '[CLEARED][709][CELL_7][Other message]'],kind='alarm')
    config=ProfileSettings.model_validate(settings('alarm'))
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] \[(?P<level>ACTIVE|CLEARED)\]\[\d+\]\[(?P<module>CELL_\d+)\]'
    config.level_group='level'
    config.level_map={'ACTIVE':'INFO','CLEARED':'INFO'}
    fixed=preserve_alarm_payload(config,value,dict(log_type='alarm',selected_pm='CELL_7'))
    assert fixed!=config and fixed.level_group is None and not fixed.level_map
    assert re.match(fixed.header.regex,value.block[0].text).groupdict()=={'ts':'2026-10-06 18:00:00'}
    checked=inspect_settings(fixed,value,dict(log_type='alarm',selected_pm='CELL_7'))
    assert checked['complete'],checked['issues']
    assert checked['groups'][0]['lines'][0]['message'].startswith('[ACTIVE]')
    assert preserve_alarm_payload(fixed,value,dict(log_type='alarm',selected_pm='CELL_7'))==fixed
    assert preserve_alarm_payload(config,value,dict(log_type='sequence',selected_pm='CELL_7'))==config


def test_alarm_observed_header_accepts_registered_aliases_without_collapsing_ids():
    rows=sample(['[CELL_7] ACT alarm_id=A1','[CELL_ALIAS] CLR alarm_id=A1'],kind='alarm')
    config=ProfileSettings.model_validate(settings('alarm'))
    context=dict(log_type='alarm',selected_pm='CELL_7',pm_aliases={'CELL_ALIAS':'CELL_7'})
    fixed=complete_observed_header(config,rows,context)
    assert fixed!=config
    assert [re.match(fixed.header.regex,row.text).group('module') for row in rows.block]==['CELL_7','CELL_ALIAS']
    assert inspect_settings(fixed,rows,context)['complete']


@pytest.mark.parametrize('messages',[
    ['[CELL_7] ACT alarm_id=A1','[OTHER_PM] ACT alarm_id=A2'],
    ['ACT [CELL_7] alarm_id=A1','CLR [CELL_7] alarm_id=A1'],
    ['ACT [CELL_7] alarm_id=A1'],
    ['[CELL_7] ACT alarm_id=A1','prefix [CELL_7] CLR alarm_id=A1'],
])
def test_alarm_unknown_pm_or_action_before_pm_does_not_reconstruct(messages):
    rows=sample(messages,kind='alarm')
    config=ProfileSettings.model_validate(settings('alarm'))
    context=dict(log_type='alarm',selected_pm='CELL_7')
    assert complete_observed_header(config,rows,context)==config


def test_alarm_valid_multi_pm_header_is_preserved_and_each_pm_is_captured():
    rows=sample(['[CELL_7] ACT alarm_id=A1','[OTHER_PM] ACT alarm_id=A2'],kind='alarm')
    config=ProfileSettings.model_validate(settings('alarm'))
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] \[(?P<module>[A-Za-z_][\w.:-]*)\]\s*'
    context=dict(log_type='alarm',selected_pm='CELL_7')
    fixed=complete_observed_header(config,rows,context)
    assert fixed==config and inspect_settings(fixed,rows,context)['complete']
    assert [re.match(fixed.header.regex,row.text).group('module') for row in rows.block]==['CELL_7','OTHER_PM']


def test_alarm_header_does_not_discard_captured_action():
    rows=sample(['ACT [CELL_7] alarm_id=A1'],kind='alarm')
    config=ProfileSettings.model_validate(settings('alarm'))
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] (?P<action>ACT) \[(?P<module>[^\]]+)\]\s*'
    assert complete_observed_header(config,rows,dict(log_type='alarm',selected_pm='CELL_7'))==config


def test_source_repairs_are_saved_and_reviewed_instead_of_reusing_old_model_regex():
    value=request().model_copy(update={'sample':sample(['[UNIT_A] Run JOB44 mode.'])})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:return response(dict(settings=settings(),reasons=['header']))
        return response(dict(groups=[dict(group_id='G001',rules=[dict(id='job',
            regex=r'^\[(?P<submodule>UNIT_\w+)\] Run (?P<function>JOB\d+) mode\.$',event_type='function_run')])],
            reasons=['body']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    rule=json.loads(output.profile_json)['log_types'][0]['rules'][0]
    assert 'JOB' not in rule['regex'] and 'UNIT_' not in rule['regex']
    assert output.field_validation.review_required['server_source_rule_repairs']==1
    assert len(calls)==2


def test_process_shared_settings_are_checked_before_freezing_the_header():
    rows=sample(['[PROCESS_A] ===> Run PROCESS recipe.rcp mode.'])
    checked=inspect_settings(ProfileSettings.model_validate(settings()),rows,{})
    assert {'missing_process_file_pattern','missing_process_type_map'}<=set(checked['issues'][0]['problems'])


def test_named_but_literal_header_identifier_fails_before_rule_generation():
    rows=sample(['[CELL_7] [DEVICE_A] Run TASK mode.'])
    config=settings()
    config['header']['regex']=r'^\[(?P<ts>[^\]]+)\] \[(?P<module>CELL_7)\]\s*'
    checked=inspect_settings(ProfileSettings.model_validate(config),rows,dict(selected_pm='CELL_7'))
    assert 'identifier_probe:module' in checked['issues'][0]['problems']
    assert checked['issues'][0]['identifier_probes'][0]['expected_value']!='CELL_7'


def test_unknown_group_or_attempted_locked_rule_change_is_not_saved(running):
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if 'current_rules' not in data:
            return response(dict(settings=settings(data['log_type']),reasons=['settings']))
        return response(dict(groups=[dict(group_id='UNKNOWN',rules=[])],reasons=['wrong scope']))
    client,runtime=prepare(running,handler)
    runtime.proposals.provider=impl(handler)
    error(post(client),422,'UNSUPPORTED_PROFILE')
    # -610: each kind stops after settings + MAX_REPAIRS+1 wrong-scope replies; how many a sibling's failure cancels
    # first depends on timing (12 alone, 15 to 21 in a full run), so bound by the worst case, not a lucky one.
    assert count(runtime)==0 and 4<=len(calls)<=3*(1+MAX_REPAIRS+1)


def test_stage_budget_is_checked_before_its_network_call():
    calls=[]
    def handler(req):
        calls.append(req)
        return response(dict(settings=settings(),reasons=['header']))
    def counter(model,messages):
        data=json.loads(messages[1]['content'])
        return 22001 if 'current_rules' in data else 100
    with pytest.raises(ProposalBudgetExceeded):
        asyncio.run(impl(handler,counter).generate(request(),max_output_tokens=8000))
    assert len(calls)==1


def test_actual_api_factory_style_provider_records_all_stages(running):
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        kind=data['log_type']
        if 'current_rules' not in data:
            return response(dict(settings=settings(kind),reasons=['settings']))
        rule=json.loads(completion(kind)['choices'][0]['message']['content'])['profile']['log_types'][0]['rules'][0]
        return response(dict(groups=[dict(group_id=g['group_id'],rules=[rule]) for g in data['message_groups']],reasons=['rules']))
    client,runtime=prepare(running,handler)
    runtime.proposals.provider=impl(handler)
    record=post(client)
    assert record.status_code==201,record.text
    data=record.json()
    assert data['generation']['policy']['max_calls_per_kind']==MAX_GENERATION_CALLS
    assert all([a['phase'] for a in attempts]==['settings','rules']
               for attempts in data['generation']['attempts'].values())
    assert all(usage['input_tokens']==240 for usage in data['generation']['aggregate_usage'].values())
    assert client.get(record.headers['location']).json()==data


def test_factory_selects_staged_generator_without_network():
    from ai.toby.provider import create_providers
    provider=create_providers(AiConnection('https://host/v1','gpt-4o',KEY))['proposal_provider']
    assert isinstance(provider,StagedProfileProposalProvider)


def test_rule_requests_contain_at_most_batch_groups_actual_message_groups():
    words=['ALPHA','BRAVO','CHARLIE','DELTA','ECHO','FOXTROT','GOLF','HOTEL','INDIA','JULIET']
    value=request().model_copy(update={'sample':sample([word+' A' for word in words])})
    sizes,locked=[],[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        if 'current_rules' not in data:
            return response(dict(settings=settings(),reasons=['header']))
        sizes.append(len(data['message_groups']))
        locked.append(data['locked_rule_ids'])
        groups=[]
        for group in data['message_groups']:
            word=group['lines'][0]['message'].split()[0]
            groups.append(dict(group_id=group['group_id'],rules=[dict(id='read',
                regex='^'+re.escape(word)+r' (?P<value>\w+)$',event_type='info')]))
        return response(dict(groups=groups,reasons=['batch']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert sizes==[8,2]  # -610: BATCH_GROUPS=8
    assert locked==[[],[]]  # -610: both first batches were sent before the first reply was checked (nothing locked yet)
    assert [a.attempt for a in output.attempts]==[1,2,3]
    assert output.attempts[-1].sample_passed==10


def test_locked_rule_in_same_group_survives_a_peer_schema_error_and_mutation():
    rows=sample(['ERROR : Jam detected','Latency = 80 ms'])
    for row in rows.block: row.shape='shared-shape'
    value=request().model_copy(update={'sample':rows})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1: return response(dict(settings=settings(),reasons=['header']))
        if len(calls)==2:
            rules=[ERROR_RULE,{**PARAM_RULE,'regex':'('}]
        elif len(calls)==3:
            assert data['locked_rule_ids']==['G001:err']
            rules=[{**ERROR_RULE,'event_type':'info','level':'INFO'},PARAM_RULE]
        else:
            assert data['locked_rule_ids']==['G001:err','G001:value']
            rules=[]  # Server retains both verified rules; discard the rejected mutation.
        return response(dict(groups=[dict(group_id='G001',rules=rules)],reasons=['repair']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    result=ParsingProfile.model_validate_json(output.profile_json)
    assert next(rule for rule in result.log_types[0].rules if rule.id=='G001:err').event_type.value=='error'
    assert len(result.log_types[0].rules)==2
    assert len(calls)==4


@pytest.mark.parametrize('omit_repair_once',[False,True])
def test_specific_process_repair_can_precede_a_previously_verified_general_function(omit_repair_once):
    rows=sample(['[PROC_A] ===> Run PROCESS recipe_A.rcp FAST mode.',
                 '[PROC_A] ===> Run PROCESS recipe_A.rcp SLOW mode.',
                 '[UNIT_A] ===> Run TASK arg mode.'])
    for row in rows.block:
        row.shape='process' if 'PROCESS ' in row.text else 'task'
    value=request().model_copy(update={'sample':rows})
    process=dict(id='proc',regex=r'^\[(?P<submodule>\w+)\] ===> Run PROCESS (?P<recipe>\S+) (?:FAST|SLOW) mode\.$',
                 event_type='process_run')
    general=dict(id='task',regex=r'^\[(?P<submodule>\w+)\] ===> Run (?P<function>\w+) (?P<args>.+) mode\.$',
                 event_type='function_run')
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:
            config=settings()
            config.update(process_file_patterns=[r'^sequence\.log$'],process_type_map={'PROC_A':'PROC'})
            return response(dict(settings=config,reasons=['settings']))
        if len(calls)==2:
            return response(dict(groups=[dict(group_id='G001',rules=[process]),
                                         dict(group_id='G002',rules=[general])],reasons=['initial']))
        if len(calls)==3:
            assert data['locked_rule_ids']==['G002:task']
            assert [g['group_id'] for g in data['message_groups']]==['G001']
            if omit_repair_once:
                return response(dict(groups=[dict(group_id='G001',rules=[])],reasons=['omit']))
        else:
            assert omit_repair_once and len(calls)==4
            assert 'G002:task' not in data['locked_rule_ids']
            assert {g['group_id'] for g in data['message_groups']}=={'G001','G002'}
        fixed={**process,'regex':process['regex'].replace('(?:FAST|SLOW)','(?P<mode>FAST|SLOW)')}
        groups=[dict(group_id=g['group_id'],rules=[fixed if g['group_id']=='G001' else general])
                for g in data['message_groups']]
        return response(dict(groups=groups,reasons=['repair']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    result=ParsingProfile.model_validate_json(output.profile_json)
    from parsing.engine import parse_sample_lines
    events=parse_sample_lines([(row.line_no,row.text) for row in rows.block],source_file=rows.block[0].source_file,
                              log_profile=result.log_types[0],profile_version=result.version_id)
    assert [event.event_type.value for event in events]==['process_run','process_run','function_run']
    assert [event.attrs.get('mode') for event in events[:2]]==['FAST','SLOW']
    assert events[-1].function=='TASK'
    assert output.attempts[-1].sample_passed==3


def test_new_broad_rule_cannot_hide_previously_verified_error_evidence():
    value=request().model_copy(update={'sample':sample(['ERROR : Jam detected','Latency = 80 ms'])})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1: return response(dict(settings=settings(),reasons=['header']))
        if len(calls)==2:
            rules=[dict(group_id='G001',rules=[ERROR_RULE]),
                   dict(group_id='G002',rules=[{**PARAM_RULE,'regex':'('}])]
        elif len(calls)==3:
            rules=[dict(group_id='G002',rules=[dict(id='bad',regex=r'^(?P<text>.+)$',event_type='info')])]
        else:
            assert len(calls)==4
            feedback=data['validation_feedback']
            # The worker restored ERROR priority before producing feedback;
            # the broad INFO rule still cannot hide the numeric observation.
            assert any('missing_capture:param_value' in issue['problems'] for issue in feedback['failures'])
            assert any(example['captured']['event_type']=='error' for example in feedback['validated_examples'])
            rules=[dict(group_id=g['group_id'],rules=[ERROR_RULE if g['group_id']=='G001' else PARAM_RULE])
                   for g in data['message_groups']]
        return response(dict(groups=rules,reasons=['rules']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert output.attempts[-1].sample_passed==2
    assert any(rule['event_type']=='error' for rule in json.loads(output.profile_json)['log_types'][0]['rules'])


def test_total_call_cap_stops_before_another_network_request(monkeypatch):
    import ai.toby.profile_staged as module
    monkeypatch.setattr(module,'MAX_GENERATION_CALLS',1)
    calls=[]
    def handler(req):
        calls.append(req)
        return response(dict(settings=settings(),reasons=['header']))
    with pytest.raises(InvalidProposalResponse,match='call limit'):
        asyncio.run(impl(handler).generate(request(),max_output_tokens=8000))
    assert len(calls)==1


def test_failed_batch_does_not_stop_unrelated_later_groups_or_save_partial_result():
    value=request().model_copy(update={'sample':sample(['ALPHA A','BRAVO B','CHARLIE C','DELTA D'])})
    seen,notes=[],[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        if 'current_rules' not in data:
            return response(dict(settings=settings(),reasons=['header']))
        group_ids=[group['group_id'] for group in data['message_groups']]
        seen.append(group_ids)
        notes.append('repeated' in (data.get('validation_feedback') or {}))
        groups=[]
        for group in data['message_groups']:
            word=group['lines'][0]['message'].split()[0]
            rx='(' if word=='ALPHA' else '^'+word+r' (?P<value>\w+)$'
            groups.append(dict(group_id=group['group_id'],rules=[dict(id='r',regex=rx,event_type='info')]))
        return response(dict(groups=groups,reasons=['read']))
    with pytest.raises(InvalidProposalResponse,match='Full selected sample'):
        asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    # -610: one batch of 4. The model answers the same request the same way, so an identical request is sent once more
    # with a 'repeated' note and then left to the final review. That one keeps all its tries: its last one lets the
    # server recover observed alarm frames (test_profile_alarm_recovery).
    assert seen==[['G001','G002','G003','G004']]+[['G001']]*2+[['G001']]*(MAX_REPAIRS+1)
    assert notes==[False,False,True,False,False]+[True]*(MAX_REPAIRS-1)


@pytest.mark.parametrize('fail',[False,True])
def test_parallel_kind_barrier_is_bounded_and_failure_cancels_siblings(running,fail):
    class Parallel(StubProvider):
        parallel_kinds=True
        active=0
        peak=0
        started=0
        barrier=None
        async def generate(self,request,*,max_output_tokens):
            if self.barrier is None: self.barrier=asyncio.Event()
            self.active+=1
            self.started+=1
            self.peak=max(self.peak,self.active)
            if self.started==3: self.barrier.set()
            try:
                await asyncio.wait_for(self.barrier.wait(),timeout=2)
                if fail:
                    if request.sample.log_type=='sequence': raise InvalidProposalResponse('test failure')
                    await asyncio.Event().wait()
                return await super().generate(request,max_output_tokens=max_output_tokens)
            finally:
                self.active-=1
    client,runtime=prepare(running,lambda req:pytest.fail('No real HTTP model call'))
    provider=Parallel()
    runtime.proposals.provider=provider
    result=post(client)
    if fail:
        error(result,422,'UNSUPPORTED_PROFILE')
        assert count(runtime)==0
    else:
        assert result.status_code==201,result.text
        assert list(result.json()['generation']['model'])==['sequence','submodule','alarm']
    assert provider.peak==3 and provider.active==0
    assert not runtime.proposals.provider_tasks


def test_parallel_kinds_preflight_all_budgets_before_any_model_call(running):
    class Parallel(StubProvider):
        parallel_kinds=True
        async def count_input_tokens(self,request):
            return 22001 if request.sample.log_type=='submodule' else 100
        async def generate(self,*args,**kwargs):
            pytest.fail('A failed preflight must prevent every generation call')
    client,runtime=prepare(running,lambda req:pytest.fail('No real model call'))
    runtime.proposals.provider=Parallel()
    error(post(client),422,'TOKEN_BUDGET_EXCEEDED')
    assert count(runtime)==0


def test_settings_call_leaves_rare_groups_out_but_rule_batches_get_every_group():
    """-566: the settings stage only writes the header and file settings. When every message form no longer fits,
    it sends the forms that fit and the rule batches still cover every group of the sample."""
    import re as _re
    value=request().model_copy(update={'sample':sample([f'EV{c} ready' for c in 'ABCDEFGHIJKL'])})
    def counter(model,messages):
        data=json.loads(messages[1]['content'])
        return 100+3000*len(data.get('message_groups',[])) if 'file_match_targets' in data else 100
    seen=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        if 'file_match_targets' in data:
            seen.append(('settings',len(data['message_groups']),data['model_selection']['omitted_groups']))
            return response(dict(settings=settings(),reasons=['header']))
        seen.append(('rules',[group['group_id'] for group in data['message_groups']]))
        return response(dict(groups=[dict(group_id=group['group_id'],rules=[dict(id='ready',event_type='info',
            regex='^'+_re.escape(group['lines'][0]['message'])+'$')]) for group in data['message_groups']],reasons=['rules']))
    assert asyncio.run(impl(handler,counter).count_input_tokens(value))==100+3000*5   # the service preflight agrees
    output=asyncio.run(impl(handler,counter).generate(value,max_output_tokens=8000))
    assert seen[0]==('settings',5,7)                                    # (18000-100)//3000 groups fit (-607)
    assert {gid for kind,*rest in seen[1:] for gid in rest[0]}=={f'G{i:03d}' for i in range(1,13)}
    assert output.selection['reason']=='complete'


def test_call_cap_returns_the_best_acceptable_snapshot_instead_of_failing(monkeypatch):
    """-566: at the call cap a >=90% snapshot already found is returned (marked repair_limit), not thrown away."""
    import ai.toby.profile_staged as module
    monkeypatch.setattr(module,'MAX_GENERATION_CALLS',2)
    value=request().model_copy(update={'sample':sample(['OK V1']*9+['Unknown payload'])})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:
            return response(dict(settings=settings(),reasons=['header']))
        return response(dict(groups=[dict(group_id=group['group_id'],rules=(
            [dict(id='ok',regex=r'^OK (?P<value>\w+)$',event_type='info')]
            if group['lines'][0]['message'].startswith('OK ') else []))
            for group in data['message_groups']],reasons=['rules']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert len(calls)==2
    assert output.selection==dict(attempt=2,reason='repair_limit',total=10,passed=9)


@pytest.mark.parametrize('stage',['settings','sample'])
def test_a_kind_that_only_gets_cut_replies_fails_as_cut_not_as_a_sample_failure(stage):
    """-610: when the newest reply was cut, the final failure says so (the screen shows the output-limit text),
    instead of a settings or sample failure that never looked at a reply."""
    value=request().model_copy(update={'sample':sample(['ALPHA A'])})
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        if stage=='sample' and 'current_rules' not in data:
            return response(dict(settings=settings(),reasons=['header']))
        cut=completion();cut['choices'][0]['finish_reason']='length'
        return httpx.Response(200,json=cut)
    with pytest.raises(InvalidProposalResponse) as caught:
        asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert (caught.value.stage,caught.value.reason)==(stage,'response_truncated')


def test_reply_cut_at_the_output_limit_is_asked_again_in_halves():
    """-610: a long-winded reply (a private model filled 8,000 tokens with reasons) is one failed try, not the end.
    The batch is halved for the rest of the kind and the request carries a 'be short' instruction."""
    words=['ALPHA','BRAVO','CHARLIE','DELTA','ECHO','FOXTROT']
    value=request().model_copy(update={'sample':sample([word+' A' for word in words])})
    seen,feedback=[],[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        if 'current_rules' not in data:
            if not feedback:
                feedback.append(data.get('validation_feedback'))
                cut=completion();cut['choices'][0]['finish_reason']='length'
                return httpx.Response(200,json=cut)  # the settings reply is cut once too
            feedback.append(data.get('validation_feedback'))
            return response(dict(settings=settings(),reasons=['header']))
        seen.append([group['group_id'] for group in data['message_groups']])
        feedback.append(data.get('validation_feedback'))
        if len(seen)==1:
            cut=completion();cut['choices'][0]['finish_reason']='length'
            return httpx.Response(200,json=cut)
        return response(dict(groups=[dict(group_id=group['group_id'],rules=[dict(id='read',
            regex='^'+re.escape(group['lines'][0]['message'].split()[0])+r' (?P<value>\w+)$',event_type='info')])
            for group in data['message_groups']],reasons=['짧게']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert seen==[['G001','G002','G003','G004','G005','G006'],['G001','G002','G003'],['G004','G005','G006']]
    assert feedback[1]['stage']=='output_limit' and feedback[3]['stage']=='output_limit'
    assert [a.outcome for a in output.attempts][:2]==['schema_invalid','valid'] and output.attempts[-1].sample_passed==6
