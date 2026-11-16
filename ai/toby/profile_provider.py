"""Cancellable OpenAI-compatible profile generator, separate from Toby search."""
import json
import logging
from pathlib import Path

from pydantic import ValidationError

import api
from api.catalog_runner import CatalogRunner
from api.proposal_provider import (INPUT_TOKENS, OUTPUT_TOKENS, MAX_REPAIRS, InvalidProposalResponse,
                                  ProposalBudgetExceeded, ProposalAttempt, ProposalOutput, ProviderUsage)
from api.proposal_provider import FieldValidation, ProposalProviderFailure
from ai.toby.profile_prompt import DraftReply, PROMPT_VERSION, build_messages, build_repair_messages, build_patch_messages
from ai.toby.profile_patch import ProfilePatch, apply_scoped_patch, patch_scope
from parsing.profile import ParsingProfile

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
logger = logging.getLogger('sherlog.profile_proposal')
_SCHEMA_FIELDS = frozenset('profile reasons name version status source description log_types log_type file_patterns '
    'process_file_patterns encodings header regex ts_format rules id template event_type level param_name '
    'level_group level_map level_default continuation process_type_map'.split())
# -554: beside the api package, which is backend/api in the repo but app/api in the Windows bundle
CHECK_WORKER = Path(api.__file__).resolve().with_name('proposal_check_worker.py')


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
    """Generate, execute DATA checks, and repair at most MAX_REPAIRS times per log kind.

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
        from ai.toby.failures import tokenizer_failure
        try:
            count = self.count_tokens(self.connection.model, messages)
        except Exception as error:
            failure = tokenizer_failure(error)
            raise ProposalProviderFailure(failure.code, http_status=failure.http_status) from None
        if type(count) is not int or count < 0:
            raise ProposalProviderFailure('AI_TOKENIZER_FAILED')
        return count

    async def generate(self, request, *, max_output_tokens):
        messages = build_messages(request)
        if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= OUTPUT_TOKENS:
            raise ValueError('Invalid output token budget')
        attempts, protected = [], {}
        candidate, scope, output, sample_feedback = None, None, None, None
        runner = CatalogRunner(timeout=10, max_workers=1)
        try:
            for number in range(1, MAX_REPAIRS + 2):
                count = self._count(messages)
                if count > INPUT_TOKENS:
                    raise ProposalBudgetExceeded('Profile request exceeds context budget')
                raw = await self._call(messages, max_output_tokens)
                content, usage = self._envelope(raw, max_output_tokens)
                try:
                    if candidate is None:
                        output = self._output(content, usage, request)
                        candidate = ParsingProfile.model_validate_json(output.profile_json, strict=True)
                    else:
                        try:
                            patch = ProfilePatch.model_validate_json(json.dumps(_json(content)), strict=True)
                            updated = apply_scoped_patch(candidate, patch, scope)
                        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                            invalid = InvalidProposalResponse('Profile patch is outside the allowed schema or scope')
                            invalid.feedback = dict(stage='patch_validation',
                                instruction='Return only the allowed rule replacements, unmatched-group additions and settings keys.')
                            raise invalid from None
                        candidate = updated
                        output = output.model_copy(update={'reasons':patch.reasons,'usage':usage})
                except InvalidProposalResponse as error:
                    feedback = getattr(error, 'feedback', None)
                    if feedback is None:
                        raise
                    if sample_feedback is not None:
                        feedback = {**sample_feedback, 'patch_error':feedback}
                    attempt = ProposalAttempt(attempt=number, counted_input_tokens=count, usage=usage,
                                              outcome='schema_invalid')
                else:
                    checked = await runner.run({'sample': request.sample.model_dump(mode='json'),
                        'profile': candidate.model_dump(mode='json'), 'protected': protected,
                        'context':dict(selected_pm=request.selected_pm, pm_aliases=request.pm_aliases,
                                       target_date=request.target_date)}, worker=CHECK_WORKER)
                    if 'error' in checked:
                        raise InvalidProposalResponse('Generated profile could not be validated')
                    candidate = ParsingProfile.model_validate_json(json.dumps(checked['compiled_profile']), strict=True)
                    output = output.model_copy(update={'profile_json':candidate.model_dump_json()})
                    attempt = ProposalAttempt(attempt=number, counted_input_tokens=count, usage=usage,
                        outcome='valid' if checked['complete'] else 'sample_invalid',
                        sample_total=checked['total'], sample_passed=checked['passed'])
                    protected.update(checked['protected'])
                    feedback = self._sample_feedback(checked)
                    sample_feedback = feedback
                    scope = patch_scope(request.sample, checked)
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
                messages = (build_repair_messages(request, content, feedback) if candidate is None else
                            build_patch_messages(request, candidate, scope, feedback))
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

    def _request(self, messages, max_output_tokens):
        """Body and headers of one call."""
        payload = dict(model=self.connection.model, messages=messages, temperature=0,
                       max_tokens=max_output_tokens, stream=False,
                       response_format={'type':'json_object'})
        return payload, {'Authorization': 'Bearer ' + (self.connection.api_key or 'EMPTY')}

    async def _call(self, messages, max_output_tokens):
        from ai.toby.failures import http_failure_code
        from ai.toby import http_trace
        payload, headers = self._request(messages, max_output_tokens)
        wire = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
        headers = {**headers, 'Content-Type': 'application/json', 'Accept-Encoding': 'identity'}
        trace = http_trace.start(self.connection.base_url, headers, wire)
        # The BE deadline covers generation, all repairs, and DATA validation.
        # Per-call clients are closed on success, exceptions and cancellation alike.
        import httpx  # imported per call, as since -551
        try:
            async with httpx.AsyncClient(timeout=120, trust_env=False, follow_redirects=False,
                                         transport=self.transport) as client:
                async with client.stream('POST', self.connection.base_url,
                                         content=wire, headers=headers) as response:
                    if response.status_code != 200:
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            data.extend(chunk)
                            if len(data) > MAX_RESPONSE_BYTES:
                                http_trace.failed(trace, 'response_truncated')
                                break
                        http_trace.finish(trace, response.status_code, response.headers, bytes(data))
                        raise ProposalProviderFailure(http_failure_code(response.status_code), http_status=response.status_code)
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE_BYTES:
                            http_trace.finish(trace, response.status_code, response.headers, bytes(data))
                            http_trace.failed(trace, 'response_truncated')
                            raise InvalidProposalResponse('Profile model response is too large', reason='response_too_large')
                    http_trace.finish(trace, response.status_code, response.headers, bytes(data))
        except httpx.TimeoutException:
            http_trace.failed(trace, TimeoutError())
            raise TimeoutError('Profile model timed out') from None
        except httpx.HTTPError:
            http_trace.failed(trace, ConnectionError())
            raise ProposalProviderFailure('AI_CONNECTION_FAILED') from None
        return data

    def _envelope(self, raw, max_output_tokens):
        """Validate finish/usage before any repair; malformed usage is never hidden.

        -607: `part` names the check that broke (a fixed code, never server text), so the screen states that
        cause instead of listing every possible one."""
        part = 'not_json'
        try:
            data = _json(raw)
            part = 'choices'
            choices = data['choices']
            if not isinstance(choices, list) or len(choices) != 1:
                raise ValueError()
            choice, message = choices[0], choices[0]['message']
            if not isinstance(choice, dict) or not isinstance(message, dict):
                raise ValueError()
            content = message.get('content')
            if choice.get('finish_reason') == 'length':
                raise InvalidProposalResponse('Profile model output truncated', reason='response_truncated')
            if message.get('refusal') or choice.get('finish_reason') == 'content_filter':
                raise InvalidProposalResponse('Profile model refused', reason='response_refused')
            part = 'tool_calls'
            if message.get('tool_calls'):
                raise ValueError()
            reasoning = message.get('reasoning_content') or message.get('reasoning')
            part = 'reasoning_only' if isinstance(reasoning, str) and reasoning.strip() else 'content_empty'
            if not isinstance(content, str) or not content.strip():
                raise ValueError()
            finish = choice.get('finish_reason')
            part = 'finish_reason:' + ('null' if finish is None else finish
                                       if isinstance(finish, str) and finish.isascii() and finish.replace('_', '').isalpha()
                                       and len(finish) <= 32 else 'other')
            if finish != 'stop':
                raise ValueError()
            part = 'usage_invalid'
            usage_data, usage = data.get('usage'), None
            if usage_data is not None:
                usage = ProviderUsage(input_tokens=usage_data.get('prompt_tokens'),
                                      output_tokens=usage_data.get('completion_tokens'))
                # -607: the server's input count uses its own tokenizer and it accepted the request; only an
                # output over what we asked for is a broken reply.
                part = 'output_over'
                if (usage.output_tokens or 0) > max_output_tokens:
                    raise ValueError()
            return content, usage
        except InvalidProposalResponse:
            raise
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
            raise InvalidProposalResponse('Profile model returned an invalid candidate', reason='response_envelope_invalid',
                                          detail=part) from None

    def _output(self, content, usage, request):
        stage = 'content_json'
        try:
            # Reject duplicate keys/NaN and then use DATA's actual strict schema/validators.
            parsed = _json(content)
            stage = 'profile_schema'
            # Templates are owned by the server; absence is permitted in generation.
            if isinstance(parsed, dict) and isinstance(parsed.get('profile'), dict):
                for kind in parsed['profile'].get('log_types', []):
                    if isinstance(kind, dict):
                        for rule in kind.get('rules', []):
                            if isinstance(rule, dict):
                                rule.setdefault('template', '')
            reply = DraftReply.model_validate_json(json.dumps(parsed), strict=True)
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
