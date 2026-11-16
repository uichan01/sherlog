import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from ai.toby import http_trace
from ai.toby.profile_provider import ProfileProposalProvider
from ai.toby.incident_analyzer import _json_response, request_audit
from ai.toby.tests.test_request_audit import _Response


class HttpTraceTest(unittest.TestCase):
    def test_exact_bodies_and_redacted_credentials(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'SHERLOG_DEBUG_LOG_DIR': directory}):
            body = '{"messages":[{"content":"실제 로그"}]}'.encode('utf-8')
            response = b'{"choices":[{"message":{"content":"ok"}}]}'
            name = http_trace.start('https://example.test/v1/chat/completions',
                                    {'Authorization': 'Bearer PRIVATE_KEY', 'Content-Type': 'application/json'}, body)
            http_trace.finish(name, 200, {'Content-Type': 'application/json', 'Set-Cookie': 'secret=1'}, response)
            request_file = (Path(directory) / 'ai-http' / (name + '.request.http')).read_bytes()
            response_file = (Path(directory) / 'ai-http' / (name + '.response.http')).read_bytes()
            self.assertEqual(request_file.split(b'\r\n\r\n', 1)[1], body)
            self.assertEqual(response_file.split(b'\r\n\r\n', 1)[1], response)
            self.assertNotIn(b'PRIVATE_KEY', request_file)
            self.assertNotIn(b'secret=1', response_file)
            self.assertIn(b'Authorization: [REDACTED]', request_file)

    def test_profile_provider_records_actual_http_exchange(self):
        seen = []
        def handler(request):
            seen.append(request.content)
            return httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
                'message': {'content': '{"ok":true}'}}]})
        class Connection:
            base_url = 'https://example.test/v1/chat/completions'
            model = 'private-model'
            api_key = 'PRIVATE_KEY'
        provider = ProfileProposalProvider(Connection(), lambda *_: 1,
                                           transport=httpx.MockTransport(handler))
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'SHERLOG_DEBUG_LOG_DIR': directory}):
            result = asyncio.run(provider._call([{'role': 'user', 'content': '표본'}], 20))
            folder = Path(directory) / 'ai-http'
            request = next(folder.glob('*.request.http')).read_bytes()
            response = next(folder.glob('*.response.http')).read_bytes()
            self.assertEqual(request.split(b'\r\n\r\n', 1)[1], seen[0])
            self.assertEqual(response.split(b'\r\n\r\n', 1)[1], result)
            self.assertNotIn(b'PRIVATE_KEY', request)
            self.assertEqual(json.loads(seen[0])['messages'][0]['content'], '표본')

    def test_profile_provider_records_rejected_http_body(self):
        class Connection:
            base_url = 'https://example.test/v1/chat/completions'
            model = 'private-model'
            api_key = 'PRIVATE_KEY'
        body = b'{"error":{"message":"unsupported response_format"}}'
        provider = ProfileProposalProvider(Connection(), lambda *_: 1,
                                           transport=httpx.MockTransport(lambda _: httpx.Response(400, content=body)))
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'SHERLOG_DEBUG_LOG_DIR': directory}):
            with self.assertRaises(Exception):
                asyncio.run(provider._call([{'role': 'user', 'content': 'sample'}], 20))
            response = next((Path(directory) / 'ai-http').glob('*.response.http')).read_bytes()
            self.assertEqual(response.split(b'\r\n\r\n', 1)[1], body)
            self.assertTrue(response.startswith(b'HTTP/1.1 400\r\n'))

    def test_incident_provider_records_actual_http_exchange(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {'SHERLOG_DEBUG_LOG_DIR': directory}), \
                patch('ai.toby.incident_analyzer._api_key', return_value='PRIVATE_KEY'), \
                patch('ai.toby.incident_analyzer.urllib.request.urlopen', return_value=_Response()) as network:
            with request_audit([], count_tokens=lambda *_: 10):
                _json_response('https://example.test/v1/chat/completions', 'test-model', 'system', 'user', 20)
            folder = Path(directory) / 'ai-http'
            request = next(folder.glob('*.request.http')).read_bytes()
            response = next(folder.glob('*.response.http')).read_bytes()
            self.assertEqual(request.split(b'\r\n\r\n', 1)[1], network.call_args.args[0].data)
            self.assertEqual(json.loads(response.split(b'\r\n\r\n', 1)[1])['choices'][0]['finish_reason'], 'stop')
            self.assertNotIn(b'PRIVATE_KEY', request)


if __name__ == '__main__':
    unittest.main()
