"""Representative model input never replaces full worker validation."""
import asyncio
import json

import pytest

from api.proposal_provider import ProposalBudgetExceeded
from ai.toby.profile_prompt_selection import fit_model_examples
from test_profile_staged import impl,request,response,settings
from test_profile_repairs import sample


def messages(rows,feedback=None):
    data=dict(message_groups=[dict(group_id='G001',selected_lines=len(rows),lines=rows)],
              validation_feedback=feedback,rule_schema={'required':['regex']},current_rules=[])
    return [dict(role='system',content='Keep schema and complete rows.'),
            dict(role='user',content=json.dumps(data))]


def test_repeated_group_is_represented_but_every_original_row_stays_available():
    rows=[dict(source_file='log',line_no=i+1,message='Value '+str(i)) for i in range(110)]
    original=messages(rows)
    packed=fit_model_examples(original,lambda x:len(x[1]['content'])//4,22000)
    data=json.loads(packed[1]['content'])
    assert 1<=len(data['message_groups'][0]['lines'])<=4
    assert data['message_groups'][0]['selected_lines']==110
    assert data['model_selection']['available_group_rows']==110
    assert data['model_selection']['provided_group_rows']<110
    assert len(json.loads(original[1]['content'])['message_groups'][0]['lines'])==110
    assert data['rule_schema']=={'required':['regex']}


def test_previously_omitted_failure_row_is_in_the_next_request():
    rows=[dict(source_file='log',line_no=i+1,message='Value = 10') for i in range(110)]
    initial=json.loads(fit_model_examples(messages(rows),lambda _:100,22000)[1]['content'])
    assert all(row['line_no']!=74 for row in initial['message_groups'][0]['lines'])
    failure=dict(source_file='log',line_no=74,raw='Value : 10',problems=['no_rule_matched'],rule_id=None)
    packed=fit_model_examples(messages(rows,dict(failures=[failure])),lambda _:100,22000)
    assert any(row['line_no']==74 for row in json.loads(packed[1]['content'])['message_groups'][0]['lines'])


def test_actual_token_count_shrinks_optional_examples_without_cutting_a_row():
    rows=[dict(source_file='log',line_no=i+1,message='X'*(120+i*10)) for i in range(10)]
    original=messages(rows)
    counter=lambda x:sum(len(m['content']) for m in x)
    wide=fit_model_examples(original,counter,22000)
    budget=counter(wide)-1
    packed=fit_model_examples(original,counter,budget)
    assert counter(packed)<=budget
    data=json.loads(packed[1]['content'])
    assert data['model_selection']['max_rows_per_group']<4
    originals={row['line_no']:row['message'] for row in rows}
    assert all(row['message']==originals[row['line_no']] for row in data['message_groups'][0]['lines'])


def test_irreducible_context_is_rejected_without_dropping_groups_or_schema():
    original=messages([dict(source_file='log',line_no=1,message='X'*1000)])
    with pytest.raises(ProposalBudgetExceeded):
        fit_model_examples(original,lambda x:len(x[1]['content']),500)


def test_worker_checks_an_omitted_same_length_variant_and_feeds_it_back():
    texts=['Reading = 10 Pa']*128
    texts[73]='Reading : 10 Pa'
    rows=sample(texts)
    for row in rows.block:row.shape='same_group'
    value=request().model_copy(update={'sample':rows})
    calls=[]
    def handler(req):
        payload=json.loads(req.content)
        data=json.loads(payload['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:return response(dict(settings=settings(),reasons=['header']))
        group=data['message_groups'][0]
        assert len(group['lines'])<=4 and group['selected_lines']==128
        if len(calls)==2:
            assert all(row['line_no']!=74 for row in group['lines'])
            return response(dict(groups=[dict(group_id='G001',rules=[dict(id='eq',
                regex=r'^(?P<param_name>\w+) = (?P<param_value>\d+) (?P<param_unit>\w+)$',event_type='param')])],reasons=['first']))
        assert len(calls)==3
        assert data['validation_feedback']['total']==128 and data['validation_feedback']['passed']==127
        assert any(row['line_no']==74 for row in group['lines'])
        return response(dict(groups=[dict(group_id='G001',rules=[dict(id='colon',
            regex=r'^(?P<param_name>\w+) : (?P<param_value>\d+) (?P<param_unit>\w+)$',event_type='param')])],reasons=['variant']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    assert output.attempts[-1].sample_total==128 and output.attempts[-1].sample_passed==128
    assert len(value.sample.block)==128


def test_settings_stage_keeps_failing_and_common_groups_and_names_what_it_left_out():
    """-566: real logs can have more message forms than one row each can fit. Only the settings call may leave
    groups out; it keeps the failing group, then the most common forms, and says how many it omitted."""
    groups=[dict(group_id=f'G{i:03d}',shape=f'form {i}',selected_lines=1,
                 lines=[dict(source_file='log',line_no=i+1,message='X'*50)]) for i in range(40)]
    shapes=[dict(shape=f'form {i}',count=i,sampled=1) for i in range(40)]+[dict(shape='never sampled',count=999,sampled=0)]
    failure=dict(source_file='log',line_no=1,raw='X',problems=['header_mismatch'],rule_id=None)
    data=dict(message_groups=groups,sample=dict(total_lines=41,shapes=shapes),validation_feedback=dict(failures=[failure]))
    original=[dict(role='system',content='settings'),dict(role='user',content=json.dumps(data))]
    counter=lambda x:len(x[1]['content'])
    budget=counter(original)//3
    with pytest.raises(ProposalBudgetExceeded):
        fit_model_examples(original,counter,budget)                     # rules stage and old callers: unchanged
    packed=fit_model_examples(original,counter,budget,optional_groups=True)
    assert counter(packed)<=budget
    kept=json.loads(packed[1]['content'])
    ids=[group['group_id'] for group in kept['message_groups']]
    common=[f'G{i:03d}' for i in range(39,0,-1)][:len(ids)-1]
    assert 3<len(ids)<40 and set(ids)=={'G000',*common}               # failing group first, then by input count
    assert kept['model_selection']['omitted_groups']==40-len(ids)
    assert kept['model_selection']['omitted_shapes']==41-len(ids)
    assert {shape['shape'] for shape in kept['sample']['shapes']}=={group['shape'] for group in kept['message_groups']}
