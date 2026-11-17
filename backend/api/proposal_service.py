"""Explicit request -> bounded DATA samples -> injected AI -> checked new draft."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
import time

from api.catalog_paging import digest
from api.catalog_runner import CatalogRunner, worker_error
from api.errors import ApiError, budget_details
from api.models import ErrorDetail
from api.proposal_diagnostics import public_diagnostics, summary_details
from api.ai_failure_details import proposal_failure
from api.proposal_provider import ProposalProviderFailure
from api.proposal_limits import TOTAL_BYTES, file_byte_limit
from api.profile_models import Selection
from api.profile_repository import public_record, record_tag
from api.profile_service import PROBE
from api.proposal_provider import (CONTEXT_TOKENS, INPUT_TOKENS, OUTPUT_TOKENS, MAX_REPAIRS, InvalidProposalResponse,
                                  ProposalBudgetExceeded, ProposalInput)
from api.proposal_rounds import (affected_trial_kinds, checked_candidate, checked_repair, generation_usage,
                                 repair_trial_samples, trial_diagnostic, trial_feedback)
from api.settings_service import invalid
from parsing.catalog import root_dir
from parsing.models import LogFile
from parsing import debug_log
from parsing.runner import FileJob
from parsing.sampling import LogSample, SAMPLE_TOKENS
from parsing.profile_quality import CoverageChoice, MIN_PARSE_PERCENT, report_acceptable

CHECK_WORKER = Path('proposal_check_worker.py')  # -609: the AI provider's rule-check worker, named in messages

WORKER = Path(__file__).with_name('proposal_sample_worker.py')
FULL_TRIAL_REPAIRS = 5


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
            'total_kinds':len({file.log_type for file in body.samples.files}), 'repair_attempt':repair_attempt if repair_attempt is not None else previous['repair_attempt'] if previous else 0,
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

    async def _store_trial(self, row, profile, whole, trial):
        """-611: store what validateProfile(full=true) would compute again (its 200-line check plus the full trial this
        proposal already ran), so the screen does not read the whole period twice. A failure here only leaves the draft
        unvalidated, as before -611: the screen then validates it itself."""
        try:
            report = await self.profiles.runner.run(whole['sample_jobs'],profile,whole['aliases'])
            _,saved = self.profiles.validation_record(profile,whole,report,trial,False,True)
            await self.profiles._finish(self.profiles.validation_commit(row['profile_version'],record_tag(row),profile,whole,
                                                                       saved,report,trial,False))
        except ApiError as error:
            debug_log.event('proposal_validation_skipped', code=debug_log.code(error.code))
            return row
        return self.profiles.repository.get(row['profile_version'])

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
        if any(f['metadata'].size > file_byte_limit(f['log_type']) for f in selected) or sum(f['metadata'].size for f in selected) > TOTAL_BYTES:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '표본은 Alarm 파일당 16 MiB, Sequence·Submodule 파일당 4 MiB, 전체 32 MiB 이내로 선택하세요.',
                           details=[ErrorDetail(field='samples.files', reason='sample_read_budget')],
                           action='표본 파일 수를 줄여 다시 고르세요.')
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
                raise proposal_failure('AI_TIMEOUT', stage='preparing_input', kind=request.sample.log_type) from None
            except ProposalBudgetExceeded:
                raise proposal_failure('TOKEN_BUDGET_EXCEEDED', stage='preparing_input', kind=request.sample.log_type) from None
            except ProposalProviderFailure as error:
                raise proposal_failure(error.code, stage='preparing_input', kind=request.sample.log_type) from None
            except Exception as error:
                debug_log.exception('ai_proposal_tokens')
                raise proposal_failure('AI_INPUT_INVALID', stage='preparing_input', kind=request.sample.log_type, error=error) from None
            if count > INPUT_TOKENS:
                raise proposal_failure('TOKEN_BUDGET_EXCEEDED', stage='preparing_input', kind=request.sample.log_type)
            return count

        async def generated(request,count):
            nonlocal completed_kinds
            self._progress(body, 'generating', 30)
            try:
                raw = await self._invoke(self.provider.generate(request.model_copy(deep=True), max_output_tokens=OUTPUT_TOKENS), deadline)
            except TimeoutError:
                raise proposal_failure('AI_TIMEOUT', stage='generating', kind=request.sample.log_type) from None
            except ProposalBudgetExceeded:
                raise proposal_failure('TOKEN_BUDGET_EXCEEDED', stage='generating', kind=request.sample.log_type) from None
            except ProposalProviderFailure as error:
                raise proposal_failure(error.code, stage='generating', kind=request.sample.log_type, http_status=error.http_status) from None
            except InvalidProposalResponse as error:
                raise ApiError(422, 'UNSUPPORTED_PROFILE', 'AI 후보의 구조·규칙·버전 또는 사용량을 확인하세요.',
                               details=public_diagnostics(error, request, body)) from None
            except ApiError as error:
                # -609: the provider's rule-check runner timed out, was busy or crashed; say that in our words.
                # Any other ApiError from the provider stays an unexpected failure (its text is never passed on).
                local = worker_error(error.code, CHECK_WORKER)
                if local is not None:
                    raise local from None
                debug_log.exception('ai_proposal')
                raise proposal_failure('AI_UNAVAILABLE', stage='generating', kind=request.sample.log_type, error=error) from None
            except Exception as error:
                debug_log.exception('ai_proposal')
                raise proposal_failure('AI_UNAVAILABLE', stage='generating', kind=request.sample.log_type, error=error) from None
            try:
                profile, output = checked_candidate(raw, request, count)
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
        kinds=[sample.log_type for sample in samples]  # -572: Alarm may be absent
        updated_outputs=dict(zip(kinds,outputs))
        updated_counts=dict(zip(kinds,counts))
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
                revised,output=checked_repair(raw,request)
            except TimeoutError:
                raise proposal_failure('AI_TIMEOUT', stage='repairing_full_trial', kind=kind) from None
            except ProposalBudgetExceeded:
                raise proposal_failure('TOKEN_BUDGET_EXCEEDED', stage='repairing_full_trial', kind=kind) from None
            except ProposalProviderFailure as error:
                raise proposal_failure(error.code, stage='repairing_full_trial', kind=kind, http_status=error.http_status) from None
            except InvalidProposalResponse as error:
                raise ApiError(422,'UNSUPPORTED_PROFILE','실패 규칙만 수정해도 표본 검증을 통과하지 못했습니다.',
                    details=public_diagnostics(error,request,body)) from None
            except (ValueError,TypeError):
                raise ApiError(422,'UNSUPPORTED_PROFILE','규칙 수정 결과의 구조를 확인할 수 없습니다.',
                    details=[ErrorDetail(field='generation.stage',reason='schema')]) from None
            except ApiError as error:
                local = worker_error(error.code, CHECK_WORKER)  # -609: as in generated()
                if local is not None:
                    raise local from None
                debug_log.exception('ai_proposal_repair')
                raise proposal_failure('AI_UNAVAILABLE', stage='repairing_full_trial', kind=kind, error=error) from None
            except Exception as error:
                debug_log.exception('ai_proposal_repair')
                raise proposal_failure('AI_UNAVAILABLE', stage='repairing_full_trial', kind=kind, error=error) from None
            profiles[kind]=revised
            updated_outputs[kind]=output
            updated_counts[kind]=output.attempts[0].counted_input_tokens
        merged=previous.model_copy(update={'log_types':[profiles[kind].log_types[0] for kind in kinds]})
        return merged,[updated_outputs[kind] for kind in kinds],[updated_counts[kind] for kind in kinds]

    async def propose(self, body):
        if self.closed or self.active or self.provider_tasks:
            raise ApiError(503, 'BUSY', '프로파일 제안이 진행 중입니다.', retryable=True)
        if self.provider is None:
            raise proposal_failure('AI_UNAVAILABLE', stage='initializing')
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
                sampled = await self.sampler.run(payload,worker=WORKER)
                # -609: these happen before any AI call; say so instead of a path or candidate problem
                if sampled.get('error') == 'budget':
                    raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '선택한 표본 파일이 읽기 한도(파일 크기·전체 용량, 파일 하나 10만 줄, 한 줄 128KiB)를 넘었습니다.',
                                   details=budget_details('sample_read_budget'), retryable=True,
                                   action='줄 수가 아주 많거나 한 줄이 비정상적으로 긴 파일(비정상 종료로 깨진 파일 등)을 표본에서 빼고 다시 생성하세요.')
                if sampled.get('error') == 'empty' and sampled.get('kind') in ('sequence', 'submodule'):
                    raise ApiError(422, 'UNSUPPORTED_PROFILE', f'선택한 {sampled["kind"]} 표본 파일에 읽을 줄이 없습니다(빈 파일).',
                                   details=[ErrorDetail(field='generation.stage', reason='reading_samples'),
                                            ErrorDetail(field='generation.log_type', reason=sampled['kind'])])
                if sampled.get('error') == 'invalid':
                    raise ApiError(422, 'UNSUPPORTED_PROFILE', '표본 파일을 읽는 중 오류가 났습니다.',
                                   details=[ErrorDetail(field='generation.stage', reason='reading_samples')])
                data = self._result(sampled)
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
                        exclude={'profile_json','reasons'}) for kind,output in zip([s.log_type for s in samples],outputs)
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
                                       details=[ErrorDetail(field='generation.stage', reason='sample'),
                                                *summary_details(dict(total=sum(item.total for item in report.log_types),
                                                    passed=sum(item.passed for item in report.log_types),repairs=attempt))])
                    self._progress(body, 'full_trial', 89 + attempt, repair_attempt=attempt)
                    whole = await self.profiles._scan(profile,before['selection'],full=True)
                    if whole['tag'] != before['tag']:
                        changed()
                    trial = await self.profiles.runner.run_full(whole['jobs'],profile,before['aliases'])
                    self.trial_attempts.append(trial_diagnostic(trial,attempt))
                    # -604: whole-period counts for the one-line failure diagnostic (not for file-level failures: those lines were never read)
                    counted = summary_details(dict(total=trial.lines,
                        passed=trial.lines - trial.unparsed_lines - trial.partial_lines,
                        unparsed=trial.unparsed_lines, partial=trial.partial_lines, repairs=attempt))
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
                                       details=[ErrorDetail(field='generation.stage', reason='full_trial'), *counted])
                    repair_count = attempt + 1
                    self._progress(body, 'repairing_full_trial', 89 + repair_count,
                                   repair_attempt=repair_count, completed_kinds=0)
                    samples = repair_trial_samples(samples, trial, whole['jobs'])
                    affected=affected_trial_kinds(trial,whole['jobs'])
                    if not affected:
                        raise ApiError(422,'UNSUPPORTED_PROFILE','전체 시험 파싱의 실패 원문을 수정 범위에 연결하지 못했습니다.',
                            details=[ErrorDetail(field='generation.stage',reason='full_trial'), *counted])
                    feedback = trial_feedback(trial)
                    candidate_body = body.model_copy(update={'instructions':(body.instructions+'\n'+feedback)[-3000:]})
                if choice.finish() is not None:
                    profile,outputs,counts,report,trial,whole_signature = choice.payload
                    checked_scope = await self.profiles._scan(profile,before['selection'],full=True)
                    if checked_scope['tag'] != before['tag'] or checked_scope['signature'] != whole_signature:
                        changed()
                    whole = checked_scope  # the scan the stored candidate's trial ran on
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
                    'counted_input_tokens':dict(zip([s.log_type for s in samples],counts)), 'seed':0,'validation_max_lines':200,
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
            row = await self._store_trial(row,profile,whole,trial)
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
