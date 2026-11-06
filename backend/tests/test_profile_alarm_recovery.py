"""A missed observed alarm action can be repaired without a catch-all rule."""
import asyncio
import json
from pathlib import Path

from ai.toby.profile_staged import StagedProfileProposalProvider
from parsing.proposal_alarm_recovery import recover_observed_alarm_rules
from parsing.proposal_order import resolve_order
from parsing.profile import ParsingProfile
from parsing.sampling import select_sample
from test_profile_staged import impl, response
from test_profile_model_provider import request


ROOT = Path(__file__).resolve().parents[2]
ALARM = ROOT / 'synthetic_logs' / 'team' / 'Module1_alarm' / '20261006.log'
DEFAULT = ROOT / 'backend' / 'parsing' / 'profiles' / 'dummy_etch.json'


def observed_alarm_sample():
    return select_sample([(ALARM.name, ALARM)], 'alarm')


def alarm_kind():
    profile = ParsingProfile.model_validate_json(DEFAULT.read_text(encoding='utf-8'))
    return next(kind for kind in profile.log_types if kind.log_type == 'alarm')


def test_source_recovery_reads_actual_team_alarm_without_hiding_unknown_lines():
    sample = observed_alarm_sample()
    kind = alarm_kind()
    kind = kind.model_copy(update={'rules':[rule for rule in kind.rules if rule.id in ('act','clr')]})
    profile = ParsingProfile.model_validate(dict(name='source-check', version=1, status='draft', source='llm',
                                                 log_types=[kind]))
    context = dict(selected_pm='Module1', pm_aliases={'PM1':'Module1'}, target_date='20261006')
    profile, checked, _, _ = resolve_order(profile, sample, {}, context)
    assert checked['problem_counts']['no_rule_matched'] == 1
    repaired, repairs = recover_observed_alarm_rules(profile, sample, checked)
    repaired, checked, template_issues, _ = resolve_order(repaired, sample, {}, context)
    assert checked['complete'] and not template_issues
    assert checked['passed'] == 9 and len(repairs) == 1
    assert repairs[0]['line_no'] == 5
    assert any(rule.event_type.value == 'alarm_rcv' for rule in repaired.log_types[0].rules)
    assert recover_observed_alarm_rules(repaired, sample, checked)[1] == []


def test_active_generator_recovers_unmatched_alarm_after_model_repairs():
    sample = observed_alarm_sample()
    value = request().model_copy(update={'sample':sample, 'selected_pm':'Module1',
                                         'pm_aliases':{'PM1':'Module1'}, 'target_date':'20261006'})
    kind = alarm_kind()
    settings = kind.model_dump(mode='json', exclude={'rules','log_type'})
    act, clr = [rule.model_dump(mode='json', exclude={'template'}) for rule in kind.rules if rule.id in ('act','clr')]
    calls = []

    def handler(http_request):
        data = json.loads(json.loads(http_request.content)['messages'][1]['content'])
        calls.append(data)
        if 'current_rules' not in data:
            return response(dict(settings=settings, reasons=['observed header']))
        groups = []
        for group in data['message_groups']:
            text = group['lines'][0]['message']
            rules = [act] if '[ACT]' in text else [clr] if '[CLR]' in text else []
            groups.append(dict(group_id=group['group_id'], rules=rules))
        return response(dict(groups=groups, reasons=['observed action']))

    result = asyncio.run(impl(handler).generate(value, max_output_tokens=8000))
    profile = ParsingProfile.model_validate_json(result.profile_json)
    assert result.attempts[-1].outcome == 'valid'
    assert len(calls) >= 4
    assert result.field_validation.sample_rows == 9
    assert result.field_validation.review_required['server_source_rule_repairs'] >= 1
    assert {'alarm_act','alarm_clr','alarm_rcv'} == {rule.event_type.value for rule in profile.log_types[0].rules}


def test_unknown_alarm_prose_is_not_silently_recovered():
    sample = observed_alarm_sample()
    row = sample.block[0].model_copy(update={'text':'[2026/10/06 03:32:51.144][SCAMS] notice without brackets'})
    sample = sample.model_copy(update={'block':[row], 'lines':[], 'total_lines':1})
    kind = alarm_kind().model_copy(update={'rules':[rule for rule in alarm_kind().rules if rule.id=='act']})
    profile = ParsingProfile.model_validate(dict(name='source-check',version=1,status='draft',source='llm',
                                                 log_types=[kind]))
    profile, checked, _, _ = resolve_order(profile, sample, {}, {'target_date':'20261006'})
    _, repairs = recover_observed_alarm_rules(profile, sample, checked)
    assert not repairs
