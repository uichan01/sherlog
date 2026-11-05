"""Alarm headers preserve fields independently of the selected Process PM."""
import asyncio
import json
import re

import pytest

from parsing.engine import parse_sample_lines
from parsing.profile import ParsingProfile
from parsing.proposal_stages import ProfileSettings, inspect_settings, preserve_alarm_payload
from test_profile_model_provider import request
from test_profile_repairs import sample
from test_profile_staged import impl, response, settings


MESSAGES=['[LOGGER] [ACT][000723][CHAMBER_B][Severity:2]',
          '[LOGGER] [CLR][000723][CHAMBER_C][Severity:1]']


def overlong():
    config=ProfileSettings.model_validate(settings('alarm'))
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] \[LOGGER\] \[(?P<action>\w+)\]\[\d+\]\[[^\]]+\]\s*'
    return config


@pytest.mark.parametrize('selected_pm',['CELL_A',None])
def test_unknown_or_different_pm_payload_survives_without_guessing_roles(selected_pm):
    rows=sample(MESSAGES,kind='alarm')
    context=dict(log_type='alarm',selected_pm=selected_pm)
    original=overlong()
    assert 'consumed_without_capture:alarm_payload' in inspect_settings(original,rows,context)['issues'][0]['problems']
    fixed=preserve_alarm_payload(original,rows,context)
    checked=inspect_settings(fixed,rows,context)
    assert checked['complete'], checked['issues']
    for row,message in zip(rows.block,MESSAGES):
        found=re.match(fixed.header.regex,row.text)
        assert found.groupdict()=={'ts':'2026-10-06 18:00:00'}
        assert row.text[found.end():]==message
    assert preserve_alarm_payload(fixed,rows,context)==fixed


def test_fully_captured_multi_pm_header_is_unchanged():
    rows=sample(MESSAGES,kind='alarm')
    config=overlong()
    config.header.regex=(r'^\[(?P<ts>[^\]]+)\] \[(?P<logger>\w+)\] '
        r'\[(?P<action>\w+)\]\[(?P<alarm_id>\d+)\]\[(?P<module>[^\]]+)\]\s*')
    context=dict(log_type='alarm',selected_pm='CELL_A')
    assert preserve_alarm_payload(config,rows,context)==config
    assert inspect_settings(config,rows,context)['complete']


def test_pm_named_group_is_rejected_before_header_is_frozen():
    rows=sample(['[CHAMBER_B] ACT alarm_id=000723'],kind='alarm')
    config=overlong()
    config.header.regex=r'^\[(?P<ts>[^\]]+)\] \[(?P<pm>[^\]]+)\]\s*'
    checked=inspect_settings(config,rows,dict(log_type='alarm',selected_pm='CELL_A'))
    assert not checked['complete']
    assert 'wrong_header_group:pm_use_module' in checked['issues'][0]['problems']


def test_unrepairable_header_is_rejected_before_settings_are_frozen():
    rows=sample(MESSAGES,kind='alarm')
    config=overlong()
    # Unsupported nested timestamp expression: do not rewrite arbitrary regex.
    config.header.regex=config.header.regex.replace(r'(?P<ts>[^\]]+)',r'(?P<ts>(?:[^\]]+))')
    context=dict(log_type='alarm',selected_pm='CELL_A')
    assert preserve_alarm_payload(config,rows,context)==config
    checked=inspect_settings(config,rows,context)
    assert not checked['complete']
    assert all('consumed_without_capture:alarm_payload' in row['problems'] for row in checked['issues'])


def test_staged_generation_preserves_alarm_fields_through_saved_data_parser():
    rows=sample(MESSAGES,kind='alarm')
    value=request().model_copy(update={'sample':rows,'selected_pm':'CELL_A'})
    calls=[]
    def handler(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        calls.append(data)
        if 'current_rules' not in data:
            return response(dict(settings=overlong().model_dump(mode='json'),reasons=['header']))
        groups=[]
        for group in data['message_groups']:
            assert all(row['message'].startswith('[LOGGER]') for row in group['lines'])
            rules=[dict(id=action,regex=(r'^\[(?P<logger>\w+)\] \['+action+
                r'\]\[(?P<alarm_id>\d+)\]\[(?P<module>[^\]]+)\]\[Severity:(?P<severity>\d+)\]$'),
                event_type='alarm_'+action.lower()) for action in ('ACT','CLR')]
            # Each group owns only its actually observed action.
            rules=[rule for rule in rules if any('['+rule['id']+']' in row['message'] for row in group['lines'])]
            groups.append(dict(group_id=group['group_id'],rules=rules))
        return response(dict(groups=groups,reasons=['preserve each raw field']))
    output=asyncio.run(impl(handler).generate(value,max_output_tokens=8000))
    profile=ParsingProfile.model_validate_json(output.profile_json)
    events=parse_sample_lines([(row.line_no,row.text) for row in rows.block],
        source_file=rows.block[0].source_file,log_profile=profile.log_types[0],profile_version=profile.version_id)
    assert len(calls)==2
    assert [e.pm for e in events]==['CHAMBER_B','CHAMBER_C']
    assert [e.attrs['alarm_id'] for e in events]==['000723','000723']
    assert [str(e.attrs['severity']) for e in events]==['2','1']
    assert [e.event_type.value for e in events]==['alarm_act','alarm_clr']
