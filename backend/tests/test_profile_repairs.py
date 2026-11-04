"""Executed DATA feedback, bounded repairs, evidence regressions and call accounting."""
import asyncio
import copy
import json

import httpx
import pytest

from api.catalog_runner import CatalogRunner
from api.errors import ApiError
from api.proposal_provider import aggregate_usage, ProposalAttempt, ProviderUsage, ProposalBudgetExceeded
from ai.toby.profile_provider import CHECK_WORKER
from parsing.profile import ParsingProfile
from parsing.proposal_validation import check_sample
from parsing.sampling import LogSample, SampleLine
from test_profile_model_provider import completion, prepare, provider, request
from test_profile_proposals import post, count
from test_profiles_api import running, error


def sample(messages, kind='sequence'):
    rows = [SampleLine(source_file='20261006/'+kind+'.log', line_no=i+1,
        text='[2026-10-06 18:00:00] '+text, shape=text) for i, text in enumerate(messages)]
    return LogSample(log_type=kind, seed=0, total_lines=len(rows), max_tokens=18000,
                     used_tokens=100, block=rows, lines=[], shapes=[])


def with_rules(rules, *, kind='sequence', **options):
    data = completion(kind)
    reply = json.loads(data['choices'][0]['message']['content'])
    reply['profile']['log_types'][0].update(rules=rules, **options)
    data['choices'][0]['message']['content'] = json.dumps(reply)
    return data


ERROR_RULE = dict(id='err', regex=r'^ERROR : (?P<error>.+)$', template='ERROR : <*>', event_type='error', level='ERROR')
PARAM_RULE = dict(id='value', regex=r'^(?P<param_name>\w+) = (?P<param_value>[\d.]+) (?P<param_unit>\w+)$',
                  template='<*> = <*> <*>', event_type='param')


def test_real_parser_feedback_and_full_sample_recheck_prevent_error_downgrade():
    value = request().model_copy(update={'sample': sample(['ERROR : Jam detected', 'Latency = 80 ms'])})
    downgraded = {**ERROR_RULE, 'event_type': 'info', 'level': 'INFO'}
    def patch_response(patch):
        data = completion()
        data['choices'][0]['message']['content'] = json.dumps(patch)
        return data
    replies = [with_rules([ERROR_RULE]),
        patch_response(dict(replacements=[dict(rule_id='err',rules=[downgraded])],reasons=['invalid change'])),
        patch_response(dict(additions=[dict(group_id='G002',rules=[PARAM_RULE])],reasons=['add unmatched parameter']))]
    sent = []
    def handler(req):
        sent.append(json.loads(req.content)['messages'])
        return httpx.Response(200, json=replies[len(sent)-1])
    output = asyncio.run(provider(handler).generate(value, max_output_tokens=8000))
    assert [a.outcome for a in output.attempts] == ['sample_invalid', 'schema_invalid', 'valid']
    assert [a.sample_passed for a in output.attempts] == [1, None, 2]
    feedback = json.loads(sent[1][1]['content'])['validation_feedback']
    assert feedback['failures'][0]['raw'].endswith('Latency = 80 ms')
    assert feedback['failures'][0]['captured']['params'] == []
    assert feedback['validated_examples'][0]['captured']['event_type'] == 'error'
    next_feedback = json.loads(sent[2][1]['content'])['validation_feedback']
    assert next_feedback['patch_error']['stage'] == 'patch_validation'
    assert next_feedback['failures'][0]['raw'].endswith('Latency = 80 ms')
    assert json.loads(sent[2][1]['content'])['locked_rule_ids'] == ['err']
    assert json.loads(output.profile_json)['log_types'][0]['rules'][0]['event_type'] == 'error'
    assert all(len(m) == 2 for m in sent[1:])  # Canonical scoped context, no replayed full draft.


def test_schema_feedback_is_used_without_ever_saving_the_invalid_draft():
    bad = completion()
    reply = json.loads(bad['choices'][0]['message']['content'])
    reply['profile']['log_types'][0]['rules'][0]['param_unit'] = 'ms'
    bad['choices'][0]['message']['content'] = json.dumps(reply)
    calls = []
    def handler(req):
        calls.append(json.loads(req.content))
        return httpx.Response(200, json=bad if len(calls) == 1 else completion())
    output = asyncio.run(provider(handler).generate(request(), max_output_tokens=8000))
    assert len(calls) == 2
    feedback = json.loads(calls[1]['messages'][-1]['content'])['validation_feedback']
    assert feedback['stage'] == 'profile_schema'
    assert feedback['errors'][0]['field'].endswith('param_unit')
    assert output.attempts[0].outcome == 'schema_invalid'


def test_identifier_fragments_optional_args_and_unseen_identifier_values():
    bad_rule = dict(id='run', regex=r'^\[Unit(?P<submodule>\d+)\] Run TASK(?P<function>\d+) mode\.$',
                    template='[<*>] Run <*> mode.', event_type='function_run')
    good_rule = {**bad_rule, 'regex': r'^\[(?P<submodule>\w+)\] Run (?P<function>\w+)(?: (?P<args>.*?))? mode\.$'}
    def profile_for(rule):
        return ParsingProfile.model_validate(json.loads(with_rules([rule])['choices'][0]['message']['content'])['profile'])
    rows = sample(['[Unit31] Run TASK8 mode.', '[Unit31] Run TASK8 arg1 mode.'])
    checked = check_sample(rows, profile_for(bad_rule))
    assert not checked['complete']
    assert 'identifier_fragment:submodule' in checked['issues'][0]['problems']
    assert checked['issues'][0]['captured']['submodule'] == '31'
    fixed = check_sample(rows, profile_for(good_rule))
    assert fixed['complete'] and fixed['passed'] == 2
    # Different names/arguments, never present in the repair sample.
    held_out = check_sample(sample(['[OTHER_A] Run CALL_B x y mode.']), profile_for(good_rule))
    assert held_out['complete']
    assert held_out['examples'][0]['captured']['function'] == 'CALL_B'


def test_missing_process_map_and_file_marker_are_feedback_not_fabricated_defaults():
    rule = dict(id='step', regex=r'^===> \[(?P<submodule>\w+)\] Run Step (?P<step_no>\d+) mode\.$',
                template='===> [<*>] Run Step <*> mode.', event_type='step_run')
    value = with_rules([rule])
    profile = ParsingProfile.model_validate(json.loads(value['choices'][0]['message']['content'])['profile'])
    checked = check_sample(sample(['===> [PROCESS_A] Run Step 9 mode.']), profile)
    assert 'process_type_unknown' in checked['issues'][0]['problems']
    assert 'missing_process_file_pattern' in checked['issues'][0]['problems']
    assert checked['issues'][0]['captured']['attrs']['step_no'] == '9'


def test_repair_prompt_is_counted_before_call_and_budget_overflow_stops():
    calls = []
    bad = completion()
    bad['choices'][0]['message']['content'] = '{}'
    def handler(req):
        calls.append(req)
        return httpx.Response(200, json=bad)
    impl = provider(handler, lambda model, messages: 100 if len(messages) == 2 else 22001)
    with pytest.raises(ProposalBudgetExceeded):
        asyncio.run(impl.generate(request(), max_output_tokens=8000))
    assert len(calls) == 1


def test_api_records_all_attempts_without_treating_the_sum_as_one_context(running):
    counts = {}
    def handler(req):
        sent = json.loads(json.loads(req.content)['messages'][1]['content'])
        kind = sent['log_type']
        counts[kind] = counts.get(kind, 0) + 1
        data = completion(kind, sent['name'])
        data['usage']['prompt_tokens'] = 18000
        if counts[kind] < 3:
            data['choices'][0]['message']['content'] = '{}'
        return httpx.Response(200, json=data)
    client, runtime = prepare(running, handler)
    response = post(client)
    assert response.status_code == 201, response.text
    generation = response.json()['generation']
    assert count(runtime) == 1
    assert all(n == 3 for n in counts.values())
    assert generation['aggregate_usage']['sequence']['input_tokens'] == 54000
    assert generation['usage']['sequence']['input_tokens'] == 18000
    assert len(generation['attempts']['sequence']) == 3
    assert 'OK V1' not in json.dumps(generation)


def test_api_repair_budget_failure_is_422_and_stores_nothing(running):
    data = completion()
    data['choices'][0]['message']['content'] = '{}'
    client, runtime = prepare(running, lambda req: httpx.Response(200, json=data))
    runtime.proposals.provider.count_tokens = lambda model, messages: 100 if len(messages) == 2 else 22001
    error(post(client), 422, 'TOKEN_BUDGET_EXCEEDED')
    assert count(runtime) == 0


def test_missing_usage_is_not_reported_as_a_complete_sum():
    attempts = [ProposalAttempt(attempt=1, counted_input_tokens=100, outcome='schema_invalid', usage=None),
                ProposalAttempt(attempt=2, counted_input_tokens=200, outcome='valid',
                                usage=ProviderUsage(input_tokens=190, output_tokens=20))]
    assert aggregate_usage(attempts).model_dump() == dict(input_tokens=None, output_tokens=None)


def test_generated_regex_worker_timeout_is_reaped():
    async def run():
        data = with_rules([dict(id='bad', regex=r'^(a+)+$', template='a<*>', event_type='info')])
        profile = json.loads(data['choices'][0]['message']['content'])['profile']
        runner = CatalogRunner(timeout=0.5, max_workers=1)
        try:
            with pytest.raises(ApiError) as raised:
                await runner.run(dict(sample=sample(['a'*100+'!']).model_dump(mode='json'), profile=profile), worker=CHECK_WORKER)
            assert raised.value.code == 'QUERY_BUDGET_EXCEEDED'
            assert not runner.children and runner.active == 0
        finally:
            await runner.close()
    asyncio.run(run())
