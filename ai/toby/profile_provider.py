"""Cancellable OpenAI-compatible profile generator, separate from Toby search."""
import json
import logging
from pathlib import Path

import httpx
from pydantic import ValidationError

from api.catalog_runner import CatalogRunner
from api.proposal_provider import (CONTEXT_TOKENS, OUTPUT_TOKENS, MAX_REPAIRS, InvalidProposalResponse,
                                  ProposalBudgetExceeded, ProposalAttempt, ProposalOutput, ProviderUsage)
from api.proposal_provider import FieldValidation
from ai.toby.profile_prompt import DraftReply, PROMPT_VERSION, build_messages, build_repair_messages

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
logger = logging.getLogger('sherlog.profile_proposal')
_SCHEMA_FIELDS = frozenset('profile reasons name version status source description log_types log_type file_patterns '
    'process_file_patterns encodings header regex ts_format rules id template event_type level param_name '
    'level_group level_map level_default continuation process_type_map'.split())
CHECK_WORKER = Path(__file__).resolve().parents[2] / 'backend' / 'api' / 'proposal_check_worker.py'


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
    """Generate, execute DATA checks, and repair at most twice per log kind.

    Only schema/sample errors are repairable. HTTP, usage, refusal, truncation,
    timeout and cancellation never trigger an automatic model retry.
    """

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
        attempts, protected = [], {}
        runner = CatalogRunner(timeout=10, max_workers=1)
        try:
            for number in range(1, MAX_REPAIRS + 2):
                count = self._count(messages)
                if count + max_output_tokens > CONTEXT_TOKENS:
                    raise ProposalBudgetExceeded('Profile request exceeds context budget')
                raw = await self._call(messages, max_output_tokens)
                content, usage = self._envelope(raw, max_output_tokens)
                try:
                    output = self._output(content, usage, request)
                except InvalidProposalResponse as error:
                    feedback = getattr(error, 'feedback', None)
                    if feedback is None:
                        raise
                    attempt = ProposalAttempt(attempt=number, counted_input_tokens=count, usage=usage,
                                              outcome='schema_invalid')
                else:
                    checked = await runner.run({'sample': request.sample.model_dump(mode='json'),
                        'profile': json.loads(output.profile_json), 'protected': protected,
                        'context':dict(selected_pm=request.selected_pm, pm_aliases=request.pm_aliases,
                                       target_date=request.target_date)}, worker=CHECK_WORKER)
                    if 'error' in checked:
                        raise InvalidProposalResponse('Generated profile could not be validated')
                    attempt = ProposalAttempt(attempt=number, counted_input_tokens=count, usage=usage,
                        outcome='valid' if checked['complete'] else 'sample_invalid',
                        sample_total=checked['total'], sample_passed=checked['passed'])
                    protected.update(checked['protected'])
                    feedback = self._sample_feedback(checked)
                    logger.info('Profile sample check: kind=%s problems=%s', request.sample.log_type,
                                json.dumps(checked['problem_counts'], separators=(',', ':')))
                attempts.append(attempt)
                # Counts only. No raw text, rules, paths or generated reasons in logs.
                logger.info('Profile attempt: kind=%s metrics=%s', request.sample.log_type,
                            json.dumps(attempt.model_dump(mode='json'), separators=(',', ':')))
                if attempt.outcome == 'valid':
                    return output.model_copy(update={'attempts': attempts,
                        'field_validation':FieldValidation(sample_rows=checked['total'],
                            identifier_probes=checked['probe_total'],passed_identifier_probes=checked['probe_passed'],
                            review_required=checked['review_required'])})
                if number > MAX_REPAIRS:
                    raise InvalidProposalResponse('Profile validation failed after bounded repairs')
                messages = build_repair_messages(request, content, feedback)
        finally:
            await runner.close()

    @staticmethod
    def _sample_feedback(checked):
        # One example per error signature/rule/file; frequent failures must not
        # consume every example slot. All original samples stay in the prompt.
        selected, seen = [], set()
        for issue in checked['issues']:
            signature = (tuple(issue['problems']), issue['rule_id'], issue['source_file'])
            if signature not in seen:
                selected.append(issue)
                seen.add(signature)
            if len(selected) == 24:
                break
        return dict(stage='sample_validation', total=checked['total'], passed=checked['passed'],
                    problem_counts=checked['problem_counts'], failures=selected,
                    probe_total=checked['probe_total'], probe_passed=checked['probe_passed'],
                    review_required=checked['review_required'],
                    omitted_failure_examples=len(checked['issues'])-len(selected),
                    validated_examples=checked['examples'][:12], limitation=checked['limitation'])

    async def _call(self, messages, max_output_tokens):
        payload = dict(model=self.connection.model, messages=messages, temperature=0,
                       max_tokens=max_output_tokens, stream=False)
        headers = {'Authorization': 'Bearer ' + (self.connection.api_key or 'EMPTY')}
        # The BE deadline covers generation, all repairs, and DATA validation.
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
        return data

    def _envelope(self, raw, max_output_tokens):
        """Validate finish/usage before any repair; malformed usage is never hidden."""
        try:
            data = _json(raw)
            choices = data['choices']
            if not isinstance(choices, list) or len(choices) != 1:
                raise ValueError()
            choice, message = choices[0], choices[0]['message']
            content = message['content']
            if (choice.get('finish_reason') != 'stop' or message.get('refusal') or message.get('tool_calls')
                    or not isinstance(content, str) or not content.strip()):
                raise ValueError()
            usage_data, usage = data.get('usage'), None
            if usage_data is not None:
                usage = ProviderUsage(input_tokens=usage_data.get('prompt_tokens'),
                                      output_tokens=usage_data.get('completion_tokens'))
                if ((usage.input_tokens or 0) > CONTEXT_TOKENS-max_output_tokens
                        or (usage.output_tokens or 0) > max_output_tokens):
                    raise ValueError()
            return content, usage
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
            raise InvalidProposalResponse('Profile model returned an invalid candidate') from None

    def _output(self, content, usage, request):
        stage = 'content_json'
        try:
            # Reject duplicate keys/NaN and then use DATA's actual strict schema/validators.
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
            invalid = InvalidProposalResponse('Profile model returned an invalid candidate')
            if stage in ('content_json', 'profile_schema', 'profile_identity'):
                details = ([{'field': '.'.join(map(str, item['loc'])), 'type': item['type'], 'message': item['msg'][:500]}
                            for item in error.errors(include_input=False, include_context=False)[:20]]
                           if isinstance(error, ValidationError) else [])
                invalid.feedback = dict(stage=stage, errors=details,
                    required_identity=dict(name=request.name, version=request.version, status='draft',
                                           source='llm', log_type=request.sample.log_type))
            raise invalid from None
