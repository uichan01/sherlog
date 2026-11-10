"""Explicit request -> bounded DATA samples -> injected AI -> checked new draft."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
import time

from api.catalog_paging import digest
from api.catalog_runner import CatalogRunner
from api.errors import ApiError
from api.models import ErrorDetail
from api.proposal_diagnostics import public_diagnostics
from api.proposal_limits import FILE_BYTES, TOTAL_BYTES
from api.profile_models import Selection
from api.profile_repository import public_record, record_tag
from api.profile_service import PROBE
from api.proposal_provider import (CONTEXT_TOKENS, OUTPUT_TOKENS, MAX_REPAIRS, InvalidProposalResponse,
                                  ProposalBudgetExceeded, ProposalInput, ProposalOutput, accepted_output)
from api.settings_service import invalid
from parsing.catalog import root_dir
from parsing.models import LogFile
from parsing.profile import ParsingProfile
from parsing.runner import FileJob
from parsing.sampling import (LogSample, SampleLine, SAMPLE_TOKENS, _private_pattern,
                              _pseudonym, _shape, estimate_tokens)
from parsing.engine import decode_line
from parsing.profile_quality import CoverageChoice, MIN_PARSE_PERCENT, report_acceptable

KINDS = ('sequence', 'submodule', 'alarm')
WORKER = Path(__file__).with_name('proposal_sample_worker.py')
FULL_TRIAL_REPAIRS = 5


def generation_usage(rounds):
    """Count discarded repair replies too; unavailable usage must remain unknown."""
    result = {}
    for kind in KINDS:
        calls = []
        for row in rounds:
            output = row['outputs'].get(kind)
            if output is None:
                continue
            calls.extend([item.get('usage') for item in output.get('attempts', [])]
                         or [output.get('usage')])
        result[kind] = {key: (sum(call[key] for call in calls)
            if calls and all(call is not None and call.get(key) is not None for call in calls) else None)
            for key in ('input_tokens', 'output_tokens')}
    return result


def trial_diagnostic(trial, attempt):
    """Bounded event IDs and counts; never copy raw log text into diagnostics."""
    return dict(attempt=attempt,files=trial.files,checked_files=trial.checked_files,
        lines=trial.lines,unparsed_lines=trial.unparsed_lines,partial_lines=trial.partial_lines,
        missing_metadata=trial.missing_metadata,failed_files=trial.failed_files,
        failure_event_ids=trial.failure_event_ids,
        failure_ids_truncated=trial.failure_ids_truncated,
        failure_fingerprints=trial.failure_fingerprints,can_approve=trial.can_approve)


def affected_trial_kinds(trial, jobs):
    owners={f'{job.log_file.source_root}/{job.log_file.source_file}':job.log_file.log_type for job in jobs}
    affected=set()
    for ids in trial.failure_event_ids.values():
        affected.update(owners[event_id.rpartition(':')[0]] for event_id in ids
                        if event_id.rpartition(':')[0] in owners)
    return affected


def repair_trial_samples(samples, trial, jobs):
    """Add bounded, pseudonymized failed full-period lines to the next model input."""
    by_id = {f'{job.log_file.source_root}/{job.log_file.source_file}': job for job in jobs}
    wanted = {}
    for reason in ('unparsed', 'partial', 'recipe', 'wafer', 'lot', 'slot'):
        for event_id in trial.examples.get(reason, [])[:5]:
            prefix, _, line = event_id.rpartition(':')
            job = by_id.get(prefix)
            if job is not None and line.isdigit() and job.log_file.log_type in KINDS:
                wanted.setdefault((job.log_file.log_type, job.log_file.source_file), set()).add(int(line))
    additions = {kind: [] for kind in KINDS}
    for (kind, source_file), line_numbers in list(wanted.items())[:12]:
        job = next(job for job in jobs if job.log_file.log_type == kind and job.log_file.source_file == source_file)
        with job.path.open('rb') as stream:
            for line_no, raw in enumerate(stream, 1):
                if line_no not in line_numbers:
                    continue
                text = decode_line(raw.rstrip(b'\r\n'), ('utf-8', 'cp949'))[0]
                if line_no == 1:
                    text = text.lstrip('\ufeff')
                if text.strip():
                    additions[kind].append((source_file, line_no, text[:800]))
                if len(additions[kind]) >= 15:
                    break
    repaired = []
    for sample in samples:
        rows = additions[sample.log_type]
        if not rows:
            repaired.append(sample)
            continue
        hide = _private_pattern(rows)
        extra = [SampleLine(source_file=source_file, line_no=line_no,
            text=hide.sub(lambda match: _pseudonym(match.group(), sample.seed), text) if hide else text,
            shape=_shape(text, hide)) for source_file, line_no, text in rows]
        existing = {(line.source_file, line.line_no) for line in sample.block + sample.lines}
        extra = [line for line in extra if (line.source_file, line.line_no) not in existing]
        # Keep the sequential block and trial failures; discard optional old
        # examples from the tail if the next prompt approaches its sample budget.
        lines = extra + list(sample.lines)
        cost = lambda values: sum(estimate_tokens(row.text) for row in values)
        while lines and cost(sample.block + lines) > SAMPLE_TOKENS - 1000 and len(lines) > len(extra):
            lines.pop()
        repaired.append(sample.model_copy(update={'lines':lines,
            'used_tokens':cost(sample.block + lines), 'total_lines':sample.total_lines + len(extra)}))
    return repaired


def changed():
    raise ApiError(409, 'SOURCE_CHANGED', '표본이나 설정이 변경되었습니다. 파일을 다시 선택하세요.')


def timeout():
    return ApiError(504, 'AI_TIMEOUT', '프로파일 제안 시간이 초과되었습니다. 다시 요청하세요.', retryable=True)


class ProposalService:
    def __init__(self, profiles, provider=None, *, timeout_s=900):
        self.profiles = profiles
        self.provider = provider
        self.timeout_s = min(timeout_s, 900)
        self.sampler = CatalogRunner(timeout=30, max_workers=1)
        self.tasks = set()
        self.provider_tasks = set()
        self.active = False
        self.closed = False
        self.progress_state = None
        self.trial_attempts = []

    def _progress(self, body, stage, percent, *, status='running', completed_kinds=None, repair_attempt=None):
        if body.progress_id is None:
            return
        previous = self.progress_state if self.progress_state and self.progress_state['progress_id'] == body.progress_id else None
        self.progress_state = {'progress_id':body.progress_id, 'status':status, 'stage':stage,
            'percent':max(percent, previous['percent'] if previous else 0),
            'completed_kinds':completed_kinds if completed_kinds is not None else previous['completed_kinds'] if previous else 0,
            'total_kinds':3, 'repair_attempt':repair_attempt if repair_attempt is not None else previous['repair_attempt'] if previous else 0,
            'max_repair_attempts':FULL_TRIAL_REPAIRS}

    def progress(self, progress_id):
        if self.progress_state is None or self.progress_state['progress_id'] != progress_id:
            raise ApiError(404, 'RESOURCE_NOT_FOUND', '해당 AI 후보 생성 진행 상태를 찾을 수 없습니다.')
        return self.progress_state

    def _result(self, result):
        try:
            return self.profiles.catalog._result(result)
        except ApiError as error:
            if error.code == 'CURSOR_STALE':
                changed()
            raise

    async def _snapshot(self, body, profile=None):
        selection, module, settings, tag, roots, aliases = self.profiles._selection(Selection(module_id=body.samples.module_id, target_date=body.samples.target_date))
        selected = []
        for file in body.samples.files:
            source = file.source_file
            if (not source or '\\' in source or ':' in source or any(ord(c) < 32 for c in source)
                    or PurePosixPath(source).is_absolute() or PureWindowsPath(source).is_absolute()
                    or any(part in ('', '.', '..') for part in source.split('/'))):
                invalid('samples.files')
            expected_root = 'alarm' if file.log_type == 'alarm' and 'alarm' in roots else module.pm
            if file.source_root != expected_root:
                invalid('samples.files.source_root')
        catalogs = {}
        for source in sorted({file.source_root for file in body.samples.files}):
            catalogs[source] = self._result(await self.profiles.catalog.runner.run({'operation':'files',
                'template':roots[source]['path_template'], 'pm':source, 'target_date':selection.target_date,
                'profile':None if profile is None else profile.model_dump(mode='json')},
                timeout=30))  # -510: 제안은 화면이 15분까지 기다린다. 공유 경로 여유
        for file_index, file in enumerate(body.samples.files):
            item = next((item for item in catalogs[file.source_root]['items'] if item['source_file'] == file.source_file), None)
            if item is None:
                raise ApiError(404, 'RESOURCE_NOT_FOUND', '선택한 날짜의 파일을 찾을 수 없습니다.')
            if profile is not None and item['log_type'] != file.log_type:
                raise ApiError(422, 'UNSUPPORTED_PROFILE', '후보 파일 규칙이 선택한 로그 종류와 맞지 않습니다.', details=[
                    ErrorDetail(field='generation.stage', reason='settings'),
                    ErrorDetail(field='generation.log_type', reason=file.log_type),
                    ErrorDetail(field=f'samples.files.{file_index}', reason='file_pattern_mismatch')])
            metadata = LogFile.model_validate(item).model_copy(update={'log_type':file.log_type})
            selected.append({'source_root':file.source_root, 'source_file':file.source_file, 'log_type':file.log_type,
                'path':str(root_dir(roots[file.source_root]['path_template']) / file.source_file),
                'base':str(root_dir(roots[file.source_root]['path_template'])), 'metadata':metadata})
        # Reject over-budget selections before reading file bodies or calling AI.
        if any(f['metadata'].size > FILE_BYTES for f in selected) or sum(f['metadata'].size for f in selected) > TOTAL_BYTES:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '표본은 파일당 4 MiB, 전체 16 MiB 이내로 선택하세요.',
                           details=[ErrorDetail(field='samples.files', reason='sample_read_budget')])
        proof = self._result(await self.profiles.catalog.runner.run({'files':[
            {'path':file['path'],'base':file['base']} for file in selected]},worker=PROBE))
        if not all(item['readable'] for item in proof['samples']):
            raise ApiError(403, 'ROOT_ACCESS_DENIED', '선택한 표본 파일을 읽을 권한이 없습니다.')
        for file, item in zip(selected, proof['samples'], strict=True):
            file['identity'] = item['identity']
        signature = digest({'settings':tag, 'files':[(f['source_root'],f['source_file'],f['log_type'],f['identity']) for f in selected]})
        return {'selection':selection, 'module':module, 'aliases':aliases, 'settings':settings, 'tag':tag, 'files':selected, 'signature':signature}

    def _done(self, task):
        self.provider_tasks.discard(task)
        if not task.cancelled():
            task.exception()  # Retrieve abandoned failures without logging provider text.

    async def _invoke(self, operation, deadline):
        task = asyncio.create_task(operation)
        self.provider_tasks.add(task)
        task.add_done_callback(self._done)
        try:
            done, _ = await asyncio.wait({task}, timeout=max(0, deadline-time.monotonic()))
            if not done:
                task.cancel()
                raise TimeoutError()
            if task.cancelled():
                raise RuntimeError('Provider cancelled its own operation.')
            return task.result()
        except asyncio.CancelledError:
            if not task.cancelling():
                task.cancel()
            raise

    async def _candidate(self, body, samples, deadline, snapshot):
        from contextlib import nullcontext
        factory=getattr(self.provider,'generation_session',nullcontext)
        with factory():
            return await self._candidate_scoped(body,samples,deadline,snapshot)

    async def _candidate_scoped(self, body, samples, deadline, snapshot):
        from parsing.proposal_filename_generalization import source_file_context
        file_kinds, owners = source_file_context(samples, dict(selected_pm=snapshot['module'].pm,
                                                              pm_aliases=snapshot['aliases']))
        requests=[ProposalInput(name=body.name,version=body.version,sample=sample,instructions=body.instructions,
            selected_pm=snapshot['module'].pm,pm_aliases=snapshot['aliases'],target_date=body.samples.target_date,
            selected_file_kinds=file_kinds,observed_submodules=owners)
            for sample in samples]
        completed_kinds = 0

        async def counted(request):
            try:
                count = await self._invoke(self.provider.count_input_tokens(request.model_copy(deep=True)), deadline)
                if type(count) is not int or count < 0:
                    raise ValueError('Tokenizer count required.')
            except TimeoutError:
                raise timeout() from None
            except Exception:
                raise ApiError(503, 'AI_UNAVAILABLE', 'AI 제공자 또는 토크나이저를 사용할 수 없습니다.', retryable=True) from None
            if count + OUTPUT_TOKENS > CONTEXT_TOKENS:
                raise ApiError(422, 'TOKEN_BUDGET_EXCEEDED', '전체 프롬프트와 예약 출력이 30000토큰을 초과합니다.')
            return count

        async def generated(request,count):
            nonlocal completed_kinds
            self._progress(body, 'generating', 30)
            try:
                raw = await self._invoke(self.provider.generate(request.model_copy(deep=True), max_output_tokens=OUTPUT_TOKENS), deadline)
            except TimeoutError:
                raise timeout() from None
            except ProposalBudgetExceeded:
                raise ApiError(422, 'TOKEN_BUDGET_EXCEEDED', '수정 요청의 전체 입력과 예약 출력을 30000토큰 안에 넣을 수 없습니다.') from None
            except InvalidProposalResponse as error:
                raise ApiError(422, 'UNSUPPORTED_PROFILE', 'AI 후보의 구조·규칙·버전 또는 사용량을 확인하세요.',
                               details=public_diagnostics(error, request, body)) from None
            except Exception:
                raise ApiError(503, 'AI_UNAVAILABLE', 'AI 제공자를 사용할 수 없습니다.', retryable=True) from None
            try:
                output = ProposalOutput.model_validate(raw).model_copy(deep=True)
                profile = ParsingProfile.model_validate_json(output.profile_json, strict=True)
                if (profile.name,profile.version,profile.status,profile.source) != (body.name,body.version,'draft','llm'):
                    raise ValueError('Candidate identity or state mismatch.')
                if [item.log_type for item in profile.log_types] != [request.sample.log_type]:
                    raise ValueError('Candidate kind mismatch.')
                if output.attempts:
                    if ([a.attempt for a in output.attempts] != list(range(1, len(output.attempts)+1))
                            or not accepted_output(output)
                            or output.attempts[-1].usage != output.usage
                            or output.attempts[0].counted_input_tokens != count):
                        raise ValueError('Inconsistent generation attempt accounting.')
                for usage in [output.usage] + [a.usage for a in output.attempts]:
                    if usage is not None and ((usage.input_tokens or 0)+(usage.output_tokens or 0) > CONTEXT_TOKENS
                            or (usage.input_tokens or 0) > CONTEXT_TOKENS-OUTPUT_TOKENS or (usage.output_tokens or 0) > OUTPUT_TOKENS):
                        raise ValueError('Actual per-call usage exceeded budget.')
            except (ValueError, TypeError):
                raise ApiError(422, 'UNSUPPORTED_PROFILE', 'AI 후보의 구조·규칙·버전 또는 사용량을 확인하세요.', details=[
                    ErrorDetail(field='generation.stage', reason='schema'),
                    ErrorDetail(field='generation.log_type', reason=request.sample.log_type)]) from None
            completed_kinds += 1
            self._progress(body, 'generating', 30 + completed_kinds * 18, completed_kinds=completed_kinds)
            return profile,output,count

        if getattr(self.provider,'parallel_kinds',False):
            # Preflight every kind before spending any model call. At most the
            # three required kinds run concurrently; results retain input order.
            counts=[await counted(request) for request in requests]
            tasks=[asyncio.create_task(generated(request,count)) for request,count in zip(requests,counts)]
            try:
                results=await asyncio.gather(*tasks)
            except BaseException:
                for task in tasks:
                    if not task.done(): task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
                raise
        else:
            results=[]
            for request in requests:
                results.append(await generated(request,await counted(request)))
        profiles=[item[0] for item in results]
        outputs=[item[1] for item in results]
        counts=[item[2] for item in results]
        merged=profiles[0].model_copy(update={'log_types':[kind for profile in profiles for kind in profile.log_types]})
        return merged,outputs,counts

    async def _repair_candidate(self, body, samples, deadline, snapshot, previous, outputs, counts, affected):
        if not hasattr(self.provider,'repair'):
            raise ApiError(422,'UNSUPPORTED_PROFILE','AI 제공자가 규칙 단위 수정을 지원하지 않습니다.',
                           details=[ErrorDetail(field='generation.stage',reason='full_trial')])
        from parsing.proposal_filename_generalization import source_file_context
        file_kinds,owners=source_file_context(samples,dict(selected_pm=snapshot['module'].pm,
                                                          pm_aliases=snapshot['aliases']))
        profiles={kind.log_type:previous.model_copy(update={'log_types':[kind]}) for kind in previous.log_types}
        updated_outputs=dict(zip(KINDS,outputs))
        updated_counts=dict(zip(KINDS,counts))
        for sample in samples:
            kind=sample.log_type
            if kind not in affected:
                continue
            request=ProposalInput(name=body.name,version=body.version,sample=sample,
                instructions=body.instructions,selected_pm=snapshot['module'].pm,
                pm_aliases=snapshot['aliases'],target_date=body.samples.target_date,
                selected_file_kinds=file_kinds,observed_submodules=owners)
            try:
                raw=await self._invoke(self.provider.repair(request.model_copy(deep=True),
                    profiles[kind].model_copy(deep=True),max_output_tokens=OUTPUT_TOKENS),deadline)
                output=ProposalOutput.model_validate(raw)
                revised=ParsingProfile.model_validate_json(output.profile_json,strict=True)
                if ([item.log_type for item in revised.log_types]!=[kind]
                        or (revised.name,revised.version,revised.status,revised.source)
                        !=(body.name,body.version,'draft','llm')
                        or not output.attempts or not accepted_output(output)):
                    raise ValueError('Invalid scoped repair result')
                for usage in [output.usage]+[item.usage for item in output.attempts]:
                    if usage is not None and ((usage.input_tokens or 0)+(usage.output_tokens or 0)>CONTEXT_TOKENS
                            or (usage.output_tokens or 0)>OUTPUT_TOKENS):
                        raise ValueError('Repair exceeded token budget')
            except TimeoutError:
                raise timeout() from None
            except ProposalBudgetExceeded:
                raise ApiError(422,'TOKEN_BUDGET_EXCEEDED','규칙 수정 입력이 30000토큰 예산을 초과했습니다.') from None
            except InvalidProposalResponse as error:
                raise ApiError(422,'UNSUPPORTED_PROFILE','실패 규칙만 수정해도 표본 검증을 통과하지 못했습니다.',
                    details=public_diagnostics(error,request,body)) from None
            except (ValueError,TypeError):
                raise ApiError(422,'UNSUPPORTED_PROFILE','규칙 수정 결과의 구조를 확인할 수 없습니다.',
                    details=[ErrorDetail(field='generation.stage',reason='schema')]) from None
            profiles[kind]=revised
            updated_outputs[kind]=output
            updated_counts[kind]=output.attempts[0].counted_input_tokens
        merged=previous.model_copy(update={'log_types':[profiles[kind].log_types[0] for kind in KINDS]})
        return merged,[updated_outputs[kind] for kind in KINDS],[updated_counts[kind] for kind in KINDS]

    async def propose(self, body):
        if self.closed or self.active or self.provider_tasks:
            raise ApiError(503, 'BUSY', '프로파일 제안이 진행 중입니다.', retryable=True)
        if self.provider is None:
            raise ApiError(503, 'AI_UNAVAILABLE', 'AI 프로파일 생성기가 연결되지 않았습니다.')
        self.active = True
        self.trial_attempts = []
        self._progress(body, 'checking_files', 5)
        task = asyncio.current_task();self.tasks.add(task)
        deadline = time.monotonic()+self.timeout_s
        requested = datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
        try:
            with self.profiles.database.reader() as reader:
                if reader.scalar('SELECT count(*) FROM parsing_profile WHERE profile_version=?',(f'{body.name}-v{body.version}',)):
                    raise ApiError(409, 'RESOURCE_IN_USE', '같은 프로파일 버전이 이미 등록되어 있습니다.')
            async with asyncio.timeout(self.timeout_s):
                before = await self._snapshot(body)
                self._progress(body, 'reading_samples', 15)
                payload = {'files':[{k:v for k,v in file.items() if k != 'metadata'} for file in before['files']]}
                data = self._result(await self.sampler.run(payload,worker=WORKER))
                samples = [LogSample.model_validate(item) for item in data['samples']]
                self._progress(body, 'preparing_input', 25)
                jobs = [FileJob(Path(file['path']),file['metadata'],pm=None if file['log_type']=='alarm' else before['module'].pm)
                        for file in before['files']]
                candidate_body = body
                repair_count = 0
                affected=set()
                choice = CoverageChoice()
                generation_rounds = []
                for attempt in range(FULL_TRIAL_REPAIRS + 1):
                    if attempt == 0:
                        profile, outputs, counts = await self._candidate(candidate_body,samples,deadline,before)
                    else:
                        try:
                            profile, outputs, counts = await self._repair_candidate(candidate_body,samples,deadline,
                                before,profile,outputs,counts,affected)
                        except ApiError as error:
                            # A failed model repair must not destroy an already measured 90% candidate.
                            # Authentication, cancellation, file changes and infrastructure failures still propagate.
                            if choice.payload is None or error.code != 'UNSUPPORTED_PROFILE':
                                raise
                            choice.reason = 'repair_failed'
                            self.trial_attempts.append(dict(attempt=attempt,repair_error=error.code))
                            generation_rounds.append(dict(attempt=attempt,
                                outputs={kind:dict(usage=None,attempts=[]) for kind in affected}))
                            break
                    generation_rounds.append(dict(attempt=attempt,outputs={kind:output.model_dump(mode='json',
                        exclude={'profile_json','reasons'}) for kind,output in zip(KINDS,outputs)
                        if attempt == 0 or kind in affected}))
                    self._progress(body, 'validating', 88)
                    after = await self._snapshot(body,profile)
                    if after['signature'] != before['signature']:
                        changed()
                    report = await self.profiles.runner.run(jobs,profile,before['aliases'])
                    if not report.can_proceed or any(item.verdict=='none' or item.failed_files for item in report.log_types):
                        if choice.payload is not None:
                            choice.reason = 'no_improvement'
                            self.trial_attempts.append(dict(attempt=attempt,repair_error='sample_validation_failed'))
                            break
                        raise ApiError(422, 'UNSUPPORTED_PROFILE', '후보 규칙의 200행 표본 검증을 통과하지 못했습니다.',
                                       details=[ErrorDetail(field='generation.stage', reason='sample')])
                    self._progress(body, 'full_trial', 89 + attempt, repair_attempt=attempt)
                    whole = await self.profiles._scan(profile,before['selection'],full=True)
                    if whole['tag'] != before['tag']:
                        changed()
                    trial = await self.profiles.runner.run_full(whole['jobs'],profile,before['aliases'])
                    self.trial_attempts.append(trial_diagnostic(trial,attempt))
                    if any(reason != 'unknown_log_type' for reason in trial.failed_files.values()):
                        raise ApiError(422, 'UNSUPPORTED_PROFILE', '전체 기간 파일 읽기 실패는 AI 규칙 수정으로 해결할 수 없습니다.',
                                       details=[ErrorDetail(field='generation.stage', reason='full_trial_file')])
                    passed = trial.lines - trial.unparsed_lines - trial.partial_lines
                    eligible = trial.can_approve and report_acceptable(report)
                    stop = choice.consider(total=trial.lines,passed=passed,eligible=eligible,
                        complete=passed == trial.lines,attempt=attempt,
                        payload=(profile,outputs,counts,report,trial,whole['signature']))
                    if stop:
                        break
                    if 'unknown_log_type' in trial.failed_files.values():
                        raise ApiError(422,'UNSUPPORTED_PROFILE',
                            '전체 기간에 종류를 확인할 수 없는 파일이 있습니다. 실패 기록의 파일을 표본에 추가하고 로그 종류를 지정하세요.',
                            details=[ErrorDetail(field='generation.stage',reason='full_trial_file'),
                                     ErrorDetail(field='generation.log_type',reason='unknown_log_type')])
                    if attempt == FULL_TRIAL_REPAIRS:
                        if choice.payload is not None:
                            break
                        raise ApiError(422, 'UNSUPPORTED_PROFILE', '전체 기간 시험 파싱이 자동 수정 5회 후에도 통과하지 못했습니다.',
                                       details=[ErrorDetail(field='generation.stage', reason='full_trial')])
                    repair_count = attempt + 1
                    self._progress(body, 'repairing_full_trial', 89 + repair_count,
                                   repair_attempt=repair_count, completed_kinds=0)
                    samples = repair_trial_samples(samples, trial, whole['jobs'])
                    affected=affected_trial_kinds(trial,whole['jobs'])
                    if not affected:
                        raise ApiError(422,'UNSUPPORTED_PROFILE','전체 시험 파싱의 실패 원문을 수정 범위에 연결하지 못했습니다.',
                            details=[ErrorDetail(field='generation.stage',reason='full_trial')])
                    feedback = (f'Full-period trial failed. Repair the parsing rules for the extra failed raw lines '
                        f'and file names in the sample. Preserve formats that already passed. '
                        f'Unparsed={trial.unparsed_lines}; partial={trial.partial_lines}; '
                        f'missing metadata={trial.missing_metadata}; '
                        f'unrecognized files={list(trial.failed_files)[:8]}; '
                        f'failure examples={ {k:v[:5] for k,v in trial.examples.items() if k in ("unparsed","partial","recipe","wafer","lot","slot")} }.')
                    candidate_body = body.model_copy(update={'instructions':(body.instructions+'\n'+feedback)[-3000:]})
                if choice.finish() is not None:
                    profile,outputs,counts,report,trial,whole_signature = choice.payload
                    checked_scope = await self.profiles._scan(profile,before['selection'],full=True)
                    if checked_scope['tag'] != before['tag'] or checked_scope['signature'] != whole_signature:
                        changed()
                final = await self._snapshot(body,profile)
                if final['signature'] != before['signature']:
                    changed()
            generation = {'model':{s.log_type:o.model for s,o in zip(samples,outputs)},
                'prompt_version':{s.log_type:o.prompt_version for s,o in zip(samples,outputs)},
                'reasons':{s.log_type:o.reasons for s,o in zip(samples,outputs)},
                'usage':{s.log_type:None if o.usage is None else o.usage.model_dump(mode='json') for s,o in zip(samples,outputs)},
                'attempts':{s.log_type:[a.model_dump(mode='json') for a in o.attempts] for s,o in zip(samples,outputs)},
                'aggregate_usage':generation_usage(generation_rounds),
                'field_validation':{s.log_type:None if o.field_validation is None else o.field_validation.model_dump(mode='json')
                                    for s,o in zip(samples,outputs)},
                'sample_refs':[], 'samples':{}, 'requested_at':requested,
                'full_trial_repairs':repair_count,
                'full_trial':trial.model_dump(mode='json'),
                'full_trial_attempts':self.trial_attempts,
                'generation_rounds':generation_rounds,
                'selection':{'attempt':choice.attempt,'reason':choice.reason,
                    'minimum_parse_percent':MIN_PARSE_PERCENT,
                    'rate':float(choice.score),'partial':bool(trial.unparsed_lines or trial.partial_lines)},
                'generated_at':datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),
                'policy':{'context_tokens':CONTEXT_TOKENS,'reserved_output_tokens':OUTPUT_TOKENS,
                    'sample_tokens':SAMPLE_TOKENS,'sample_counter':'DATA utf8-bytes/3 estimate',
                    'counted_input_tokens':dict(zip(KINDS,counts)), 'seed':0,'validation_max_lines':200,
                    'sample_validation_scope':'full_selected_sample',
                    'original_validation_scope':'first_200_physical_lines_per_selected_file',
                    'generation_full_trial_scope':'all_files_for_selected_period',
                    'unseen_message_policy':'retain_raw_and_warn_at_90_percent_with_user_approval',
                    **getattr(self.provider,'generation_policy',{'max_repairs_per_kind':MAX_REPAIRS}),
                    'usage_semantics':'usage/attempts=selected provider output; aggregate_usage=all generation/repair calls, including discarded replies; missing usage=null'}}
            for sample in samples:
                rows = sample.block+sample.lines
                for line in rows:
                    source = next((f for f in before['files'] if f['source_file']==line.source_file and f['log_type']==sample.log_type),None)
                    root = source['source_root'] if source else next(job.log_file.source_root for job in whole['jobs']
                        if job.log_file.source_file==line.source_file and job.log_file.log_type==sample.log_type)
                    generation['sample_refs'].append({'source_root':root,'source_file':line.source_file,
                                                     'line_no':line.line_no,'log_type':sample.log_type})
                stats = next(item for item in report.log_types if item.log_type==sample.log_type)
                generation['samples'][sample.log_type] = {'total_lines':sample.total_lines,'selected_lines':len(rows),
                    'estimated_sample_tokens':sample.used_tokens,'validation':{'total':stats.total,'passed':stats.passed,'rate':stats.rate}}
            if task.cancelling():
                raise asyncio.CancelledError()
            self._progress(body, 'saving', 95)
            def commit():
                with self.profiles.settings.guard:
                    if self.profiles.settings.get()[1] != before['tag']:
                        changed()
                    def save(unit):
                        if time.monotonic() >= deadline:
                            raise timeout()
                        row = self.profiles.repository.insert(unit,profile,generation)
                        if time.monotonic() >= deadline:
                            raise timeout()
                        return row
                    return self.profiles.database.write(save)
            row = await self.profiles._finish(commit)
            self._progress(body, 'completed', 100, status='completed')
            return public_record(row),record_tag(row)
        except TimeoutError:
            raise timeout() from None
        finally:
            if (body.progress_id is not None and self.progress_state is not None
                    and self.progress_state['progress_id'] == body.progress_id
                    and self.progress_state['status'] == 'running'):
                self._progress(body, 'failed', self.progress_state['percent'], status='failed')
            self.active = False;self.tasks.discard(task)

    async def close(self):
        self.closed = True
        tasks = tuple(self.tasks | self.provider_tasks)
        for task in tasks:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await self.sampler.close()
