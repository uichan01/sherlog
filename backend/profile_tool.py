"""SHERLOG AI profile candidate tool for Windows 7 (-551).

The desktop app (Electron 23+, Python 3.14) does not start on Windows 7, but the in-house LLM is reachable
only from there. This command runs on Python 3.8 and makes the same AI profile candidate as the app's
'AI 생성' (ProposalService.propose): DATA samples → staged AI generation → 200-line check → full-period
trial with up to five scoped repairs. The app on another PC imports profile.json/report.json through
'도구 결과 가져오기' (-555) as an AI draft; pasting log_types.json into 수동 등록 is the fallback.
Usage: docs/WIN7_PROFILE_TOOL.md.

shortcut: no source-change (SOURCE_CHANGED) re-checks between steps like the app's service; run it on a day
the equipment no longer writes.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
from collections import Counter
from datetime import datetime
import functools
import getpass
import hashlib
import json
import logging
import multiprocessing
import os
import pathlib
import platform
import re
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request


def _python38_backports():
    """Python 3.8 is the last CPython for Windows 7. No-op on 3.11+."""
    if not hasattr(pathlib.PurePath, 'is_relative_to'):
        def is_relative_to(self, *other):
            try:
                self.relative_to(*other)
                return True
            except ValueError:
                return False
        pathlib.PurePath.is_relative_to = is_relative_to
    # 3.11 made asyncio.wait_for raise the builtin TimeoutError; the shared code catches that one.
    asyncio.exceptions.TimeoutError = asyncio.TimeoutError = TimeoutError


_python38_backports()

from api.ai_providers import BUNDLED_TOKENIZERS  # noqa: E402
from api.catalog_worker import dispatch as catalog_dispatch  # noqa: E402
from api.config import AiConnection  # noqa: E402
from api.errors import ApiError  # noqa: E402
from api.profile_probe_worker import probe  # noqa: E402
from api.proposal_limits import FILE_BYTES, TOTAL_BYTES  # noqa: E402
from api.proposal_provider import (CONTEXT_TOKENS, OUTPUT_TOKENS, InvalidProposalResponse,  # noqa: E402
                                   ProposalBudgetExceeded, ProposalInput)
from api.proposal_rounds import (KINDS, affected_trial_kinds, checked_candidate, checked_repair,  # noqa: E402
                                 generation_usage, repair_trial_samples, trial_diagnostic, trial_feedback)
from api.proposal_sample_worker import BudgetExceeded, SourceChanged, sample as read_samples  # noqa: E402
from ai.toby.profile_provider import MAX_RESPONSE_BYTES  # noqa: E402
from ai.toby.profile_staged import StagedProfileProposalProvider  # noqa: E402
from ai.toby.token_budget import estimate_tokens  # noqa: E402
from parsing import debug_log  # noqa: E402
from parsing.catalog import root_dir  # noqa: E402
from parsing.full_trial import trial_parse  # noqa: E402
from parsing.models import LogFile  # noqa: E402
from parsing.profile_quality import CoverageChoice, MIN_PARSE_PERCENT, report_acceptable  # noqa: E402
from parsing.proposal_filename_generalization import source_file_context  # noqa: E402
from parsing.runner import FileJob  # noqa: E402
from parsing.sampling import LogSample  # noqa: E402
from parsing.validator import check_profile  # noqa: E402

FULL_TRIAL_REPAIRS = 5  # ProposalService
MAX_FILES = 500  # the app's MAX_PROPOSAL_FILES
O200K_URL = 'https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken'
O200K_SHA256 = '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d'
# tiktoken 0.7+ o200k_base split pattern (tiktoken_ext/openai_public.py), verbatim
O200K_PATTERN = '|'.join([
    r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
    r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
    r"""\p{N}{1,3}""",
    r""" ?[^\s\p{L}\p{N}]+[\r\n/]*""",
    r"""\s*[\r\n]+""",
    r"""\s+(?!\S)""",
    r"""\s+""",
])


class Failure(Exception):
    """A reviewed Korean message; never raw log text or the key."""
    def __init__(self, message, code='FAILED'):
        super().__init__(message)
        self.code = code


def _gpt4o_tokenizer():
    """tiktoken 0.6 (the last Windows 7 build) predates gpt-4o: register o200k_base as 0.7+ defines it."""
    # Only the bundled file: a missing or damaged cache would make tiktoken download it without a timeout.
    os.environ['TIKTOKEN_CACHE_DIR'] = str(BUNDLED_TOKENIZERS)
    cached = BUNDLED_TOKENIZERS / hashlib.sha1(O200K_URL.encode()).hexdigest()
    try:
        intact = hashlib.sha256(cached.read_bytes()).hexdigest() == O200K_SHA256
    except OSError:
        intact = False
    if not intact:
        raise Failure('토크나이저 파일이 없거나 손상되었습니다(tiktoken_cache 확인). 묶음을 다시 푸세요.', 'AI_UNAVAILABLE')
    import tiktoken
    import tiktoken.model
    import tiktoken.registry
    try:
        tiktoken.encoding_name_for_model('gpt-4o')
        return
    except KeyError:
        pass
    from tiktoken.load import load_tiktoken_bpe
    tiktoken.registry.ENCODINGS['o200k_base'] = tiktoken.Encoding(
        name='o200k_base', pat_str=O200K_PATTERN, mergeable_ranks=load_tiktoken_bpe(O200K_URL, expected_hash=O200K_SHA256),
        special_tokens={'<|endoftext|>': 199999, '<|endofprompt|>': 200018})
    tiktoken.model.MODEL_TO_ENCODING['gpt-4o'] = 'o200k_base'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, payload, headers, timeout=120):
    """The app's httpx call over urllib: no proxy, no redirect, bounded response."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    request = urllib.request.Request(url, data=body, method='POST',
                                     headers={**headers, 'Content-Type': 'application/json'})
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200:  # the app (httpx) accepts exactly 200
                raise RuntimeError(f'Profile model HTTP status {response.status}')
            data = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'Profile model HTTP status {error.code}') from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, socket.timeout):
            raise TimeoutError('Profile model timed out') from None
        raise RuntimeError('Profile model connection failed') from None
    except socket.timeout:
        raise TimeoutError('Profile model timed out') from None
    except OSError:
        raise RuntimeError('Profile model connection failed') from None
    if len(data) > MAX_RESPONSE_BYTES:
        raise InvalidProposalResponse('Profile model response is too large')
    return bytearray(data)


class UrllibProvider(StagedProfileProposalProvider):
    """The app's staged provider; only the HTTP client differs (httpx needs Python 3.9+)."""
    async def _call(self, messages, max_output_tokens):
        payload, headers = self._request(messages, max_output_tokens)
        return await asyncio.get_running_loop().run_in_executor(None, post, self.connection.base_url, payload, headers)


def make_provider(connection):
    try:
        _gpt4o_tokenizer()
    except Failure:
        raise
    except Exception as error:
        debug_log.exception('tokenizer')
        raise Failure(f'토크나이저를 불러올 수 없습니다({type(error).__name__}, tiktoken_cache 확인).', 'AI_UNAVAILABLE') from None

    def count(model, messages):
        if model != connection.model:
            raise ValueError('Tokenizer model mismatch')
        return estimate_tokens(model, messages)  # the app's GPT-4o estimate (ai/toby/provider.py)
    return UrllibProvider(connection, count)


def suggested_kind(file, separate_alarm):
    """frontend proposalAutoSelect.suggestedKind: a known catalog type first, then filename conventions."""
    if file.source_root == 'alarm':
        return 'alarm'
    if file.log_type in KINDS:
        return None if file.log_type == 'alarm' and separate_alarm else file.log_type
    name = file.source_file.split('/')[-1]
    if not re.search(r'\.(?:log|txt)$', name, re.I):
        return None
    if re.match(r'(?:sequence|seq)(?:[_\-.]|$)', name, re.I):
        return 'sequence'
    if re.match(r'(?:(?:submodule|submod)\d*(?:[_\-.]|$)|(?:func|fnc)(?:[_\-.]|$))', name, re.I):
        return 'submodule'
    if not separate_alarm and re.match(r'alarms?(?:[_\-.]|$)', name, re.I):
        return 'alarm'
    return None


def choose_samples(files, chosen, separate_alarm, max_files=MAX_FILES):
    """frontend proposalAutoSelect.chooseSamples: interleave kinds and filename families within the byte budget."""
    selected = list(chosen)
    keys = {(file.source_root, file.source_file) for file, _ in chosen}
    total = sum(file.size for file, _ in chosen)
    candidates = {kind: [] for kind in KINDS}
    for file in files:
        kind = None if (file.source_root, file.source_file) in keys else suggested_kind(file, separate_alarm)
        if kind and 0 <= file.size <= FILE_BYTES:
            candidates[kind].append(file)
    queues = []
    for kind in KINDS:
        groups = {}
        for file in candidates[kind]:
            groups.setdefault(re.sub(r'\d+', '#', file.source_file.split('/')[-1]), []).append(file)
        queue, members = [], [list(group) for group in groups.values()]
        while any(members):
            for group in members:
                if group:
                    queue.append(group.pop(0))
        queues.append((kind, queue))
    while any(queue for _, queue in queues):
        for kind, queue in queues:
            if not queue:
                continue
            file = queue.pop(0)
            if len(selected) < max_files and total + file.size <= TOTAL_BYTES:
                selected.append((file, kind))
                total += file.size
    return selected


async def in_thread(function, *args):
    """Blocking file work (listing, probe, sample reads) off the loop so --timeout can fire."""
    return await asyncio.get_running_loop().run_in_executor(None, functools.partial(function, *args))


async def off_loop(function, *args, **kwargs):
    """Run a DATA check in a thread like the app's ProfileRunner, so --timeout can stop it."""
    cancel = threading.Event()
    future = asyncio.get_running_loop().run_in_executor(
        None, functools.partial(function, *args, cancel_event=cancel, mp_context=multiprocessing.get_context('spawn'), **kwargs))
    try:
        return await asyncio.shield(future)
    finally:
        cancel.set()


def unavailable(error):
    """Name the failure type for diagnosis; never echo provider text (it may carry the URL or key)."""
    debug_log.exception('ai_request', error)
    if isinstance(error, ApiError):  # the provider's local DATA check worker, not the network
        return Failure(f'이 PC의 DATA 검사 작업이 실패했습니다({error.code}). 다시 실행하세요.', error.code)
    return Failure(f'AI 서버에 연결할 수 없습니다({type(error).__name__}). 주소·모델·키·네트워크를 확인하세요.', 'AI_UNAVAILABLE')


class Tool:
    def __init__(self, *, template, date, pm, alarm_template=None, name='win7-ai', version=1, instructions='', aliases=None):
        self.date, self.pm, self.name, self.version, self.instructions = date, pm, name, version, instructions
        self.roots = {pm: template}
        if alarm_template:
            self.roots['alarm'] = alarm_template
        self.aliases = dict(aliases or {})  # the app's module_scope: log alias → PM of the same equipment
        self.warnings = []

    def listing(self, key, profile=None):
        result = catalog_dispatch({'operation': 'files', 'template': self.roots[key], 'pm': key, 'target_date': self.date,
                                   'profile': None if profile is None else profile.model_dump(mode='json')})
        if result.get('changed'):
            raise Failure('목록을 읽는 동안 폴더가 바뀌었습니다. 설비가 다 쓴 날짜로 다시 실행하세요.', 'SOURCE_CHANGED')
        return [LogFile.model_validate(item) for item in result['items']]

    def files(self):
        return [file for key in self.roots for file in self.listing(key)]

    def selection(self, explicit=(), auto=True):
        files = self.files()
        known = {(file.source_root, file.source_file): file for file in files}
        chosen = []
        for kind, source_file in explicit:
            key = ('alarm' if kind == 'alarm' and 'alarm' in self.roots else self.pm, source_file.replace('\\', '/'))
            if key not in known:
                raise Failure(f'그날 목록에 없는 파일입니다: {source_file} (--list로 이름을 확인하세요)')
            chosen.append((known[key], kind))
        selected = choose_samples(files, chosen, 'alarm' in self.roots) if auto else chosen
        missing = [kind for kind in KINDS if kind not in {kind for _, kind in selected}]
        if missing:
            raise Failure('표본에 로그 종류가 빠졌습니다: ' + ', '.join(missing)
                          + '. --file 종류=파일 로 직접 고르세요(--list로 목록 확인).', 'SAMPLE_KIND_MISSING')
        if any(file.size > FILE_BYTES for file, _ in selected) or sum(file.size for file, _ in selected) > TOTAL_BYTES:
            raise Failure('표본은 파일당 4 MiB, 전체 16 MiB 이내로 고르세요.', 'QUERY_BUDGET_EXCEEDED')
        return selected

    def sample_files(self, selected):
        rows = [{'source_root': file.source_root, 'source_file': file.source_file, 'log_type': kind,
                 'path': str(root_dir(self.roots[file.source_root]) / file.source_file),
                 'base': str(root_dir(self.roots[file.source_root])),
                 'metadata': file.model_copy(update={'log_type': kind})} for file, kind in selected]
        proof = probe([{'path': row['path'], 'base': row['base']} for row in rows])
        if proof.get('changed'):
            raise Failure('표본 파일이 읽는 동안 바뀌었습니다. 다시 실행하세요.', 'SOURCE_CHANGED')
        if not all(item['readable'] for item in proof['samples']):
            raise Failure('선택한 표본 파일을 읽을 권한이 없습니다.', 'ROOT_ACCESS_DENIED')
        for row, item in zip(rows, proof['samples']):
            row['identity'] = item['identity']
        return rows

    def samples(self, rows):
        try:
            result = read_samples({'files': [{k: v for k, v in row.items() if k != 'metadata'} for row in rows]})
        except BudgetExceeded:
            raise Failure('표본 읽기 한도를 넘었습니다(파일당 4 MiB, 줄 수·줄 길이 한도).', 'QUERY_BUDGET_EXCEEDED') from None
        except SourceChanged:
            raise Failure('표본 파일이 읽는 동안 바뀌었습니다. 다시 실행하세요.', 'SOURCE_CHANGED') from None
        if 'error' in result:
            raise Failure('표본을 만들 수 없습니다. 종류마다 내용이 있는 파일을 고르세요.', 'SAMPLE_INVALID')
        return [LogSample.model_validate(item) for item in result['data']['samples']]

    def jobs(self, rows):
        return [FileJob(pathlib.Path(row['path']), row['metadata'], pm=None if row['log_type'] == 'alarm' else self.pm)
                for row in rows]

    def period_jobs(self, profile):
        """ProfileService._scan(full=True) without the app's settings store."""
        available = []
        for key in self.roots:
            try:
                files = self.listing(key, profile)
            except (OSError, ValueError):
                if key != 'alarm':
                    raise
                self.warnings.append('ALARM_ROOT_UNAVAILABLE')  # the app goes on with the same warning
                print('  경고: 알람 경로를 읽지 못해 전체 시험 파싱에서 뺐습니다.')
                continue
            for file in files:
                if key == 'alarm' and file.log_type not in (None, 'alarm'):
                    continue
                if key != 'alarm' and 'alarm' in self.roots and file.log_type == 'alarm':
                    continue
                available.append(file)
        return [FileJob(root_dir(self.roots[file.source_root]) / file.source_file, file,
                        pm=None if file.log_type == 'alarm' else self.pm)
                for file in available if not (file.log_type is None and not file.source_file.lower().endswith('.log'))]

    def routed(self, profile, selected):
        """ProposalService._snapshot(body, profile): the candidate's file patterns must route each sample to its kind."""
        listed = {}
        for key in sorted({file.source_root for file, _ in selected}):
            listed.update(((item.source_root, item.source_file), item) for item in self.listing(key, profile))
        for file, kind in selected:
            item = listed.get((file.source_root, file.source_file))
            if item is None:
                raise Failure(f'선택한 날짜의 파일을 찾을 수 없습니다: {file.source_file}', 'RESOURCE_NOT_FOUND')
            if item.log_type != kind:
                raise Failure(f'{kind}: 후보의 파일 이름 규칙이 표본 {file.source_file}을(를) '
                              f'{item.log_type or "종류 모름"}(으)로 나눕니다.', 'UNSUPPORTED_PROFILE')

    def request(self, sample, samples, instructions):
        file_kinds, owners = source_file_context(samples, dict(selected_pm=self.pm, pm_aliases=self.aliases))
        return ProposalInput(name=self.name, version=self.version, sample=sample, instructions=instructions,
                             selected_pm=self.pm, pm_aliases=self.aliases, target_date=self.date,
                             selected_file_kinds=file_kinds, observed_submodules=owners)

    async def candidate(self, provider, samples, instructions):
        """ProposalService._candidate_scoped for a parallel-kinds provider."""
        requests = [self.request(sample, samples, instructions) for sample in samples]
        counts = []
        for request in requests:
            try:
                count = await provider.count_input_tokens(request.model_copy(deep=True))
            except Exception as error:
                debug_log.exception('tokenizer')
                raise Failure(f'토크나이저를 사용할 수 없습니다({type(error).__name__}, tiktoken_cache 확인).', 'AI_UNAVAILABLE') from None
            if type(count) is not int or count < 0:
                raise Failure('토크나이저 결과가 올바르지 않습니다.', 'AI_UNAVAILABLE')
            if count + OUTPUT_TOKENS > CONTEXT_TOKENS:
                raise Failure('전체 프롬프트와 예약 출력이 30000토큰을 넘습니다. 표본 파일 수를 줄이세요.', 'TOKEN_BUDGET_EXCEEDED')
            counts.append(count)

        async def generated(request, count):
            try:
                raw = await provider.generate(request.model_copy(deep=True), max_output_tokens=OUTPUT_TOKENS)
            except TimeoutError:
                raise Failure('AI 응답 시간이 초과되었습니다.', 'AI_TIMEOUT') from None
            except ProposalBudgetExceeded:
                raise Failure('수정 요청이 30000토큰 예산을 넘었습니다.', 'TOKEN_BUDGET_EXCEEDED') from None
            except InvalidProposalResponse as error:
                raise Failure(f'{request.sample.log_type}: AI 후보가 표본 검증을 통과하지 못했습니다'
                              f'(단계 {error.stage}, 문제 {len(error.issues)}개).', 'UNSUPPORTED_PROFILE') from None
            except Exception as error:
                raise unavailable(error) from None
            try:
                profile, output = checked_candidate(raw, request, count)
            except (ValueError, TypeError):
                raise Failure(f'{request.sample.log_type}: AI 후보의 구조·규칙·버전 또는 사용량을 확인할 수 없습니다.',
                              'UNSUPPORTED_PROFILE') from None
            print(f'  - {request.sample.log_type} 후보 생성')
            return profile, output, count

        tasks = [asyncio.ensure_future(generated(request, count)) for request, count in zip(requests, counts)]
        try:
            results = await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        profiles = [item[0] for item in results]
        merged = profiles[0].model_copy(update={'log_types': [kind for profile in profiles for kind in profile.log_types]})
        return merged, [item[1] for item in results], [item[2] for item in results]

    async def repaired(self, provider, samples, instructions, previous, outputs, counts, affected):
        """ProposalService._repair_candidate."""
        profiles = {kind.log_type: previous.model_copy(update={'log_types': [kind]}) for kind in previous.log_types}
        outputs, counts = dict(zip(KINDS, outputs)), dict(zip(KINDS, counts))
        for sample in samples:
            kind = sample.log_type
            if kind not in affected:
                continue
            request = self.request(sample, samples, instructions)
            try:
                raw = await provider.repair(request.model_copy(deep=True), profiles[kind].model_copy(deep=True),
                                            max_output_tokens=OUTPUT_TOKENS)
                revised, output = checked_repair(raw, request)
            except TimeoutError:
                raise Failure('AI 응답 시간이 초과되었습니다.', 'AI_TIMEOUT') from None
            except ProposalBudgetExceeded:
                raise Failure('규칙 수정 입력이 30000토큰 예산을 넘었습니다.', 'TOKEN_BUDGET_EXCEEDED') from None
            except (InvalidProposalResponse, ValueError, TypeError):
                raise Failure(f'{kind}: 실패 규칙만 고친 결과가 검증을 통과하지 못했습니다.', 'UNSUPPORTED_PROFILE') from None
            except Exception as error:
                raise unavailable(error) from None
            profiles[kind], outputs[kind] = revised, output
            counts[kind] = output.attempts[0].counted_input_tokens
        merged = previous.model_copy(update={'log_types': [profiles[kind].log_types[0] for kind in KINDS]})
        return merged, [outputs[kind] for kind in KINDS], [counts[kind] for kind in KINDS]

    async def propose(self, provider, selected):
        """ProposalService.propose without the database, settings store and progress state."""
        rows = await in_thread(self.sample_files, selected)
        samples = await in_thread(self.samples, rows)
        jobs = self.jobs(rows)
        instructions = self.instructions
        affected, rounds, attempts = set(), [], []
        choice = CoverageChoice()
        repair_count = 0
        generation_session = getattr(provider, 'generation_session', contextlib.nullcontext)
        for attempt in range(FULL_TRIAL_REPAIRS + 1):
            print(f'[{attempt + 1}/{FULL_TRIAL_REPAIRS + 1}] AI 후보 ' + ('생성' if attempt == 0 else '수정'))
            if attempt == 0:
                with generation_session():
                    profile, outputs, counts = await self.candidate(provider, samples, instructions)
            else:
                try:
                    profile, outputs, counts = await self.repaired(provider, samples, instructions,
                                                                   profile, outputs, counts, affected)
                except Failure as error:
                    # A failed model repair must not destroy an already measured candidate (the app does the same).
                    if choice.payload is None or error.code != 'UNSUPPORTED_PROFILE':
                        raise
                    choice.reason = 'repair_failed'
                    attempts.append(dict(attempt=attempt, repair_error=error.code))
                    rounds.append(dict(attempt=attempt, outputs={kind: dict(usage=None, attempts=[]) for kind in affected}))
                    break
            rounds.append(dict(attempt=attempt, outputs={kind: output.model_dump(mode='json', exclude={'profile_json', 'reasons'})
                                                         for kind, output in zip(KINDS, outputs) if attempt == 0 or kind in affected}))
            await in_thread(self.routed, profile, selected)
            report = await off_loop(check_profile, jobs, profile, pm_aliases=self.aliases, max_lines=200, workers=2, timeout_s=30)
            debug_log.event('tool_sample_check', attempt=attempt, can_proceed=report.can_proceed, kinds=[dict(
                log_type=debug_log.code(row.log_type), files=row.files, total=row.total, passed=row.passed, verdict=row.verdict,
                failed_files=len(row.failed_files), unmatched={debug_log.code(k): n for k, n in row.unmatched.items()})
                for row in report.log_types])
            if not report.can_proceed or any(item.verdict == 'none' or item.failed_files for item in report.log_types):
                if choice.payload is not None:
                    choice.reason = 'no_improvement'
                    attempts.append(dict(attempt=attempt, repair_error='sample_validation_failed'))
                    break
                raise Failure('후보 규칙이 200행 표본 검증을 통과하지 못했습니다.', 'UNSUPPORTED_PROFILE')
            print('  - 전체 기간 시험 파싱')
            whole = await in_thread(self.period_jobs, profile)
            trial = await off_loop(trial_parse, whole, profile, pm_aliases=self.aliases, workers=2, timeout_s=60)
            attempts.append(trial_diagnostic(trial, attempt))
            debug_log.event('tool_trial', attempt=attempt, files=trial.files, lines=trial.lines, unparsed=trial.unparsed_lines,
                            partial=trial.partial_lines, failed_files=dict(Counter(debug_log.code(r) for r in trial.failed_files.values())),
                            can_approve=trial.can_approve)
            if any(reason != 'unknown_log_type' for reason in trial.failed_files.values()):
                raise Failure('전체 기간 파일 읽기에 실패했습니다. AI 규칙 수정으로 해결할 수 없습니다.', 'UNSUPPORTED_PROFILE')
            passed = trial.lines - trial.unparsed_lines - trial.partial_lines
            print(f'    읽은 줄 {passed:,}/{trial.lines:,}')
            if choice.consider(total=trial.lines, passed=passed, eligible=trial.can_approve and report_acceptable(report),
                               complete=passed == trial.lines, attempt=attempt,
                               payload=(profile, outputs, counts, report, trial)):
                break
            if 'unknown_log_type' in trial.failed_files.values():
                raise Failure('전체 기간에 종류를 확인할 수 없는 파일이 있습니다. 그 파일을 --file로 표본에 넣으세요: '
                              + ', '.join(name for name, reason in trial.failed_files.items() if reason == 'unknown_log_type')[:500],
                              'UNSUPPORTED_PROFILE')
            if attempt == FULL_TRIAL_REPAIRS:
                if choice.payload is not None:
                    break
                raise Failure('전체 기간 시험 파싱이 자동 수정 5회 후에도 통과하지 못했습니다.', 'UNSUPPORTED_PROFILE')
            repair_count = attempt + 1
            samples = await in_thread(repair_trial_samples, samples, trial, whole)
            affected = affected_trial_kinds(trial, whole)
            if not affected:
                raise Failure('전체 시험 파싱의 실패 원문을 수정 범위에 연결하지 못했습니다.', 'UNSUPPORTED_PROFILE')
            instructions = (self.instructions + '\n' + trial_feedback(trial))[-3000:]
        choice.finish()
        profile, outputs, counts, report, trial = choice.payload
        complete = not (trial.unparsed_lines or trial.partial_lines)
        summary = {
            'tool': 'sherlog-win7-profile', 'pm': self.pm, 'date': self.date, 'warnings': sorted(set(self.warnings)),
            # Win11 수동 등록 saves source 'manual': full_trial can_approve then also needs no unparsed or partial line.
            'all_lines_parsed': complete, 'manual_registration_approvable': complete and trial.can_approve,
            'selection': {'attempt': choice.attempt, 'reason': choice.reason, 'minimum_parse_percent': MIN_PARSE_PERCENT,
                          'rate': float(choice.score), 'partial': bool(trial.unparsed_lines or trial.partial_lines)},
            'full_trial_repairs': repair_count,
            'full_trial': {key: getattr(trial, key) for key in ('files', 'checked_files', 'lines', 'unparsed_lines',
                                                                 'partial_lines', 'missing_metadata', 'can_approve')},
            'full_trial_attempts': attempts,
            'sample_validation': {row.log_type: {'total': row.total, 'passed': row.passed, 'rate': row.rate}
                                  for row in report.log_types},
            'model': {sample.log_type: output.model for sample, output in zip(samples, outputs)},
            'aggregate_usage': generation_usage(rounds),
            'counted_input_tokens': dict(zip(KINDS, counts)),
            'sample_files': [{'log_type': kind, 'source_root': file.source_root, 'source_file': file.source_file}
                             for file, kind in selected],
        }
        return profile, summary


def output_folder(parent, pm, date):
    """A new, uniquely named folder each run, made before the AI run so an unwritable --out fails first."""
    safe_pm = re.sub(r'[^\w.-]', '_', pm)
    parent.mkdir(parents=True, exist_ok=True)
    return pathlib.Path(tempfile.mkdtemp(prefix=f'sherlog_profile_{safe_pm}_{date}_{datetime.now():%H%M%S}_', dir=str(parent)))


def bounded(coroutine, timeout):
    """asyncio.run without joining executor threads at the end, so a timeout returns at once."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(asyncio.wait_for(coroutine, timeout))
    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        asyncio.set_event_loop(None)
        loop.close()  # shuts the default executor down without waiting for its threads


def write_outputs(out, profile, summary):
    dump = lambda value: json.dumps(value, ensure_ascii=False, indent=2) + '\n'
    (out / 'profile.json').write_text(dump(profile.model_dump(mode='json')), encoding='utf-8')
    (out / 'log_types.json').write_text(dump([kind.model_dump(mode='json') for kind in profile.log_types]), encoding='utf-8')
    (out / 'report.json').write_text(dump(summary), encoding='utf-8')


def arguments(argv=None):
    parser = argparse.ArgumentParser(prog='sherlog-profile', description='SHERLOG AI 프로파일 후보 만들기 (Windows 7용)')
    parser.add_argument('--template', required=True, help=r'모듈 로그 경로. 앱과 같은 꼴, 예: D:\EQLog\{날짜}\PM1')
    parser.add_argument('--date', required=True, help='분석할 날짜 YYYYMMDD (설비가 다 쓴 지난 날짜)')
    parser.add_argument('--pm', required=True, help='로그 안의 PM 이름, 예: Module1')
    parser.add_argument('--alarm-template', help=r'알람 로그가 따로 있으면 그 경로, 예: D:\Alarm\{날짜}')
    parser.add_argument('--list', action='store_true', help='그날 파일과 추천 종류만 보이고 끝낸다')
    parser.add_argument('--file', action='append', default=[], metavar='종류=파일',
                        help='표본 파일 직접 지정(sequence|submodule|alarm). 파일은 --list에 보이는 이름. 여러 번 쓸 수 있다')
    parser.add_argument('--alias', action='append', default=[], metavar='별칭=PM',
                        help='앱 모듈 설정의 별칭과 같다. 로그에 다른 표기(예: 알람의 PM6)로 남는 PM, 예: PM6=Module1. 여러 번 쓸 수 있다')
    parser.add_argument('--no-auto', action='store_true', help='--file로 고른 파일만 쓴다')
    parser.add_argument('--url', help='OpenAI 호환 요청 전체 주소(앱의 AI 설정과 같은 값)')
    parser.add_argument('--model', help='모델 이름')
    parser.add_argument('--ask-key', action='store_true', help='키를 화면에 보이지 않게 입력받는다. 기본은 환경 변수 SHERLOG_AI_KEY, 없으면 키 없음')
    parser.add_argument('--name', default='win7-ai', help='프로파일 이름(기본 win7-ai)')
    parser.add_argument('--version', type=int, default=1, help='프로파일 버전(기본 1)')
    parser.add_argument('--instructions', default='', help='AI에 줄 추가 안내(2000자 이내)')
    parser.add_argument('--out', default='.', help='결과 폴더를 만들 위치(기본 현재 폴더)')
    parser.add_argument('--timeout', type=int, default=900, help='전체 제한 시간(초, 기본 900)')
    options = parser.parse_args(argv)
    if (not re.fullmatch(r'\d{8}', options.date) or '{날짜}' not in options.template
            or (options.alarm_template and '{날짜}' not in options.alarm_template)):
        parser.error('--date는 YYYYMMDD, --template과 --alarm-template에는 {날짜}가 있어야 합니다.')
    if len(options.instructions) > 2000 or options.version < 1 or options.timeout < 1:
        parser.error('--instructions는 2000자 이내, --version과 --timeout은 1 이상입니다.')
    options.aliases = {}
    for item in options.alias:
        alias, _, pm = (part.strip() for part in item.partition('='))
        if not alias or not pm or alias == pm or alias in options.aliases:
            parser.error('--alias는 별칭=PM 꼴이고, 별칭은 PM 이름과 달라야 하며 한 번씩만 씁니다.')
        options.aliases[alias] = pm
    explicit = []
    for item in options.file:
        kind, _, name = item.partition('=')
        if kind not in KINDS or not name:
            parser.error('--file은 sequence=파일, submodule=파일, alarm=파일 꼴입니다.')
        explicit.append((kind, name))
    options.explicit = explicit
    if not options.list and not (options.url and options.model):
        parser.error('--url과 --model이 필요합니다(--list는 제외).')
    return options


def main(argv=None):
    options = arguments(argv)
    debug_log.install()
    started = time.monotonic()
    debug_log.event('tool_start', python=platform.python_version(), os=platform.platform(), list=options.list,
                    explicit_files=len(options.explicit), auto=not options.no_auto, timeout=options.timeout)
    tool = Tool(template=options.template, date=options.date, pm=options.pm, alarm_template=options.alarm_template,
                name=options.name, version=options.version, instructions=options.instructions, aliases=options.aliases)
    out, done = None, False
    try:
        if options.list:
            separate = 'alarm' in tool.roots
            for file in tool.files():
                print(f'{suggested_kind(file, separate) or "-":10} {file.size:>12,}  {file.source_root}  {file.source_file}')
            return 0
        key = getpass.getpass('AI 키(입력은 보이지 않음): ') if options.ask_key else os.environ.get('SHERLOG_AI_KEY', '')
        try:
            connection = AiConnection(base_url=options.url, model=options.model, api_key=key)
        except ValueError as error:
            raise Failure(f'AI 접속 정보가 올바르지 않습니다: {error}') from None
        provider = make_provider(connection)
        try:
            out = output_folder(pathlib.Path(options.out), options.pm, options.date)
        except OSError:
            raise Failure('결과 폴더를 만들 수 없습니다(--out 위치와 쓰기 권한 확인).', 'OUTPUT_UNAVAILABLE') from None

        async def run():
            selected = await in_thread(tool.selection, options.explicit, not options.no_auto)
            debug_log.event('tool_samples', kinds=dict(Counter(debug_log.code(kind) for _, kind in selected)))
            print(f'표본 파일 {len(selected)}개: ' + ', '.join(f'{kind} {sum(1 for _, k in selected if k == kind)}' for kind in KINDS))
            return await tool.propose(provider, selected)
        try:
            profile, summary = bounded(run(), options.timeout)
        except TimeoutError:
            debug_log.event('tool_failed', code='AI_TIMEOUT', seconds=round(time.monotonic() - started))
            print(f'실패(AI_TIMEOUT): {options.timeout}초 안에 끝나지 않았습니다.', file=sys.stderr)
            with contextlib.suppress(OSError):
                out.rmdir()
            logging.shutdown()
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(2)  # a stuck model call or share read keeps its thread alive; a normal exit would wait for it
        write_outputs(out, profile, summary)
        done = True
        selection = summary['selection']
        debug_log.event('tool_done', rate=selection['rate'], reason=debug_log.code(selection['reason']),
                        manual_approvable=summary['manual_registration_approvable'], repairs=summary['full_trial_repairs'],
                        seconds=round(time.monotonic() - started))
        print(f'완료: 전체 기간 {selection["rate"]:.1%} 읽음({selection["reason"]}). 결과 폴더: {out}')
        print('Windows 11 앱: 파싱 기준 → 도구 결과 가져오기 → profile.json과 report.json을 함께 고릅니다.')
        if not summary['manual_registration_approvable']:
            print('주의: 예비 방법인 수동 등록(log_types.json 붙여 넣기)으로는 이 후보를 승인할 수 없습니다. 수동 등록은 '
                  '전체 시험 파싱에서 모든 줄을 읽고 파일 실패·메타데이터 누락이 없어야 승인됩니다. 도구 결과 가져오기를 쓰십시오.')
        return 0
    except Failure as error:
        debug_log.event('tool_failed', code=debug_log.code(error.code), seconds=round(time.monotonic() - started))
        print(f'실패({error.code}): {error}', file=sys.stderr)
    except FileNotFoundError:
        debug_log.exception('tool')
        print('실패: 로그 경로나 그날 폴더를 찾을 수 없습니다(--template, --date 확인).', file=sys.stderr)
    except PermissionError:
        debug_log.exception('tool')
        print('실패: 로그 폴더를 읽을 권한이 없습니다.', file=sys.stderr)
    finally:
        if out is not None and not done:
            with contextlib.suppress(OSError):
                out.rmdir()  # only the still-empty result folder, also on an unexpected error
    return 2


if __name__ == '__main__':
    sys.exit(main())
