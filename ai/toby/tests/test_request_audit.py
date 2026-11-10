"""The private Toby audit records actual model requests without credentials."""
import io
import json
import time
import unittest
from unittest.mock import patch

from ai.toby.incident_analyzer import _json_response, request_audit


class _Response:
    def __enter__(self):
        self.body = io.BytesIO(json.dumps({
            "model": "local-test", "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            "choices": [{"finish_reason": "stop", "message": {"content": '{"phase":"finish"}'}}],
        }).encode("utf-8"))
        return self

    def __exit__(self, *_):
        self.body.close()

    def read(self, size=-1):
        return self.body.read(size)


class RequestAuditTest(unittest.TestCase):
    def test_configured_endpoint_is_sent_unchanged(self):
        for endpoint in (
            'https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions',
            'http://localhost:8000/custom/completion/',
            'http://localhost:8000/v1',
        ):
            with self.subTest(endpoint=endpoint), \
                    patch('ai.toby.incident_analyzer._api_key', return_value='synthetic'), \
                    patch('ai.toby.incident_analyzer.urllib.request.urlopen', return_value=_Response()) as network:
                with request_audit([], count_tokens=lambda *args: 12):
                    _json_response(endpoint, 'local-test', 'system', 'user', 50)
                self.assertEqual(network.call_args.args[0].full_url, endpoint)

    def test_exact_prompt_and_usage_are_recorded_without_key(self):
        records = []
        with patch("ai.toby.incident_analyzer.urllib.request.urlopen", return_value=_Response()):
            with request_audit(records, count_tokens=lambda model, messages: 12):
                answer = _json_response("http://localhost:8000/v1", "local-test", "system", "user", 50)
        self.assertEqual(answer, {"phase": "finish"})
        self.assertEqual(records[0]["system"], "system")
        self.assertEqual(records[0]["user"], "user")
        self.assertEqual(records[0]["usage"]["prompt_tokens"], 12)
        self.assertEqual(records[0]["input_tokens_preflight"], 12)
        self.assertNotIn("authorization", json.dumps(records).lower())
        self.assertNotIn("EMPTY", json.dumps(records))

    def test_exact_token_budget_rejects_before_network(self):
        with patch("ai.toby.incident_analyzer.urllib.request.urlopen") as network:
            with request_audit([], count_tokens=lambda model, messages: 29_990):
                with self.assertRaisesRegex(ValueError, "TOKEN_BUDGET_EXCEEDED"):
                    _json_response("http://localhost:8000/v1", "local-test", "system", "user", 50)
        network.assert_not_called()

    def test_expired_deadline_fails_before_network(self):
        with patch('ai.toby.incident_analyzer.urllib.request.urlopen') as network:
            with request_audit([], count_tokens=lambda *args: 20, deadline=time.monotonic()-1):
                with self.assertRaisesRegex(ValueError, 'AI_TIMEOUT'):
                    _json_response('http://localhost/v1', 'test', 's', 'u', 50)
        network.assert_not_called()

    def test_cli_without_counter_still_rejects_token_overflow(self):
        with patch('ai.toby.incident_analyzer.estimate_tokens', return_value=30000), \
                patch('ai.toby.incident_analyzer.urllib.request.urlopen') as network:
            with self.assertRaisesRegex(ValueError, 'TOKEN_BUDGET_EXCEEDED'):
                _json_response('http://localhost/v1', 'test', 's', 'u', 50)
        network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
