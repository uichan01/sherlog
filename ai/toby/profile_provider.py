"""Cancellable OpenAI-compatible profile generator, separate from Toby search."""
import json
import logging

import httpx
from pydantic import ValidationError

from api.proposal_provider import CONTEXT_TOKENS, OUTPUT_TOKENS, InvalidProposalResponse, ProposalOutput, ProviderUsage
from ai.toby.profile_prompt import DraftReply, PROMPT_VERSION, build_messages

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
logger = logging.getLogger('sherlog.profile_proposal')
_SCHEMA_FIELDS = frozenset('profile reasons name version status source description log_types log_type file_patterns '
    'process_file_patterns encodings header regex ts_format rules id template event_type level param_name '
    'level_group level_map level_default continuation process_type_map'.split())


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _json(value):
    return json.loads(value, object_pairs_hook=_unique_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON value')))


class ProfileProposalProvider:
    """One request per log kind. No generated code, automatic repair, or fallback profile."""

    def __init__(self, connection, count_tokens, *, transport=None):
        self.connection = connection
        self.count_tokens = count_tokens
        self.transport = transport  # Explicit test-only HTTP transport; absent in the real factory.

    async def count_input_tokens(self, request):
        return self._count(build_messages(request))

    def _count(self, messages):
        count = self.count_tokens(self.connection.model, messages)
        if type(count) is not int or count < 0:
            raise ValueError('Invalid model token count')
        return count

    async def generate(self, request, *, max_output_tokens):
        messages = build_messages(request)
        if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= OUTPUT_TOKENS:
            raise ValueError('Invalid output token budget')
        if self._count(messages) + max_output_tokens > CONTEXT_TOKENS:
            raise ValueError('Profile request exceeds context budget')
        payload = dict(model=self.connection.model, messages=messages, temperature=0,
                       max_tokens=max_output_tokens, stream=False)
        headers = {'Authorization': 'Bearer ' + (self.connection.api_key or 'EMPTY')}
        # The BE deadline covers all three calls and cancels this async I/O operation.
        # Per-call clients are closed on success, exceptions and cancellation alike.
        try:
            async with httpx.AsyncClient(timeout=120, trust_env=False, follow_redirects=False,
                                         transport=self.transport) as client:
                async with client.stream('POST', self.connection.base_url.rstrip('/') + '/chat/completions',
                                         json=payload, headers=headers) as response:
                    if response.status_code != 200:
                        raise RuntimeError(f'Profile model HTTP status {response.status_code}')
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE_BYTES:
                            raise InvalidProposalResponse('Profile model response is too large')
        except httpx.TimeoutException:
            raise TimeoutError('Profile model timed out') from None
        except httpx.HTTPError:
            raise RuntimeError('Profile model connection failed') from None
        return self._output(data, request, max_output_tokens)

    def _output(self, raw, request, max_output_tokens):
        stage = 'response_envelope'
        try:
            data = _json(raw)
            choices = data['choices']
            if not isinstance(choices, list) or len(choices) != 1:
                raise ValueError('Expected one completion')
            choice = choices[0]
            message = choice['message']
            if choice.get('finish_reason') != 'stop' or message.get('refusal') or message.get('tool_calls'):
                raise ValueError('Completion did not finish normally')
            content = message['content']
            if not isinstance(content, str) or not content.strip():
                raise ValueError('Empty completion')
            # Reject duplicate keys/NaN and then use DATA's actual strict schema/validators.
            stage = 'content_json'
            _json(content)
            stage = 'profile_schema'
            reply = DraftReply.model_validate_json(content, strict=True)
            stage = 'profile_identity'
            profile = reply.profile
            if (profile.name, profile.version, profile.status, profile.source) != (
                    request.name, request.version, 'draft', 'llm'):
                raise ValueError('Profile identity/state mismatch')
            if [kind.log_type for kind in profile.log_types] != [request.sample.log_type]:
                raise ValueError('Profile log kind mismatch')
            usage_data = data.get('usage')
            stage = 'usage'
            usage = None
            if usage_data is not None:
                usage = ProviderUsage(input_tokens=usage_data.get('prompt_tokens'),
                                      output_tokens=usage_data.get('completion_tokens'))
                if ((usage.input_tokens or 0) > CONTEXT_TOKENS - max_output_tokens
                        or (usage.output_tokens or 0) > max_output_tokens):
                    raise ValueError('Reported usage exceeds budget')
            return ProposalOutput(profile_json=profile.model_dump_json(), model=self.connection.model,
                                  prompt_version=PROMPT_VERSION, reasons=reply.reasons, usage=usage)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError) as error:
            # Diagnostics must contain only known field names/indexes; validation messages
            # and arbitrary extra keys can contain sample content or credentials.
            locations = []
            if isinstance(error, ValidationError):
                locations = ['.'.join(str(part) if type(part) is int or part in _SCHEMA_FIELDS else '*'
                                      for part in item['loc'])
                             for item in error.errors(include_input=False, include_context=False)[:10]]
            logger.info('Profile candidate rejected: stage=%s fields=%s', stage, locations)
            # Do not expose completion text, samples, endpoint credentials or validation inputs.
            raise InvalidProposalResponse('Profile model returned an invalid candidate') from None
