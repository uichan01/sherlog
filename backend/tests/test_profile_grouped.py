"""Source-owned templates and scoped model patches, independent of live quality."""
import asyncio
import json
import re

import httpx
import pytest

from ai.toby.profile_patch import ProfilePatch, apply_scoped_patch, patch_scope
from parsing.proposal_templates import compile_templates, message_groups
from parsing.proposal_validation import check_sample
from test_profile_fields import candidate
from test_profile_model_provider import completion, provider, request
from test_profile_repairs import ERROR_RULE, PARAM_RULE, sample, with_rules


def test_source_templates_ignore_model_text_and_preserve_optional_argument_frame():
    rule = dict(id='run', regex=r'^\[(?P<submodule>\w+)\] Run (?P<function>\w+)(?: (?P<args>.*?))? mode\.$',
                template='WRONG MODEL TEMPLATE', event_type='function_run')
    rows = sample(['[UNIT_A] Run TASK_A mode.', '[UNIT_A] Run TASK_A arg1 arg2 mode.'])
    profile = candidate([rule],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    compiled, issues = compile_templates(profile,rows)
    assert not issues
    assert compiled.log_types[0].rules[0].template == '[<*>] Run <*> mode.'
    checked = check_sample(rows,compiled)
    assert checked['complete'],checked['issues']
    assert re.match(rule['regex'],'[UNIT_A] Run TASK_A arg1 arg2 mode.').group('args') == 'arg1 arg2'


def test_empty_named_capture_is_a_template_slot_like_a_filled_one():
    """-606: alarm RCV lines carry `By:` empty or filled. One rule reads both, so there must be one template."""
    rule = dict(id='rcv', regex=r'^\[RCV\]\[(?P<alarm_id>\d+)\]\[By:(?P<by>[^,]*), RID:(?P<rid>\d+)->Clear\]$',
                template='WRONG MODEL TEMPLATE', event_type='info')
    profile = candidate([rule],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    for messages in (['[RCV][0160722][By:, RID:0002->Clear]', '[RCV][0004102][By:admin, RID:0031->Clear]'],
                     ['[RCV][0004102][By:admin, RID:0031->Clear]', '[RCV][0160722][By:, RID:0002->Clear]']):
        rows = sample(messages)
        compiled, issues = compile_templates(profile,rows)
        assert not issues, issues
        assert compiled.log_types[0].rules[0].template == '[RCV][<*>][By:<*>, RID:<*>->Clear]'
        checked = check_sample(rows,compiled)
        assert checked['complete'],checked['issues']
    assert re.match(rule['regex'],'[RCV][0160722][By:, RID:0002->Clear]').group('by') == ''


def test_different_constant_frames_require_a_rule_split_not_a_wider_template():
    rule = dict(id='mixed',regex=r'^(?:BEGIN|FINISH) (?P<value>\w+)$',template='<*>',event_type='info')
    profile = candidate([rule],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    _,issues = compile_templates(profile,sample(['BEGIN A','FINISH B']))
    assert issues[0]['problems'] == ['template_ambiguous']
    assert {row['computed_template'] for row in issues[0]['template_variants']} == {'BEGIN <*>','FINISH <*>'}


def test_unused_rule_cannot_be_given_an_invented_template():
    profile = candidate([ERROR_RULE],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    _,issues = compile_templates(profile,sample(['OTHER']))
    assert issues[0]['problems'] == ['template_unobserved']


def test_prefix_only_match_and_shadowed_rule_are_not_counted_as_verified():
    first=dict(id='first',regex=r'^OK (?P<value>\w+)',template='',event_type='info')
    second={**first,'id':'shadow'}
    profile=candidate([first,second],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    _,issues=compile_templates(profile,sample(['OK VALUE extra']))
    assert any(i['rule_id']=='first' and 'message_partial_match' in i['problems'] for i in issues)
    assert any(i['rule_id']=='shadow' and 'template_shadowed' in i['problems'] for i in issues)


def test_duplicate_sample_rows_are_sent_once_in_stable_shape_groups():
    rows = sample(['B','A'])
    rows.lines = [rows.block[0]]
    groups = message_groups(rows)
    assert [g['shape'] for g in groups] == ['A','B']
    assert sum(g['selected_lines'] for g in groups)==2


def test_scope_rejects_locked_rules_unknown_groups_settings_and_id_collisions():
    profile = candidate([ERROR_RULE],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    rows = sample(['ERROR : Jam detected','Latency = 80 ms'])
    checked = check_sample(rows,profile)
    scope = patch_scope(rows,checked)
    assert scope['rule_ids']==[] and scope['add_group_ids']==['G002']
    bad = [dict(replacements=[dict(rule_id='err',rules=[])]),
           dict(additions=[dict(group_id='UNKNOWN',rules=[PARAM_RULE])]),
           dict(settings_patch={'continuation':True}),
           dict(additions=[dict(group_id='G002',rules=[{**PARAM_RULE,'id':'err'}])])]
    for value in bad:
        patch = ProfilePatch.model_validate({**value,'reasons':['test']})
        with pytest.raises(ValueError):
            apply_scoped_patch(profile,patch,scope)
    good = ProfilePatch.model_validate(dict(additions=[dict(group_id='G002',rules=[PARAM_RULE])],reasons=['add']))
    changed = apply_scoped_patch(profile,good,scope)
    assert changed.log_types[0].rules[0] == profile.log_types[0].rules[0]
    assert check_sample(rows,changed)['complete']


def test_generated_profile_may_omit_templates_but_saved_profile_uses_source():
    data = completion()
    reply = json.loads(data['choices'][0]['message']['content'])
    del reply['profile']['log_types'][0]['rules'][0]['template']
    data['choices'][0]['message']['content'] = json.dumps(reply)
    output = asyncio.run(provider(lambda req:httpx.Response(200,json=data)).generate(request(),max_output_tokens=8000))
    assert json.loads(output.profile_json)['log_types'][0]['rules'][0]['template']=='OK <*>'


def test_ambiguous_frame_is_repaired_by_splitting_only_that_rule():
    merged = dict(id='mixed',regex=r'^(?:BEGIN|FINISH) (?P<value>\w+)$',template='<*>',event_type='info')
    value=request().model_copy(update={'sample':sample(['BEGIN A','FINISH B'])})
    calls=[]
    def handler(req):
        messages=json.loads(req.content)['messages']
        calls.append(messages)
        if len(calls)==1:
            return httpx.Response(200,json=with_rules([merged]))
        sent=json.loads(messages[1]['content'])
        assert sent['allowed_rule_ids']==['mixed']
        assert sent['validation_feedback']['problem_counts']['template_ambiguous']==1
        rules=[{**merged,'id':word,'regex':'^'+word+r' (?P<value>\w+)$'} for word in ('BEGIN','FINISH')]
        data=completion()
        data['choices'][0]['message']['content']=json.dumps(dict(
            replacements=[dict(rule_id='mixed',rules=rules)],reasons=['split different constant frames']))
        return httpx.Response(200,json=data)
    output=asyncio.run(provider(handler).generate(value,max_output_tokens=8000))
    assert [a.outcome for a in output.attempts]==['sample_invalid','valid']
    assert [r['template'] for r in json.loads(output.profile_json)['log_types'][0]['rules']]==['BEGIN <*>','FINISH <*>']


def test_valid_patch_rechecks_full_sample_after_removing_shadowing():
    rows = sample(['ERROR : Jam detected','Latency = 80 ms'])
    value = request().model_copy(update={'sample':rows})
    # First broad rule fails numeric source checks. A patch replacing it must not
    # shadow the previously valid ERROR rule by using an overly broad replacement.
    bad_param = {**PARAM_RULE,'regex':r'^(?P<text>.+)$','event_type':'info'}
    initial = with_rules([bad_param,ERROR_RULE])
    calls=[]
    def handler(req):
        messages=json.loads(req.content)['messages']
        calls.append(messages)
        if len(calls)==1:
            return httpx.Response(200,json=initial)
        payload=json.loads(messages[1]['content'])
        assert payload['allowed_rule_ids']
        patch=dict(replacements=[dict(rule_id='value',rules=[PARAM_RULE])],reasons=['fix numeric rule'])
        data=completion()
        data['choices'][0]['message']['content']=json.dumps(patch)
        return httpx.Response(200,json=data)
    output=asyncio.run(provider(handler).generate(value,max_output_tokens=8000))
    assert [a.sample_passed for a in output.attempts] == [0,2]
    assert output.attempts[-1].outcome=='valid'
