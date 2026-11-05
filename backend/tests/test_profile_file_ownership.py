"""Filename defaults must survive parsing and preserve real parent boundaries."""
import asyncio
import re

import pytest

from api.catalog_runner import CatalogRunner
from ai.toby.profile_provider import CHECK_WORKER
from analysis.pairing import pair_runs
from parsing.engine import match_file, parse_sample_lines
from parsing.proposal_file_ownership import complete_file_ownership, file_owner_evidence, file_owner_problems
from parsing.proposal_stages import ProfileSettings, inspect_settings
from parsing.proposal_validation import check_sample
from test_profile_fields import CONTEXT, RUN, candidate, rows


END = dict(id='end', regex=r'^\[(?P<submodule>\w+)\] End (?P<function>\w+) mode \[(?P<status>\w+)\]$',
           template='[<*>] End <*> mode [<*>]',event_type='function_end')
SUB_START = dict(id='sub',regex=r'^(?P<subfunction>\w+) Start\.$',template='<*> Start.',event_type='subfunction_start')


def source(owner='DRIVER_X', name=None, messages=None):
    value=rows(*(messages or [f'[{owner}] Run TASK_A mode.','inner_op Start.',
                              f'[{owner}] End TASK_A mode [ABORTED]']),kind='submodule')
    for row in value.block:
        row.source_file='20261006/'+(name or owner+'_18.log')
    return value


def config(pattern=r'^DRIVER_\w+_(?P<hour>\d{2})\.log$'):
    profile=candidate([RUN,END,SUB_START],kind='submodule')
    profile.log_types[0].file_patterns=[pattern]
    settings=ProfileSettings.model_validate({k:v for k,v in profile.log_types[0].model_dump().items()
                                             if k not in ('log_type','rules')})
    return profile,settings


def test_missing_file_capture_fails_even_when_every_row_is_parsed():
    profile,settings=config()
    sample=source()
    checked=check_sample(sample,profile,context=CONTEXT)
    assert not checked['complete']
    assert checked['events']==3
    assert 'missing_or_wrong_file_capture:submodule' in checked['problem_counts']
    assert 'wrong_file_owner:submodule' in checked['problem_counts']
    assert not inspect_settings(settings,sample,CONTEXT)['complete']


@pytest.mark.parametrize('owner',['DRIVER_X','DRIVER_42','DRIVER_OTHER'])
def test_saved_capture_links_subfunction_to_aborted_parent_without_inventing_end(owner):
    profile,settings=config()
    sample=source(owner)
    fixed,repairs=complete_file_ownership(settings,sample,CONTEXT)
    assert repairs and owner not in fixed.file_patterns[0]
    assert complete_file_ownership(fixed,sample,CONTEXT)==(fixed,[])
    assert match_file(fixed,owner+'_03.log')==dict(submodule=owner,hour='03')
    assert match_file(fixed,'sequence_03.log') is None
    assert match_file(fixed,owner+'_03.log.bak') is None
    profile.log_types[0]=profile.log_types[0].model_copy(update={'file_patterns':fixed.file_patterns})
    checked=check_sample(sample,profile,context=CONTEXT)
    assert checked['complete'],checked['issues']
    events=parse_sample_lines([(r.line_no,r.text) for r in sample.block],source_file=sample.block[0].source_file,
                              log_profile=profile.log_types[0],profile_version=profile.version_id,pm='CELL_7')
    assert all(e.submodule==owner for e in events)
    child=next(p for p in pair_runs(events,complete=True) if p.run and p.run.attrs.get('subfunction'))
    assert child.status=='boundary_only' and child.end is None
    assert child.parent.event_id==events[0].event_id and child.boundary.event_id==events[2].event_id


def test_date_hour_groups_and_first_match_domain_are_preserved():
    profile,settings=config(r'^trace_\w+_(?P<date>\d{8})_(?P<hour>\d{2})\.txt$')
    sample=source(name='trace_DRIVER_X_20261006_18.txt')
    fixed,repairs=complete_file_ownership(settings,sample,CONTEXT)
    assert repairs
    assert match_file(fixed,'trace_DRIVER_Y_20261107_04.txt')==dict(submodule='DRIVER_Y',date='20261107',hour='04')
    assert match_file(fixed,'other_DRIVER_Y_20261107_04.txt') is None


@pytest.mark.parametrize('kind',['sequence','alarm'])
def test_shared_log_kinds_do_not_acquire_filename_ownership(kind):
    _,settings=config()
    sample=source().model_copy(update={'log_type':kind})
    assert file_owner_evidence(sample,CONTEXT)=={}
    assert complete_file_ownership(settings,sample,CONTEXT)==(settings,[])


@pytest.mark.parametrize('messages,name',[
    (['[DRIVER_X] Run TASK_A mode.','inner_op Start.'],'DRIVER_X_18.log'),
    (['[DRIVER_X] Pressure = 1 Pa','[DRIVER_X] Pressure = 2 Pa'],'DRIVER_X_18.log'),
    (['[DRIVER_X] Run TASK_A mode.','[DRIVER_X] End TASK_A mode [SUCCESS]'],'unrelated_18.log'),
    (['[DRIVER_X] Run TASK_A mode.','[DRIVER_X] End TASK_A mode [SUCCESS]'],'DRIVER_X9_18.log'),
    (['[DRIVER_X] Run TASK_A mode.','[DRIVER_X] End TASK_A mode [SUCCESS]'],'DRIVER_X_DRIVER_X_18.log'),
])
def test_insufficient_or_ambiguous_filename_evidence_is_not_filled(messages,name):
    _,settings=config(r'^.*\.log$')
    sample=source(messages=messages,name=name)
    assert complete_file_ownership(settings,sample,CONTEXT)==(settings,[])


def test_mixed_module_file_is_not_filled_and_model_imposed_default_is_rejected():
    sample=source(messages=['[DRIVER_X] Run TASK_A mode.','inner_op Start.',
                            '[DRIVER_Y] Run TASK_B mode.','[DRIVER_X] End TASK_A mode [SUCCESS]'])
    _,settings=config()
    assert complete_file_ownership(settings,sample,CONTEXT)==(settings,[])
    settings.file_patterns=[r'^(?P<submodule>DRIVER_\w+)_(?P<hour>\d{2})\.log$']
    assert file_owner_problems(settings,file_owner_evidence(sample,CONTEXT))=={
        sample.block[0].source_file:['ambiguous_file_submodule']}


def test_repair_does_not_cover_unverified_peer_filename_or_lose_other_metadata():
    _,settings=config()
    sample=source()
    peer=source(owner='DRIVER_Y',messages=['unidentified message'])
    sample.lines=peer.block
    assert complete_file_ownership(settings,sample,CONTEXT)==(settings,[])
    _,settings=config(r'^DRIVER_\w+_(?P<partition>\d+)\.log$')
    assert complete_file_ownership(settings,source(),CONTEXT)==(settings,[])


def test_error_reference_is_not_file_owner():
    sample=source(owner='DRIVER_X',name='DRIVER_Y_18.log',messages=[
        '[DRIVER_X] Run TASK_A mode.','[DRIVER_X] ERROR : Linked DRIVER_Y TASK_B',
        '[DRIVER_X] End TASK_A mode [ABORTED]'])
    _,settings=config()
    evidence=file_owner_evidence(sample,CONTEXT)
    assert evidence[sample.block[0].source_file]['owners']==['DRIVER_X']
    assert complete_file_ownership(settings,sample,CONTEXT)==(settings,[])


def test_worker_returns_executable_settings_and_repair_provenance():
    _,settings=config()
    sample=source()
    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:
            return await runner.run(dict(operation='settings',settings=settings.model_dump(mode='json'),
                sample=sample.model_dump(mode='json'),context=CONTEXT),worker=CHECK_WORKER)
        finally:
            await runner.close()
    result=asyncio.run(run())
    assert result['complete'],result
    assert result['server_file_repairs'][0]['evidence'][0]['evidence_lines']==[1,3]
    pattern=result['settings']['file_patterns'][0]
    assert re.match(pattern,'DRIVER_NEW_19.log').groupdict()==dict(submodule='DRIVER_NEW',hour='19')
