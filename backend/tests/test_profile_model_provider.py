"""Real provider over a controlled HTTP transport; model quality is tested separately."""
import asyncio
import copy
import json

import httpx
import pytest

from api.config import AiConnection
from api.proposal_provider import MAX_REPAIRS, InvalidProposalResponse, ProposalInput
from ai.toby.profile_prompt import PROMPT_VERSION, build_messages
from ai.toby.profile_provider import ProfileProposalProvider
from ai.toby.profile_staged import StagedProfileProposalProvider
from api.proposal_provider import ProposalProviderFailure
from parsing.sampling import LogSample, SampleLine, ShapeCount
from test_profile_proposals import body, count, post
from test_profiles_api import error, profile, running

KEY = 'private-profile-test-key'


def request():
    line = SampleLine(source_file='20261006/sequence.log', line_no=1,
                      text='[2026-10-06 18:00:00] OK V1', shape='OK <*>')
    return ProposalInput(name='candidate', version=1, instructions='', sample=LogSample(
        log_type='sequence', seed=0, total_lines=1, max_tokens=18000, used_tokens=15,
        block=[line], lines=[], shapes=[]))


def completion(kind='sequence', name='candidate'):
    value = profile(name)
    value['source'] = 'llm'
    value['log_types'] = [item for item in value['log_types'] if item['log_type'] == kind]
    return dict(model='gpt-4o-test-snapshot', choices=[dict(finish_reason='stop',
        message=dict(content=json.dumps(dict(profile=value, reasons=['표본에 있는 형식을 추출함']))))],
        usage=dict(prompt_tokens=120, completion_tokens=90))


def provider(handler, counter=lambda model, messages: 100):
    return ProfileProposalProvider(AiConnection('https://host/v1/chat/completions', 'gpt-4o', KEY), counter,
                                   transport=httpx.MockTransport(handler))


def test_complete_prompt_is_counted_and_sent_without_credentials_or_schema_changes():
    counted, calls = [], []

    def counter(model, messages):
        counted.append((model, copy.deepcopy(messages)))
        return 100

    def handler(req):
        calls.append(json.loads(req.content))
        assert str(req.url) == 'https://host/v1/chat/completions'
        assert req.headers['Authorization'] == 'Bearer ' + KEY
        return httpx.Response(200, json=completion())

    async def run():
        impl = provider(handler, counter)
        value = request()
        assert await impl.count_input_tokens(value) == 100
        return await impl.generate(value, max_output_tokens=8000)

    output = asyncio.run(run())
    assert counted[0] == counted[1] == ('gpt-4o', calls[0]['messages'])
    assert calls[0]['max_tokens'] == 8000 and calls[0]['stream'] is False
    assert calls[0]['response_format'] == {'type':'json_object'}
    assert output.prompt_version == PROMPT_VERSION
    assert output.usage.input_tokens == 120 and output.usage.output_tokens == 90
    assert KEY not in json.dumps(calls) and KEY not in output.model_dump_json()
    assert 'step_no' in calls[0]['messages'][0]['content']


@pytest.mark.parametrize('endpoint', [
    'https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions',
    'https://host/custom/completion/',
    'https://host/v1',
])
@pytest.mark.parametrize('provider_type', [ProfileProposalProvider, StagedProfileProposalProvider])
def test_configured_endpoint_is_sent_unchanged(endpoint, provider_type):
    def handler(req):
        assert str(req.url) == endpoint
        return httpx.Response(200, json=completion())

    impl = provider_type(AiConnection(endpoint, 'gpt-4o', KEY), lambda *args: 100,
                         transport=httpx.MockTransport(handler))
    asyncio.run(impl._call(build_messages(request()), max_output_tokens=8000))


def test_context_preserves_every_selected_raw_line_and_shape_coverage():
    value = request()
    original = value.sample.block[0]
    second = original.model_copy(update={'line_no': 2, 'text': 'other V2', 'shape': 'other <*>'})
    third = original.model_copy(update={'line_no': 3, 'text': 'OK V3'})
    value.sample.lines = [second, third]
    value.sample.shapes = [ShapeCount(shape=original.shape, count=80, sampled=2),
                          ShapeCount(shape=second.shape, count=1, sampled=1),
                          ShapeCount(shape='not selected', count=1, sampled=0)]
    payload = json.loads(build_messages(value)[1]['content'])
    sample = payload['sample']
    rows = [line for group in payload['message_groups'] for line in group['lines']]
    assert sorted(rows, key=lambda row: row['line_no']) == [
        line.model_dump(include={'source_file', 'line_no', 'text'}) for line in (original, second, third)]
    assert sample['shapes'] == [shape.model_dump() for shape in value.sample.shapes]


def test_invalid_schema_diagnostics_never_log_model_text_or_extra_key(caplog):
    data = completion()
    reply = json.loads(data['choices'][0]['message']['content'])
    reply[KEY] = 'private raw sample'
    data['choices'][0]['message']['content'] = json.dumps(reply)
    with caplog.at_level('INFO', logger='sherlog.profile_proposal'):
        with pytest.raises(InvalidProposalResponse):
            asyncio.run(provider(lambda req: httpx.Response(200, json=data)).generate(request(), max_output_tokens=8000))
    assert 'profile_schema' in caplog.text and "['*']" in caplog.text
    assert KEY not in caplog.text and 'private raw sample' not in caplog.text


def test_server_input_count_over_our_budget_still_accepts_a_complete_reply():
    """-607: a mentor's private model counted 23,900 input tokens for a request we counted within budget and
    answered completely. The server's tokenizer is not ours; that reply is kept."""
    data = completion()
    data['usage'] = dict(prompt_tokens=23900, completion_tokens=6034, total_tokens=29934)
    output = asyncio.run(provider(lambda req: httpx.Response(200, json=data)).generate(request(), max_output_tokens=8000))
    assert (output.usage.input_tokens, output.usage.output_tokens) == (23900, 6034)


def test_profile_calls_send_at_most_the_input_budget():
    """-607: our own count of one call stays at or under 18,000, leaving room for a server that counts more."""
    from api.proposal_provider import INPUT_TOKENS, ProposalBudgetExceeded
    assert INPUT_TOKENS == 18_000
    calls = []
    with pytest.raises(ProposalBudgetExceeded):
        asyncio.run(provider(calls.append, counter=lambda model, messages: INPUT_TOKENS + 1).generate(request(), max_output_tokens=8000))
    assert not calls


@pytest.mark.parametrize('fault', ['length', 'refusal', 'tool_calls', 'empty', 'bad-json', 'duplicate',
    'extra', 'approved', 'wrong-kind', 'wrong-name', 'bad-regex', 'usage-over', 'usage-bool', 'usage-negative'])
def test_invalid_completion_never_becomes_a_candidate(fault):
    data = completion()
    choice, message = data['choices'][0], data['choices'][0]['message']
    reply = json.loads(message['content'])
    if fault == 'length': choice['finish_reason'] = 'length'
    elif fault == 'refusal': message['refusal'] = 'declined'
    elif fault == 'tool_calls': message['tool_calls'] = [{'name': 'unknown'}]
    elif fault == 'empty': message['content'] = None
    elif fault == 'bad-json': message['content'] = '```json\n{}\n```'
    elif fault == 'duplicate': message['content'] = '{"profile":{},"profile":{},"reasons":[]}'
    elif fault == 'usage-over': data['usage']['completion_tokens'] = 8001
    elif fault == 'usage-bool': data['usage']['prompt_tokens'] = True
    elif fault == 'usage-negative': data['usage']['prompt_tokens'] = -1
    else:
        if fault == 'extra': reply['code'] = 'exec(...)'
        if fault == 'approved': reply['profile']['status'] = 'approved'
        if fault == 'wrong-kind': reply['profile']['log_types'][0]['log_type'] = 'alarm'
        if fault == 'wrong-name': reply['profile']['name'] = 'other'
        if fault == 'bad-regex': reply['profile']['log_types'][0]['header']['regex'] = '('
        message['content'] = json.dumps(reply)
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(200, json=data)
    impl = provider(handler)
    with pytest.raises(InvalidProposalResponse) as raised:
        asyncio.run(impl.generate(request(), max_output_tokens=8000))
    assert len(calls) == (MAX_REPAIRS + 1 if fault in {'bad-json', 'duplicate', 'extra', 'approved', 'wrong-kind', 'wrong-name', 'bad-regex'} else 1)
    # -607: a broken reply names the part that broke
    part = {'tool_calls': 'tool_calls', 'empty': 'content_empty', 'usage-over': 'output_over',
            'usage-bool': 'usage_invalid', 'usage-negative': 'usage_invalid'}.get(fault)
    if part:
        assert (raised.value.reason, raised.value.detail) == ('response_envelope_invalid', part)


@pytest.mark.parametrize('change,part', [
    (lambda d: d.update(choices=[]), 'choices'),
    (lambda d: d['choices'][0].update(finish_reason='eos'), 'finish_reason:eos'),
    (lambda d: d['choices'][0].update(finish_reason=None), 'finish_reason:null'),
    (lambda d: d['choices'][0].update(finish_reason='stop; DROP'), 'finish_reason:other'),
    (lambda d: d['choices'][0]['message'].update(content='', reasoning_content='thinking...'), 'reasoning_only'),
])
def test_broken_reply_part_reaches_the_public_error(change, part):
    """-607: the part is a fixed code the error details accept (server text never passes through)."""
    from api.proposal_diagnostics import ENVELOPE
    data = completion()
    change(data)
    with pytest.raises(InvalidProposalResponse) as raised:
        asyncio.run(provider(lambda req: httpx.Response(200, json=data)).generate(request(), max_output_tokens=8000))
    assert (raised.value.reason, raised.value.detail) == ('response_envelope_invalid', part)
    assert ENVELOPE.fullmatch(part)
    with pytest.raises(InvalidProposalResponse) as html:
        provider(lambda req: None)._envelope(b'<html>busy</html>', 8000)
    assert html.value.detail == 'not_json'


def test_unreported_usage_stays_null():
    data = completion()
    data.pop('usage')
    impl = provider(lambda req: httpx.Response(200, json=data))
    assert asyncio.run(impl.generate(request(), max_output_tokens=8000)).usage is None


@pytest.mark.parametrize('status', [302, 401, 429, 500])
def test_http_failures_are_not_retried_and_do_not_echo_server_text(status):
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(status, text=KEY, headers={'Location': 'https://other/private'})
    with pytest.raises(ProposalProviderFailure) as raised:
        asyncio.run(provider(handler).generate(request(), max_output_tokens=8000))
    assert len(calls) == 1 and KEY not in str(raised.value)


def test_budget_failure_happens_before_network():
    impl = provider(lambda req: pytest.fail('No model call allowed'), lambda model, messages: 22001)
    with pytest.raises(ValueError, match='context budget'):
        asyncio.run(impl.generate(request(), max_output_tokens=8000))


def test_cancelling_generation_closes_async_transport():
    async def run():
        started = asyncio.Event()
        class WaitingTransport(httpx.AsyncBaseTransport):
            closed = False
            async def handle_async_request(self, req):
                started.set()
                await asyncio.Event().wait()
            async def aclose(self):
                self.closed = True
        transport = WaitingTransport()
        impl = ProfileProposalProvider(AiConnection('https://host/v1', 'gpt-4o', KEY),
                                       lambda model, messages: 100, transport=transport)
        task = asyncio.create_task(impl.generate(request(), max_output_tokens=8000))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert transport.closed
    asyncio.run(run())


def prepare(running, handler):
    client, runtime, _ = running
    settings, _ = runtime.settings.get()
    runtime.settings.replace(settings, runtime.settings.get()[1])
    runtime.proposals.provider = provider(handler)
    return client, runtime


def test_existing_api_samples_generates_validates_and_saves_unapproved_draft(running):
    calls = []
    def handler(req):
        payload = json.loads(req.content)
        sent = json.loads(payload['messages'][1]['content'])
        calls.append(sent)
        return httpx.Response(200, json=completion(sent['log_type'], sent['name']))
    client, runtime = prepare(running, handler)
    response = post(client)
    assert response.status_code == 201, response.text
    value = response.json()
    assert [call['log_type'] for call in calls] == ['sequence', 'submodule', 'alarm']
    assert all(call['context']['selected_pm']=='Module1' and call['context']['target_date']=='20261006' for call in calls)
    assert all(call['message_groups'][0]['lines'] for call in calls)
    assert value['profile']['status'] == 'draft' and value['profile']['source'] == 'llm'
    # -611: the proposal stores its full-period check; this day has no readable alarm and an unknown file, so a draft
    assert value['validation']['full_trial']['can_approve'] and count(runtime) == 1
    assert value['validation']['warnings'] == ['ALARM_UNAVAILABLE_NOT_ACCEPTED', 'UNKNOWN_FILES']
    assert client.get(response.headers['location']).json() == value
    assert all(v == PROMPT_VERSION for v in value['generation']['prompt_version'].values())
    assert all(v['validation']['passed'] == 1 for v in value['generation']['samples'].values())
    assert all(v['sample_rows'] == 1 for v in value['generation']['field_validation'].values())
    assert KEY not in response.text


@pytest.mark.parametrize('failure', ['invalid', 'timeout', 'connection'])
def test_real_adapter_failures_do_not_store_success(running, failure):
    def handler(req):
        if failure == 'timeout': raise httpx.ReadTimeout(KEY)
        if failure == 'connection': return httpx.Response(401, text=KEY)
        data = completion()
        data['choices'][0]['finish_reason'] = 'length'
        return httpx.Response(200, json=data)
    client, runtime = prepare(running, handler)
    status, code = {'invalid': (422, 'UNSUPPORTED_PROFILE'), 'timeout': (504, 'AI_TIMEOUT'),
                    'connection': (503, 'AI_UNAVAILABLE')}[failure]
    response = post(client)
    error(response, status, code)
    assert count(runtime) == 0 and KEY not in response.text
