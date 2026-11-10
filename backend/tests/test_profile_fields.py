"""Role/value correctness, source anchors and unseen-identifier probes."""
import json
import re

import pytest

from parsing.profile import ParsingProfile
from parsing.proposal_validation import check_sample
from parsing.proposal_fields import source_observations,numeric_label
from test_profile_repairs import sample, with_rules

CONTEXT = dict(selected_pm='CELL_7', pm_aliases={'ALIAS_7':'CELL_7'}, target_date='20261006')
HEADER = dict(regex=r'^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\]\s*', ts_format='%Y-%m-%d %H:%M:%S')
PARAM = dict(id='param', regex=r'^\[(?P<submodule>\w+)\] (?P<param_name>\w+) = (?P<param_value>[\d.]+)(?: (?P<param_unit>\w+))?$',
             template='[<*>] <*> = <*>', event_type='param')
RUN = dict(id='run', regex=r'^\[(?P<submodule>\w+)\] Run (?P<function>\w+) mode\.$',
           template='[<*>] Run <*> mode.', event_type='function_run')


def candidate(rules, header=HEADER, kind='sequence'):
    reply = with_rules(rules, header=header, kind=kind)
    return ParsingProfile.model_validate(json.loads(reply['choices'][0]['message']['content'])['profile'])


def rows(*messages, kind='sequence'):
    value = sample(messages, kind=kind)
    for line in value.block:
        line.text = line.text.replace('] ', '][CELL_7] ', 1)
    return value


def test_pm_role_and_raw_submodule_unit_are_required_even_when_data_required_fields_pass():
    header = {**HEADER, 'regex': HEADER['regex'].replace('?P<module>', '?P<submodule>')}
    rule = {**PARAM, 'regex': r'^\[DEVICE_A\] Pressure = (?P<param_value>[\d.]+) Pa$', 'param_name':'Pressure'}
    checked = check_sample(rows('[DEVICE_A] Pressure = 12.3 Pa'), candidate([rule], header), context=CONTEXT)
    issue = checked['issues'][0]
    assert not checked['complete']
    assert {'missing_capture:module','role_conflict:submodule_is_pm',
            'missing_or_wrong_capture:submodule','missing_or_wrong_capture:param_unit'} <= set(issue['problems'])
    assert issue['source_fields']['submodule']['value'] == 'DEVICE_A'
    assert issue['source_fields']['param_unit']['value'] == 'Pa'


@pytest.mark.parametrize('unit', ['Pa', 'ms', 'sccm', None])
def test_source_values_units_and_identifiers_survive_parser_and_variation_probes(unit):
    suffix = '' if unit is None else ' '+unit
    checked = check_sample(rows('[DEVICE_A] Pressure = 12.3'+suffix), candidate([PARAM]), context=CONTEXT)
    assert checked['complete'], checked['issues']
    assert checked['probe_total'] == checked['probe_passed'] == 2
    assert checked['examples'][0]['captured']['submodule'] == 'DEVICE_A'
    assert checked['examples'][0]['captured']['params'][0]['unit'] == unit


@pytest.mark.parametrize('key,value,label',[('channel_id','PV-A','Pressure'),
                                         ('sensor_ref','R7-B','Outlet Pressure')])
def test_metadata_assignment_before_numeric_label_is_not_part_of_parameter_name(key,value,label):
    rule=dict(id='numeric',regex=r'^\[(?P<submodule>\w+)\] '+key+r'=(?P<reference>\S+) '
              +re.escape(label)+r': (?P<param_value>[\d.]+) (?P<param_unit>\w+)$',
              param_name=label,template='[<*>] '+key+'=<*> '+label+': <*>',event_type='param')
    checked=check_sample(rows('[DEVICE_A] '+key+'='+value+' '+label+': 12.3 Pa'),candidate([rule]),context=CONTEXT)
    assert checked['complete'],checked['issues']
    assert checked['examples'][0]['verified_anchors']['params'][0]['name']==label
    wrong={**rule,'param_name':'Different'}
    checked=check_sample(rows('[DEVICE_A] '+key+'='+value+' '+label+': 12.3 Pa'),candidate([wrong]),context=CONTEXT)
    assert 'wrong_capture:param_name' in checked['issues'][0]['problems']
    assert checked['issues'][0]['source_fields']['param_name']['value']==label


def test_uncaptured_ambiguous_prefix_is_not_claimed_as_a_verified_parameter_label():
    text='reference=R7-B Outlet Pressure: 12.3 Pa'
    assert numeric_label(text,text.index('12.3'),{}) is None
    text='Outlet Pressure: 12.3 Pa'
    assert numeric_label(text,text.index('12.3'),{})=='Outlet Pressure'


def test_unmatched_assignment_reports_actual_token_constraint_without_rewriting_rule():
    rule=dict(id='token',regex=r'^\[(?P<submodule>\w+)\] Message source_ref=(?P<source_ref>\w+)$',
              template='[<*>] Message source_ref=<*>',event_type='info')
    profile=candidate([rule])
    before=profile.model_dump(mode='json')
    checked=check_sample(rows('[DEVICE_A] Message source_ref=REF-A.2'),profile,context=CONTEXT)
    assert not checked['complete']
    assert checked['issues'][0]['capture_value_mismatches']==[
        dict(rule_id='token',field='source_ref',observed_value='REF-A.2',
             capture_pattern=r'\w+',source='raw_assignment_token')]
    assert profile.model_dump(mode='json')==before


def test_assignment_diagnostics_skip_nested_expressions_and_respect_limit():
    from parsing.proposal_fields import assignment_capture_mismatches
    from types import SimpleNamespace
    rules=[SimpleNamespace(id='nested',regex=r'(?P<other>(?:A|B))'),
           SimpleNamespace(id='simple',regex=r'(?P<ref>\w+)')]
    result=assignment_capture_mismatches('other=X ref=A-1 ref=B-2',rules,limit=1)
    assert len(result)==1 and result[0]['observed_value']=='A-1'


def test_a_literal_function_or_template_fails_the_identifier_probe():
    fixed = {**RUN, 'regex': RUN['regex'].replace(r'(?P<function>\w+)', r'(?P<function>TRANSFER)'),
             'template':'[<*>] Run TRANSFER mode.'}
    checked = check_sample(rows('[DEVICE_A] Run TRANSFER mode.'), candidate([fixed]), context=CONTEXT)
    assert not checked['complete']
    issue = checked['issues'][0]
    assert 'identifier_probe:function' in issue['problems']
    probe = next(p for p in issue['identifier_probes'] if p['field']=='function')
    assert probe['synthetic'] and probe['expected_value'] != 'TRANSFER'


def test_wrong_former_values_and_arbitrary_attrs_are_not_frozen_as_truth():
    value = rows('[DEVICE_A] Run TRANSFER mode.')
    key = value.block[0].source_file+':1'
    old = {key:dict(submodule='CELL_7', function='WRONG', event_type='info', attrs={'wrong':'former model guess'})}
    checked = check_sample(value, candidate([RUN]), old, context=CONTEXT)
    assert checked['complete'], checked['issues']
    assert checked['protected'][key]['submodule'] == 'DEVICE_A'
    assert 'attrs' not in checked['protected'][key]


def test_relabelling_a_numeric_assignment_as_info_cannot_hide_a_missing_value_or_unit():
    info = dict(id='info', regex=r'^\[(?P<submodule>\w+)\] Pressure = (?P<reading>[\d.]+) Pa$',
                template='[<*>] Pressure = <*> Pa', event_type='info')
    checked = check_sample(rows('[DEVICE_A] Pressure = 12.3 Pa'), candidate([info]), context=CONTEXT)
    assert not checked['complete']
    assert 'missing_capture:param_value' in checked['issues'][0]['problems']


def test_same_text_at_two_distinct_pm_and_submodule_positions_is_allowed():
    checked = check_sample(rows('[CELL_7] Run TRANSFER mode.'), candidate([RUN]), context=CONTEXT)
    assert checked['complete'], checked['issues']


def test_alarm_pm_is_read_from_each_row_instead_of_overwritten_by_the_selection():
    rule = dict(id='act', regex=r'^ACT (?P<alarm_id>\w+)$', template='ACT <*>', event_type='alarm_act')
    value = rows('ACT A100', kind='alarm')
    value.block[0].text = value.block[0].text.replace('[CELL_7]', '[OTHER_9]')
    checked = check_sample(value, candidate([rule],kind='alarm'), context=CONTEXT)
    assert checked['complete'], checked['issues']
    assert checked['examples'][0]['captured']['pm'] == 'OTHER_9'


def test_known_pm_alias_is_normalized_and_does_not_become_the_submodule():
    value = rows('[DEVICE_A] Run TRANSFER mode.')
    value.block[0].text = value.block[0].text.replace('[CELL_7]', '[ALIAS_7]')
    checked = check_sample(value, candidate([RUN]), context=CONTEXT)
    assert checked['complete'], checked['issues']
    assert checked['examples'][0]['captured']['pm'] == 'CELL_7'


def test_a_partial_numeric_capture_is_not_accepted_as_a_unit_or_a_complete_value():
    rule = {**PARAM, 'regex': r'^\[(?P<submodule>\w+)\] (?P<param_name>\w+) = (?P<param_value>\d+)(?P<tail>.*)$'}
    checked = check_sample(rows('[DEVICE_A] Pressure = 1e3 Pa'), candidate([rule]), context=CONTEXT)
    assert not checked['complete']
    assert 'numeric_truncated' in checked['issues'][0]['problems']


def test_initial_source_observations_preserve_actual_spans_without_a_profile():
    raw = rows('[DEVICE_A] Pressure = 12.3 Pa').block[0].text
    fields = source_observations(raw, CONTEXT)
    assert set(fields) == {'module','submodule','param_name','param_value','param_unit'}
    for item in fields.values():
        start,end = item['span']
        assert raw[start:end] == item['value']
    assert fields['submodule']['value'] == 'DEVICE_A'


def test_quoted_function_text_does_not_become_an_observed_execution_boundary():
    raw = rows('[DEVICE_A] Note: documentation says Run TRANSFER mode.').block[0].text
    assert 'function' not in source_observations(raw, CONTEXT)


def test_unconfirmed_roles_remain_explicit_review_items_instead_of_verified_truth():
    checked = check_sample(rows('[DEVICE_A] Run TRANSFER mode.'), candidate([RUN]))
    assert checked['complete'], checked['issues']
    assert checked['review_required']['unverified_submodule_role'] == 1
    assert 'submodule' not in next(iter(checked['protected'].values()))


def test_structured_source_location_does_not_hide_function_or_parameter_evidence():
    raw='[2026-10-06 18:00:00][CELL_7] (  123-I-source.cpp ) [DEVICE_A] Run TASK mode.'
    fields=source_observations(raw,CONTEXT)
    assert fields['submodule']['value']=='DEVICE_A'
    assert fields['function']['value']=='TASK'
    for field in fields.values():
        start,end=field['span']
        assert raw[start:end]==field['value']
    raw='[2026-10-06 18:00:00][CELL_7] (  123-I-source.cpp ) Pressure = 12.3 Pa'
    fields=source_observations(raw,CONTEXT)
    assert fields['param_name']['value']=='Pressure'
    assert fields['param_value']['value']=='12.3'
    assert fields['param_unit']['value']=='Pa'


def test_alarm_metadata_tag_after_pm_is_not_assumed_to_be_a_submodule():
    value=sample(['[CLR][0123456][CELL_7][Severity:2]'],kind='alarm')
    rule=dict(id='clear',regex=r'^\[CLR\]\[(?P<alarm_id>\d+)\]\[(?P<module>\w+)\]\[Severity:(?P<severity>\d+)\]$',
              template='[CLR][<*>][<*>][Severity:<*>]',event_type='alarm_clr')
    header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S')
    checked=check_sample(value,candidate([rule],header=header,kind='alarm'),context=CONTEXT)
    assert checked['complete'],checked['issues']
    fields=source_observations(value.block[0].text,{**CONTEXT,'log_type':'alarm'})
    assert 'submodule' not in fields


def test_multiple_numeric_assignments_require_review_without_inventing_parameter_meaning():
    rule=dict(id='values',regex=r'^\[(?P<submodule>\w+)\] First=(?P<param_value>[\d.]+) '
              r'Second=(?P<second_value>[\d.]+)$',param_name='First',
              template='[<*>] First=<*> Second=<*>',event_type='param')
    checked=check_sample(rows('[DEVICE_A] First=10 Second=0.2'),candidate([rule]),context=CONTEXT)
    assert checked['review_required']['multiple_numeric_assignments']==1
    assert len(checked['examples'][0]['captured']['params'])==1
    assert checked['examples'][0]['captured']['attrs']['second_value']=='0.2'
