"""Unseen rotation filenames, source-proven owner families and kind isolation."""
import asyncio
import json
import re

import pytest

from api.catalog_runner import CatalogRunner
from ai.toby.profile_provider import CHECK_WORKER
from parsing.engine import match_file
from parsing.proposal_filename_generalization import (generalize_file_patterns, other_kind_matches,
                                                      repair_filename_domain, source_file_context)
from parsing.proposal_stages import inspect_settings
from test_profile_fields import CONTEXT
from test_profile_file_ownership import config, source


def literal(owner='DRIVER_13', filename=None):
    rows=source(owner=owner,name=filename or owner+'_18.log')
    _, settings=config(r'^'+(filename or owner+'_18.log').replace('.',r'\.')+'$')
    return rows,settings


@pytest.mark.parametrize('pattern', [r'^20261006/CELL/DRIVER_(?P<submodule>\d+)_18\.log$',
                                   r'^DRIVER_(?P<submodule>\d+)_(?P<hour>\d{2})\.log$'])
def test_path_or_partial_owner_is_rebuilt_from_verified_basename(pattern):
    rows, settings = literal()
    for row in rows.block:
        row.source_file = '20261006/CELL/DRIVER_13_18.log'
    settings.file_patterns = [pattern]
    context = {**CONTEXT, 'log_type': 'submodule', 'observed_submodules': ['DRIVER_13', 'DRIVER_7'],
               'selected_file_kinds': {'20261006/CELL/sequence_18.log': 'sequence'}}
    fixed, repairs = repair_filename_domain(settings, rows, context)
    assert repairs and pattern not in fixed.file_patterns
    assert match_file(fixed, 'DRIVER_13_18.log') == dict(submodule='DRIVER_13', hour='18')
    fixed, _ = generalize_file_patterns(fixed, rows, context)
    assert match_file(fixed, 'DRIVER_7_03.log') == dict(submodule='DRIVER_7', hour='03')
    assert match_file(fixed, 'sequence_18.log') is None
    assert inspect_settings(fixed, rows, context)['complete']
    assert repair_filename_domain(fixed, rows, context) == (fixed, [])


def test_filename_domain_repair_requires_evidence_and_preserves_unknown_fields():
    rows, settings = literal()
    settings.file_patterns = [r'^DRIVER_(?P<submodule>\d+)_(?P<partition>\d+)\.log$']
    assert repair_filename_domain(settings, rows, CONTEXT) == (settings, [])
    settings.file_patterns = [r'^unrelated/.*\.log$']
    assert repair_filename_domain(settings, rows, CONTEXT) == (settings, [])
    settings.file_patterns = [r'^20261006/DRIVER_\d+_18\.log$']
    context = {**CONTEXT, 'log_type': 'submodule', 'selected_file_kinds': {'other/DRIVER_13_18.log': 'alarm'}}
    assert repair_filename_domain(settings, rows, context) == (settings, [])


def test_partial_owner_repair_does_not_reassign_mixed_peer():
    rows, settings = literal()
    peer = source(owner='DRIVER_13', name='DRIVER_13_03.log', messages=[
        '[DRIVER_13] Run A mode.', '[DRIVER_7] Run B mode.', '[DRIVER_13] End A mode [SUCCESS]'])
    rows.lines = peer.block
    settings.file_patterns = [r'^DRIVER_(?P<submodule>\d+)_(?P<hour>\d{2})\.log$']
    assert repair_filename_domain(settings, rows, CONTEXT) == (settings, [])


def test_missing_owner_is_repaired_locally_without_assigning_sparse_or_mixed_rotations():
    rows, settings = literal()
    sparse = source(owner='DRIVER_13', name='DRIVER_13_03.log', messages=['read value = 1'])
    mixed = source(owner='DRIVER_7', name='DRIVER_7_18.log', messages=[
        '[DRIVER_7] Run A mode.', '[DRIVER_9] Run B mode.'])
    rows.lines = sparse.block + mixed.block
    settings.file_patterns = [r'^DRIVER_\d+_(?P<hour>\d{2})\.log$']
    fixed, repairs = repair_filename_domain(settings, rows, CONTEXT)
    assert repairs
    assert match_file(fixed, 'DRIVER_13_18.log') == dict(submodule='DRIVER_13', hour='18')
    assert match_file(fixed, 'DRIVER_13_03.log') == dict(hour='03')
    assert match_file(fixed, 'DRIVER_7_18.log') == dict(hour='18')


def test_verified_hour_and_numbered_owner_family_cover_other_files():
    rows,settings=literal()
    context={**CONTEXT,'log_type':'submodule','observed_submodules':['DRIVER_13','DRIVER_7'],
        'selected_file_kinds':{'sequence_18.log':'sequence','20261006.log':'alarm'}}
    fixed,repairs=generalize_file_patterns(settings,rows,context)
    assert repairs and repairs[0]['repair_kind']=='file_variable_slots'
    assert match_file(fixed,'DRIVER_7_03.log')==dict(submodule='DRIVER_7',hour='03')
    assert match_file(fixed,'DRIVER_204_23.log')==dict(submodule='DRIVER_204',hour='23')
    assert match_file(fixed,'DRIVER_204_24.log') is None
    # -612: another name family reads through the last, general fallback; other kinds still do not
    assert match_file(fixed,'OTHER_7_03.log')==dict(submodule='OTHER_7',hour='03')
    for name in ('sequence_03.log','20261007.log','DRIVER_7_03.log.bak'):
        assert match_file(fixed,name) is None
    assert inspect_settings(fixed,rows,context)['complete']
    assert generalize_file_patterns(fixed,rows,context)==(fixed,[])


def test_name_first_seen_on_another_day_still_reads_as_submodule():
    # -612: the model listed the sample's own names (as gpt-4o did on the 10/07 showcase). A file made only at an
    # event on another day must not become an unknown-kind file; sequence/alarm names stay out.
    rows,_=literal(owner='Submodule2')
    rows.lines=source(owner='AGN_GSP',name='AGN_GSP_18.log').block
    _,settings=config(r'^Submodule\d+_\d+\.log$')
    settings.file_patterns.append(r'^AGN_GSP_\d+\.log$')
    names,owners=source_file_context([rows],CONTEXT)
    context={**CONTEXT,'log_type':'submodule','observed_submodules':owners,
             'selected_file_kinds':{**names,'20261006/sequence_18.log':'sequence','Module2_alarm/20261006.log':'alarm'}}

    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:
            return await runner.run(dict(operation='settings',settings=settings.model_dump(mode='json'),
                sample=rows.model_dump(mode='json'),context=context),worker=CHECK_WORKER)
        finally:
            await runner.close()
    result=asyncio.run(run())
    assert result['complete'],result
    from parsing.proposal_stages import ProfileSettings
    saved=ProfileSettings.model_validate_json(json.dumps(result['settings']))
    for name in ('PHY_GAS01_09.log','VALUE_INTERLOCK_23.log','AGN_GSP_07.log'):
        assert match_file(saved,name)==dict(submodule=name[:-7],hour=name[-6:-4])
    for name in ('sequence_09.log','20261007.log','PHY_GAS01_24.log','PHY_GAS01_09.log.bak','9LOT_09.log'):
        assert match_file(saved,name) is None
    assert not any(re.match(rx,'PHY_GAS01_09.log') for rx in saved.process_file_patterns)
    assert generalize_file_patterns(saved,rows,context)==(saved,[])


def test_single_owner_does_not_prove_numbered_family():
    rows,settings=literal()
    fixed,repairs=generalize_file_patterns(settings,rows,CONTEXT)
    assert repairs
    assert match_file(fixed,'DRIVER_13_03.log')==dict(submodule='DRIVER_13',hour='03')
    assert not any(r'DRIVER_\d+' in rx for rx in fixed.file_patterns)
    # -612: an unseen name is read by the general fallback only, which owns no selected file
    assert match_file(fixed.model_copy(update={'file_patterns':fixed.file_patterns[-1:]}),
                      'DRIVER_14_03.log')==dict(submodule='DRIVER_14',hour='03')
    assert re.match(fixed.file_patterns[0],'DRIVER_13_18.log')


@pytest.mark.parametrize('name',['DRIVER_13_07.log','DRIVER_13_18_18.log'])
def test_nonmatching_or_ambiguous_number_is_not_guessed_as_hour(name):
    rows,settings=literal(filename=name)
    fixed,repairs=generalize_file_patterns(settings,rows,CONTEXT)
    assert 'hour' not in match_file(fixed,name)
    assert match_file(fixed,name.replace('07','04').replace('_18','_04')) is None


def test_different_timestamp_peer_blocks_unproven_widening():
    rows,settings=literal()
    peer=source(owner='DRIVER_13',name='DRIVER_13_03.log')  # raw timestamps still 18:00
    rows.lines=peer.block
    fixed,repairs=generalize_file_patterns(settings,rows,CONTEXT)
    assert fixed==settings and not repairs


def test_single_row_rotation_confirms_but_does_not_originate_hour_pattern():
    rows,settings=literal()
    peer=source(owner='DRIVER_13',name='DRIVER_13_03.log',
                messages=['[DRIVER_13] Run TASK mode.'])
    peer.block[0].text=peer.block[0].text.replace('18:00:00','03:00:00')
    rows.lines=peer.block
    settings.file_patterns=[r'^DRIVER_13_18\.log$',r'^DRIVER_13_\d{2}\.log$']
    fixed,repairs=generalize_file_patterns(settings,rows,CONTEXT)
    assert repairs
    assert match_file(fixed,'DRIVER_13_03.log')==dict(submodule='DRIVER_13',hour='03')
    assert inspect_settings(fixed,rows,CONTEXT)['complete']


def test_settings_reject_confirmed_hour_hidden_by_broad_first_pattern():
    rows,settings=literal()
    settings.file_patterns=[r'^DRIVER_13_\d{2}\.log$',
                            r'^DRIVER_13_(?P<hour>\d{2})\.log$']
    checked=inspect_settings(settings,rows,CONTEXT)
    assert not checked['complete']
    assert 'missing_file_hour_capture' in checked['issues'][0]['problems']
    fixed,repairs=generalize_file_patterns(settings,rows,CONTEXT)
    assert repairs and inspect_settings(fixed,rows,CONTEXT)['complete']


def test_date_and_hour_are_preserved_but_process_owner_is_not_widened():
    rows,settings=literal(filename='trace_DRIVER_13_20261006_18.txt')
    settings.process_file_patterns=list(settings.file_patterns)
    fixed,repairs=generalize_file_patterns(settings,rows,{**CONTEXT,'observed_submodules':['DRIVER_13','DRIVER_7']})
    assert repairs
    assert match_file(fixed,'trace_DRIVER_7_20261108_04.txt')==dict(submodule='DRIVER_7',date='20261108',hour='04')
    import re
    assert any(re.match(rx,'trace_DRIVER_13_20261108_04.txt') for rx in fixed.process_file_patterns)
    assert not any(re.match(rx,'trace_DRIVER_7_20261108_04.txt') for rx in fixed.process_file_patterns)


def test_other_kind_collision_is_rejected_instead_of_silently_claimed():
    rows,settings=literal()
    context={**CONTEXT,'log_type':'submodule','observed_submodules':['DRIVER_13','DRIVER_7'],
        'selected_file_kinds':{'DRIVER_7_03.log':'sequence'}}
    fixed,repairs=generalize_file_patterns(settings,rows,context)
    assert not any(r'DRIVER_\d+' in rx for rx in fixed.file_patterns)
    assert match_file(fixed,'DRIVER_7_03.log') is None  # -612: the general fallback excludes it too
    assert not other_kind_matches(fixed,context)
    settings.file_patterns=[r'^(?P<submodule>\w+)_(?P<hour>\d{2})\.log$']
    checked=inspect_settings(settings,rows,context)
    assert not checked['complete']
    assert 'file_pattern_matches_other_log_type' in checked['issues'][0]['problems']


def test_process_time_rotation_is_repaired_even_if_file_patterns_are_already_general():
    rows,settings=literal()
    settings.file_patterns=[r'^(?P<submodule>DRIVER_\d+)_(?P<hour>\d{2})\.log$']
    settings.process_file_patterns=[r'^DRIVER_13_18\.log$']
    fixed,repairs=generalize_file_patterns(settings,rows,CONTEXT)
    assert repairs and fixed.file_patterns[0]==settings.file_patterns[0]
    assert any(re.match(rx,'DRIVER_13_03.log') for rx in fixed.process_file_patterns)
    assert not any(re.match(rx,'DRIVER_7_03.log') for rx in fixed.process_file_patterns)


def test_worker_uses_cross_kind_source_tags_without_extra_file_reads():
    rows,settings=literal()
    sequence=source(owner='DRIVER_7').model_copy(update={'log_type':'sequence'})
    for row in sequence.block:
        row.source_file='sequence_18.log'
    names,owners=source_file_context([rows,sequence],CONTEXT)
    assert set(owners)=={'DRIVER_13','DRIVER_7'}
    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:
            return await runner.run(dict(operation='settings',settings=settings.model_dump(mode='json'),
                sample=rows.model_dump(mode='json'),context={**CONTEXT,'log_type':'submodule',
                    'selected_file_kinds':names,'observed_submodules':owners}),worker=CHECK_WORKER)
        finally:
            await runner.close()
    result=asyncio.run(run())
    assert result['complete'],result
    from parsing.proposal_stages import ProfileSettings
    saved=ProfileSettings.model_validate_json(json.dumps(result['settings']))
    assert match_file(saved,'DRIVER_7_01.log')==dict(submodule='DRIVER_7',hour='01')
    assert any(r['repair_kind']=='file_variable_slots' for r in result['server_file_repairs'])


def test_process_settings_prompt_exposes_only_observed_boundary_owners():
    from ai.toby.profile_staged_prompt import settings_messages
    from test_profile_model_provider import request
    from test_profile_fields import rows as make_rows
    rows=make_rows('[EXEC_PROC] Run PROCESS recipe.rcp mode.',
                   '[EXEC_POST] Run FUNCTION_A mode.',
                   '[UNKNOWN] Run PROCESS other.rcp mode.')
    data=json.loads(settings_messages(request().model_copy(update={'sample':rows}))[1]['content'])
    evidence=data['process_settings_evidence']
    assert [(e['submodule'],e['explicit_type_token']) for e in evidence]==[('EXEC_PROC','PROC'),('UNKNOWN',None)]
