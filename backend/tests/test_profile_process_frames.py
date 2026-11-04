"""Source-frame repairs and request-local reuse retain complete DATA validation."""
import asyncio
import json
import re

from ai.toby.profile_provider import CHECK_WORKER
from ai.toby.profile_rule_exchange import generation_session,matching,publish
from api.catalog_runner import CatalogRunner
from parsing.engine import parse_sample_lines
from parsing.models import ProcessType
from parsing.proposal_process_patterns import repair_process_frames,verified_process_rules
from parsing.proposal_templates import compile_templates
from parsing.proposal_validation import check_sample
from test_profile_fields import candidate
from test_profile_repairs import sample
from test_profile_rule_repairs import HEADER


def prepared(messages,rule,mapped=True):
    rows=sample(messages)
    profile=candidate([rule],header=HEADER)
    profile.log_types[0].process_file_patterns=[r'^sequence\.log$']
    profile.log_types[0].process_type_map={'PROC_A':ProcessType.PROC} if mapped else {}
    locations={rule['id']:[dict(source_file=row.source_file,line_no=row.line_no) for row in rows.block]}
    return profile,rows,locations


def test_path_oversegmentation_and_volatile_recipe_are_repaired_without_inventing_ids():
    messages=['[PROC_A] ===> Run PROCESS [(@RMS@)]LOT71@time/site/A/recipe.rcp LOT71.C03 LOT71 8 mode.',
              '[PROC_A] ===> Run PROCESS [(@RMS@)]LOT85@later/other/B/recipe.rcp LOT85.D09 LOT85 1 mode.']
    rule=dict(id='start',regex=r'^\[(?P<submodule>\w+)\] ===> Run PROCESS (?P<recipe>\S+)/MISSING/EXTRA mode\.$',
              template='',event_type='process_run')
    profile,rows,locations=prepared(messages,rule)
    fixed,repairs=repair_process_frames(profile,{'start':messages},locations)
    compiled,issues=compile_templates(fixed,rows)
    checked=check_sample(rows,compiled)
    assert repairs and not issues and checked['complete'],checked['issues']
    events=parse_sample_lines([(r.line_no,r.text) for r in rows.block],source_file=rows.block[0].source_file,
        log_profile=compiled.log_types[0],profile_version=compiled.version_id)
    assert [e.attrs['recipe'] for e in events]==['recipe.rcp','recipe.rcp']
    assert events[0].args==['LOT71.C03','LOT71','8']
    assert events[0].attrs['recipe_reference_prefix']=='LOT71@time/site/A/'
    assert not events[0].params and 'step_no' not in events[0].attrs
    assert repair_process_frames(compiled,{'start':messages},locations)[1]==[]
    exported=verified_process_rules(compiled,rows,checked)
    assert len(exported)==1 and exported[0]['messages']==sorted(messages)


def test_complete_known_fields_survive_a_valid_process_rule():
    message='[PROC_A] Run PROCESS alpha.rcp W1 L1 7 mode.'
    rule=dict(id='start',regex=r'^\[(?P<submodule>\w+)\] Run PROCESS (?P<recipe>\S+) '
        r'(?P<wafer>\S+) (?P<lot>\S+) (?P<slot>\d+) mode\.$',template='',event_type='process_run')
    profile,rows,locations=prepared([message],rule)
    fixed,repairs=repair_process_frames(profile,{'start':[message]},locations)
    assert fixed==profile and not repairs


def test_result_role_and_literal_status_are_corrected_together():
    messages=['===> [PROC_A] Run SUCCESS.','===> [PROC_A] Run ABORTED.']
    rule=dict(id='result',regex=r'^===> \[(?P<submodule>\w+)\] Run (?:SUCCESS|ABORTED)\.$',
              template='',event_type='process_end')
    profile,rows,locations=prepared(messages,rule)
    fixed,repairs=repair_process_frames(profile,{'result':messages},locations)
    compiled,issues=compile_templates(fixed,rows)
    checked=check_sample(rows,compiled)
    assert repairs and not issues and checked['complete']
    assert compiled.log_types[0].rules[0].event_type.value=='process_result'
    assert checked['examples'][0]['captured']['status']=='SUCCESS'
    assert not re.fullmatch(fixed.log_types[0].rules[0].regex,'===> [PROC_A] Run PREPARE.')


def test_unknown_modules_functions_and_quoted_paths_are_not_guessed_as_process_frames():
    rule=dict(id='start',regex=r'^NEVER$',template='',event_type='process_run')
    for message,mapped in [('[PROC_A] Run PROCESS alpha.rcp mode.',False),
                           ('[PROC_A] Run TASK mode.',True),
                           ('[PROC_A] Run PROCESS "C:/path with spaces/alpha.rcp" mode.',True)]:
        profile,_,locations=prepared([message],rule,mapped)
        fixed,repairs=repair_process_frames(profile,{'start':[message]},locations)
        assert fixed==profile and not repairs


def test_repaired_process_frames_run_through_real_disposable_worker():
    messages=['[PROC_A] Run PROCESS path/a.rcp W1 L1 7 mode.']
    rule=dict(id='start',regex=r'^\[(?P<submodule>\w+)\] Run PROCESS (?P<recipe>\S+)/EXTRA mode\.$',
              template='',event_type='process_run')
    profile,rows,locations=prepared(messages,rule)
    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:return await runner.run(dict(profile=profile.model_dump(mode='json'),sample=rows.model_dump(mode='json'),
                                        resolve_order=True,rule_examples=locations),worker=CHECK_WORKER)
        finally:await runner.close()
    checked=asyncio.run(run())
    assert checked.get('complete'),checked
    assert checked['server_rule_repairs'][0]['repair_kind']=='source_process_frame'
    assert checked['verified_process_rules'][0]['messages']==messages


def test_shared_rules_require_exact_messages_other_kind_and_request_scope():
    message='===> [PROC_A] Run SUCCESS.'
    item=dict(rule=dict(id='donor',regex='source',event_type='process_result',template=''),
              source_kind='sequence',messages=[message])
    group=dict(group_id='G701',lines=[dict(message=message)])
    assert matching(group,'submodule') is None
    with generation_session():
        publish([item])
        found=matching(group,'submodule')
        assert found and found['rule']['id'].startswith('G701:shared_')
        assert matching(group,'sequence') is None
        assert matching({**group,'lines':[dict(message=message+' changed')]},'submodule') is None
        with generation_session():assert matching(group,'submodule') is None
        assert matching(group,'submodule') is not None
    assert matching(group,'submodule') is None


def test_staged_provider_revalidates_an_imported_rule_and_counts_only_model_calls():
    from test_profile_staged import impl,response,settings
    from test_profile_model_provider import request
    message='===> [PROC_A] Run SUCCESS.'
    donor=dict(id='result',regex=r'^===> \[(?P<submodule>\w+)\] Run (?P<status>SUCCESS|ABORTED)\.$',
               template='',event_type='process_result')
    profile,rows,_=prepared([message],donor)
    compiled,issues=compile_templates(profile,rows)
    checked=check_sample(rows,compiled)
    assert checked['complete'] and not issues
    shared=verified_process_rules(compiled,rows,checked)
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if len(calls)==1:
            config=settings('submodule')
            config['process_type_map']={'PROC_A':'PROC'}
            config['process_file_patterns']=[r'^submodule\.log$']
            return response(dict(settings=config,reasons=['header']))
        return response(dict(groups=[dict(group_id='G001',rules=[dict(id='bad',
            regex=r'^===> \[(?P<submodule>\w+)\] Run SUCCESS\.$',event_type='process_end')])],reasons=['result']))
    value=request().model_copy(update={'sample':sample([message],kind='submodule')})
    async def run():
        with generation_session():
            publish(shared)
            return await impl(handler).generate(value,max_output_tokens=8000)
    result=asyncio.run(run())
    rules=json.loads(result.profile_json)['log_types'][0]['rules']
    assert len(calls)==len(result.attempts)==2 and result.attempts[-1].outcome=='valid'
    assert rules[0]['id'].startswith('G001:shared_') and rules[0]['event_type']=='process_result'
    assert result.field_validation.review_required['server_source_rule_repairs']==1


def test_worker_distinguishes_error_origin_from_modules_mentioned_in_the_body():
    from test_profile_fields import rows,CONTEXT
    messages=['[RECORDER_A] ERROR : Result (other=ACTUATOR_B, task=JOB_C)']
    value=rows(*messages)
    rule=dict(id='error',regex=r'^\[RECORDER_A\] ERROR : Result \(other=(?P<submodule>\w+), '
              r'task=(?P<function>\w+)\)$',template='',event_type='error')
    profile=candidate([rule])
    locations={'error':[dict(source_file=row.source_file,line_no=row.line_no) for row in value.block]}
    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:return await runner.run(dict(profile=profile.model_dump(mode='json'),sample=value.model_dump(mode='json'),
            context=CONTEXT,resolve_order=True,rule_examples=locations),worker=CHECK_WORKER)
        finally:await runner.close()
    checked=asyncio.run(run())
    assert checked.get('complete'),checked
    captured=checked['examples'][0]['captured']
    assert captured['submodule']=='RECORDER_A' and captured['function'] is None
    assert captured['attrs']['error']=='Result (other=ACTUATOR_B, task=JOB_C)'
    assert any(r.get('repair_kind')=='source_error_origin' for r in checked['server_rule_repairs'])


def test_worker_generalizes_verified_header_literals_even_with_an_extra_submodule_group():
    from test_profile_staged import settings
    value=sample(['[CELL_7] [PROC_A] ===> End mode [ABORTED]'])
    config=settings()
    config['header']['regex']=r'^\[(?P<ts>[^\]]+)\] \[(?P<module>CELL_7)\] \[(?P<submodule>PROC_A)\] '
    config['process_type_map']={'PROC_A':'PROC'}
    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:return await runner.run(dict(operation='settings',settings=config,sample=value.model_dump(mode='json'),
            context=dict(selected_pm='CELL_7',log_type='sequence')),worker=CHECK_WORKER)
        finally:await runner.close()
    checked=asyncio.run(run())
    assert checked.get('complete'),checked
    pattern=checked['settings']['header']['regex']
    assert 'CELL_7' not in pattern and 'PROC_A' not in pattern
    varied=value.block[0].text.replace('CELL_7','OTHER_CELL').replace('PROC_A','OTHER_SOURCE')
    assert re.match(pattern,varied)['submodule']=='OTHER_SOURCE'
