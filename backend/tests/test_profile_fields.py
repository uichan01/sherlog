"""Role/value correctness, source anchors and unseen-identifier probes."""
import json

import pytest

from parsing.profile import ParsingProfile
from parsing.proposal_validation import check_sample
from parsing.proposal_fields import source_observations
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
