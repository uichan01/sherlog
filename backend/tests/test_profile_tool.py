"""-551 Windows 7 profile tool: the app's AI candidate without the app, imported through 도구 결과 가져오기 (-555)
(pasting log_types.json into 수동 등록 stays the fallback)."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

import profile_tool
import test_profile_proposals as app_proposals
from test_profiles_api import running  # noqa: F401 — fixture


def test_tool_makes_the_app_candidate_and_it_pastes_into_manual_registration(running):
    client, runtime, day = running
    settings, tag = runtime.settings.get()
    runtime.settings.replace(settings, tag)
    runtime.proposals.provider = app_proposals.StubProvider()
    made = app_proposals.post(client)
    assert made.status_code == 201, made.text

    tool = profile_tool.Tool(template=str(day.parent / '{날짜}'), date='20261006', pm='Module1', name='candidate')
    tool.aliases = {'PM6': 'Module1'}  # the fixture module's alias, as the app passes it
    selected = tool.selection()
    assert sorted((file.source_file, kind) for file, kind in selected) == sorted(
        (f'20261006/{kind}.log', kind) for kind in profile_tool.KINDS)  # notes.txt is not guessed
    provider = app_proposals.StubProvider()
    profile, summary = asyncio.run(tool.propose(provider, selected))

    assert profile.model_dump(mode='json') == made.json()['profile']
    assert len(provider.requests) == 3 and {request.pm_aliases['PM6'] for request in provider.requests} == {'Module1'}
    assert summary['selection']['reason'] == 'complete' and summary['full_trial']['unparsed_lines'] == 0
    pasted = client.post('/api/profiles', json={'profile': {'name': 'pasted', 'version': 1, 'status': 'draft', 'source': 'manual',
                                                            'log_types': [kind.model_dump(mode='json') for kind in profile.log_types]}})
    assert pasted.status_code == 201, pasted.text


def test_tool_refuses_a_candidate_whose_file_patterns_drop_a_chosen_sample(running):
    """The app's file_pattern_mismatch: a sample the candidate cannot route must fail, not vanish from the trial."""
    _, _, day = running
    (day / 'seq_02.txt').write_bytes((day / 'sequence.log').read_bytes())  # picked as sequence by its name only
    tool = profile_tool.Tool(template=str(day.parent / '{날짜}'), date='20261006', pm='Module1', name='candidate',
                             aliases={'PM6': 'Module1'})
    selected = tool.selection()
    assert ('20261006/seq_02.txt', 'sequence') in {(file.source_file, kind) for file, kind in selected}
    with pytest.raises(profile_tool.Failure) as caught:
        asyncio.run(tool.propose(app_proposals.StubProvider(), selected))
    assert caught.value.code == 'UNSUPPORTED_PROFILE' and '파일 이름 규칙' in str(caught.value)


def test_alias_and_timeout_arguments_are_checked():
    base = ['--template', r'D:\EQ\{날짜}\PM1', '--date', '20261106', '--pm', 'Module1', '--url', 'http://127.0.0.1:1/v1', '--model', 'm']
    assert profile_tool.arguments(base + ['--alias', 'PM6=Module1', '--alias', 'PM7=Module2']).aliases == {
        'PM6': 'Module1', 'PM7': 'Module2'}
    for bad in (['--alias', 'Module1=Module1'], ['--alias', 'PM6'], ['--timeout', '0'], ['--alarm-template', r'D:\Alarm']):
        with pytest.raises(SystemExit):
            profile_tool.arguments(base + bad)


def test_tool_refuses_a_missing_kind_instead_of_asking_the_model(running):
    _, _, day = running
    (day / 'alarm.log').unlink()
    tool = profile_tool.Tool(template=str(day.parent / '{날짜}'), date='20261006', pm='Module1')
    with pytest.raises(profile_tool.Failure) as caught:
        tool.selection()
    assert caught.value.code == 'SAMPLE_KIND_MISSING'


@pytest.mark.parametrize('status,expected', [(302, 'HTTP status 302'), (500, 'HTTP status 500')])
def test_model_call_never_follows_redirects_or_hides_http_errors(status, expected):
    """A redirect could carry the request (and key) to another host; httpx in the app does not follow it either."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))  # an unread body can reset the connection first
            self.send_response(status)
            self.send_header('Location', 'http://127.0.0.1:9/elsewhere')
            self.send_header('Content-Length', '0')
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(RuntimeError, match=expected):
            profile_tool.post(f'http://127.0.0.1:{server.server_port}/v1/chat/completions', {'model': 'm'}, {})
    finally:
        server.shutdown()
