import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import threading

from api.catalog_paging import CatalogPaging, digest, stale
from api.catalog_service import DEFAULT_PROFILE, date_value
from api.errors import ApiError
from api.models import ErrorDetail
from api.profile_models import ProfileValidation, ProfileSummaryPage
from api.profile_repository import BUILTIN_NAME, BUILTIN_NOTE, BUILTIN_SQL, ProfileRepository, load_profile, precondition, public_record, record_tag, row_for, rules_digest
from api.profile_runner import ProfileRunner
from api.settings_service import find_module, module_scope
from parsing import debug_log
from parsing.catalog import quick_check_files, root_dir
from parsing.models import LogFile
from parsing.profile import ParsingProfile
from parsing.runner import FileJob
from parsing.profile_quality import report_acceptable
from storage import encode_json

PROBE = Path(__file__).with_name('profile_probe_worker.py')


def revalidation():
    raise ApiError(409, 'REVALIDATION_REQUIRED', '규칙·설정·표본 또는 검증 범위가 변경되었습니다. 다시 검증하세요.')


def eligible(report, allow_alarm):
    kinds = {item.log_type:item for item in report.log_types}
    required = all(name in kinds and kinds[name].verdict != 'none' for name in ('sequence','submodule'))
    alarm = kinds.get('alarm')
    unavailable = alarm is None or alarm.verdict == 'none' or bool(alarm.failed_files)
    return report.can_proceed and required and (not unavailable or allow_alarm)


class ProfileService:
    def __init__(self, database, settings, catalog):
        self.database = database
        self.settings = settings
        self.catalog = catalog
        self.repository = ProfileRepository(database)
        self.runner = ProfileRunner()
        self.paging = CatalogPaging()
        self.tasks = set()
        self.closed = False
        self.validating = False
        self.list_guard = threading.RLock()

    def initialize(self):
        """-310/-348: the built-in rules (dummy_etch.json, approved) are always there as '기본', so the app works without AI.
        A raised JSON version adds a new '기본-vN'; older ones stay because past analyses and baselines refer to them.
        An existing row with that version is never rewritten (it may even be the user's own '기본-vN')."""
        def seed(unit):
            rules = ParsingProfile.model_validate_json(DEFAULT_PROFILE.read_text(encoding='utf-8'))
            builtin = rules.model_copy(update={'name': BUILTIN_NAME, 'description': BUILTIN_NOTE.format(version=rules.version)})
            if not unit.scalar('SELECT count(*) FROM parsing_profile WHERE profile_version=?', (builtin.version_id,)):
                self.repository.insert(unit, builtin)
        self.database.write(seed)

    def get(self, version):
        row = self.repository.get(version)
        return public_record(row), record_tag(row)

    def listing(self, status, limit, cursor):
        with self.list_guard:
            return self._listing(status,limit,cursor)

    def _listing(self, status, limit, cursor):
        binding = digest({'endpoint':'profiles','status':status,'limit':limit})
        snapshot = None
        offset = 0
        if cursor is not None:
            sid, offset, snapshot = self.paging.resolve(cursor,binding,limit)
        items = self.repository.summaries(status)
        signature = digest(items)
        if snapshot is not None:
            if snapshot.signature != signature:
                stale()
        else:
            sid = self.paging.create(binding,'profiles',signature,items)
        values, page = self.paging.page(sid,offset,limit)
        return ProfileSummaryPage(items=values,page=page)

    @asynccontextmanager
    async def operation(self):
        if self.closed:
            raise ApiError(503,'NOT_READY','프로파일 서비스가 종료 중입니다.',retryable=True)
        task = asyncio.current_task();self.tasks.add(task)
        try:
            yield
        finally:
            self.tasks.discard(task)

    def _selection(self, selection):
        date_value(selection.target_date)
        settings, tag = self.settings.get()
        module = find_module(settings,selection.module_id)
        roots, aliases = module_scope(settings,module)
        return selection, module, settings, tag, roots, aliases

    async def _scan(self, profile, selection, *, full=False):
        selection, module, settings, tag, roots, aliases = self._selection(selection)
        catalogs = {}
        available = []
        warnings = []
        for key, root in roots.items():
            try:
                result = await self.catalog.runner.run({'operation':'files','template':root['path_template'],
                    'pm':key,'target_date':selection.target_date,'profile':profile.model_dump(mode='json')},
                    timeout=30)  # -510: 표본 검증은 화면이 70초까지 기다린다. 공유 경로 여유
                if key == 'alarm' and result.get('error'):
                    catalogs[key] = {'error':result['error']};warnings.append('ALARM_ROOT_UNAVAILABLE');continue
                try:
                    data = self.catalog._result(result)
                except ApiError as error:
                    if error.code == 'CURSOR_STALE':
                        revalidation()
                    raise
            except ApiError as error:
                if key != 'alarm' or error.code not in {'ROOT_UNAVAILABLE','QUERY_BUDGET_EXCEEDED'}:
                    raise
                catalogs[key] = {'error':error.code};warnings.append('ALARM_ROOT_UNAVAILABLE');continue
            catalogs[key] = data
            for item in data['items']:
                file = LogFile.model_validate(item)
                if key == 'alarm' and file.log_type not in (None,'alarm'):
                    warnings.append('ALARM_ROOT_OTHER_TYPES');continue
                if key != 'alarm' and file.log_type == 'alarm':
                    continue  # -578: 알람은 알람 경로에서만 읽는다(분석 read_window와 같은 기준). 없으면 알람 미관측 → 제외 동의
                available.append(file)
        # 종류·파일 이름 묶음마다 대표 파일 하나(DATA). 종류마다 첫 파일만 고르면 Submodule 함수 줄을 못 본다(-257)
        chosen = available if full else quick_check_files(available)
        sample_files = quick_check_files(available)
        jobs = [FileJob(root_dir(roots[file.source_root]['path_template']) / file.source_file,file,
                        pm=None if file.log_type == 'alarm' else module.pm) for file in chosen
                if not (full and file.log_type is None and not file.source_file.lower().endswith('.log'))]
        sample_jobs = [FileJob(root_dir(roots[file.source_root]['path_template']) / file.source_file,file,
                        pm=None if file.log_type == 'alarm' else module.pm) for file in sample_files]
        probe_files = [{'path':str(job.path),'base':str(root_dir(roots[job.log_file.source_root]['path_template']))}
                       for job in jobs if job.log_file.log_type is not None]
        try:
            proof = self.catalog._result(await self.catalog.runner.run({'files':probe_files},worker=PROBE,timeout=30))
        except ApiError as error:
            if error.code == 'CURSOR_STALE':
                revalidation()
            raise
        signature = digest({'catalogs':catalogs,'access':proof})
        return {'selection':selection,'settings':settings,'tag':tag,'roots':roots,'aliases':aliases,'jobs':jobs,'sample_jobs':sample_jobs,
                'files':chosen,'signature':signature,'warnings':warnings}

    async def _finish(self, callback):
        work = asyncio.create_task(asyncio.to_thread(callback))
        try:
            return await asyncio.shield(work)
        except asyncio.CancelledError:
            # Accepted atomic commits must finish before lifespan releases the DB.
            await asyncio.gather(work,return_exceptions=True)
            raise

    async def validate(self, version, body, expected):
        async with self.operation():
            if self.validating:
                raise ApiError(503,'BUSY','프로파일 검증이 진행 중입니다.',retryable=True)
            self.validating = True
            try:
                row = self.repository.get(version);precondition(row,expected);profile = load_profile(row)
                before = await self._scan(profile,body.selection,full=body.full)
                report = await self.runner.run(before['sample_jobs'],profile,before['aliases'])
                full_trial = await self.runner.run_full(before['jobs'],profile,before['aliases']) if body.full else None
                after = await self._scan(profile,body.selection,full=body.full)
                if (before['tag'],before['signature']) != (after['tag'],after['signature']):
                    revalidation()
                validation,saved = self.validation_record(profile,before,report,full_trial,body.allow_alarm_unavailable,body.full)
                tag = await self._finish(self.validation_commit(version,expected,profile,before,saved,report,full_trial,
                                                                body.allow_alarm_unavailable))
                return validation, tag
            finally:
                self.validating = False

    def validation_record(self, profile, before, report, full_trial, allow_alarm_unavailable, full):
        """The saved validation and its approval stamp for one scan, sample check and optional full trial.
        -611: a proposal stores the same from the trial it already ran, so the screen does not run it again."""
        warnings = list(before['warnings'])
        kinds = {item.log_type:item for item in report.log_types}
        if any(name not in kinds for name in ('sequence','submodule')):
            warnings.append('REQUIRED_LOG_TYPE_MISSING')
        if report.unknown_files:
            warnings.append('UNKNOWN_FILES')
        if any(item.verdict=='partial' for item in report.log_types):
            warnings.append('PARTIAL_PARSE_COVERAGE')
        if full_trial is not None:
            if full_trial.unparsed_lines or full_trial.partial_lines or full_trial.failed_files:
                warnings.append('FULL_PARSE_FAILURE')
            if full_trial.missing_metadata:
                warnings.append('FULL_METADATA_MISSING')
            if full_trial.can_approve and (full_trial.unparsed_lines or full_trial.partial_lines):
                warnings.append('PARTIAL_PROFILE_ACCEPTED')
            if any(name not in ('paired', 'range_cut', 'leading_orphan_end') and count
                   for name, count in full_trial.pair_statuses.items()):
                warnings.append('FULL_EXECUTION_PAIR_REVIEW')
        if 'alarm' not in kinds or kinds['alarm'].verdict == 'none' or kinds['alarm'].failed_files:
            warnings.append('ALARM_UNAVAILABLE_ACCEPTED' if allow_alarm_unavailable else 'ALARM_UNAVAILABLE_NOT_ACCEPTED')
        debug_log.event('profile_validation', full=full, profile_source=profile.source, warnings=sorted(set(warnings)),
            found=dict(Counter(debug_log.code(file.log_type or 'unknown') for file in before['files'])),
            unknown_files=len(report.unknown_files), ambiguous_files=len(report.ambiguous_files),
            kinds=[dict(log_type=debug_log.code(item.log_type), files=item.files, total=item.total, passed=item.passed,
                        verdict=item.verdict, continued=item.continued,
                        failed=dict(Counter(debug_log.code(reason.split(':')[0]) for reason in item.failed_files.values())),
                        unmatched={debug_log.code(reason): count for reason, count in item.unmatched.items()})
                   for item in report.log_types],
            full_trial=None if full_trial is None else dict(files=full_trial.files, lines=full_trial.lines,
                unparsed=full_trial.unparsed_lines, partial=full_trial.partial_lines,
                failed_files=len(full_trial.failed_files), missing_metadata=sum(full_trial.missing_metadata.values()),
                can_approve=full_trial.can_approve))
        validation = ProfileValidation(report=report,selection=before['selection'],
            checked_at=datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),warnings=sorted(set(warnings)),
            roots=before['roots'],files=before['files'],allow_alarm_unavailable=allow_alarm_unavailable,
            full_trial=full_trial)
        saved = validation.model_dump(mode='json')
        saved['_approval'] = {'format':2 if full else 1,'rules':rules_digest(profile),'settings':before['tag'],
                              'signature':before['signature'],'max_lines':200}
        return validation, saved

    def validation_commit(self, version, expected, profile, before, saved, report, full_trial, allow_alarm_unavailable):
        """The write of a validation_record; refused when the settings or the row changed since `before`/`expected`."""
        def commit():
            with self.settings.guard:
                if self.settings.get()[1] != before['tag']:
                    revalidation()
                def save(unit):
                    current = row_for(unit,version);precondition(current,expected)
                    if load_profile(current).status != 'approved':
                        ready = (eligible(report,allow_alarm_unavailable)
                            and (profile.source != 'llm' or report_acceptable(report,allow_alarm=allow_alarm_unavailable))
                            and (full_trial is None or full_trial.can_approve))
                        changed = profile.model_copy(update={'status':'validated' if ready else 'draft'})
                        unit.execute('UPDATE parsing_profile SET profile_json=?,validation_json=? WHERE profile_version=?',
                            (encode_json(changed.model_dump(mode='json')),encode_json(saved),version))
                    return record_tag(row_for(unit,version))
                return self.database.write(save)
        return commit

    async def approve(self, version, expected):
        async with self.operation():
            row = self.repository.get(version);precondition(row,expected);profile = load_profile(row)
            if profile.status == 'approved':
                return public_record(row),record_tag(row)
            validation = public_record(row).validation
            saved = json.loads(row['validation_json']);stamp = saved.get('_approval',{})
            required_format = 2 if profile.source == 'llm' else stamp.get('format')
            if (profile.status != 'validated' or validation is None or stamp.get('format') != required_format
                    or stamp.get('max_lines') != 200 or stamp.get('rules') != rules_digest(profile)
                    or not eligible(validation.report,validation.allow_alarm_unavailable)
                    or (profile.source == 'llm' and not report_acceptable(validation.report,
                        allow_alarm=validation.allow_alarm_unavailable))
                    or (profile.source == 'llm' and not (validation.full_trial and validation.full_trial.can_approve))):
                revalidation()
            try:
                scan = await self._scan(profile,validation.selection,full=stamp['format']==2)
            except ApiError as error:
                if error.code not in ('SOURCE_CHANGED', 'CURSOR_STALE'):
                    raise  # -609: a missing path, denied access or timeout is not a change; revalidating would not help
                revalidation()
            if scan['tag'] != stamp.get('settings') or scan['signature'] != stamp.get('signature'):
                revalidation()
            def commit():
                with self.settings.guard:
                    if self.settings.get()[1] != stamp['settings']:
                        revalidation()
                    def save(unit):
                        current = row_for(unit,version);precondition(current,expected)
                        changed = load_profile(current).model_copy(update={'status':'approved'})
                        unit.execute('UPDATE parsing_profile SET profile_json=? WHERE profile_version=?',
                                     (encode_json(changed.model_dump(mode='json')),version))
                        return row_for(unit,version)
                    return self.database.write(save)
            approved = await self._finish(commit)
            return public_record(approved),record_tag(approved)

    async def delete(self, version, expected):
        """-349: remove one profile row; its validation and generation data live in that row and go with it.
        Refused while anything still points at it: an analysis, a normal baseline, a module's default, or the app's latest
        built-in. The settings guard stops a settings save from naming it as a default meanwhile; the DB foreign keys
        (ON DELETE RESTRICT) are the last stop for analyses and baselines."""
        async with self.operation():
            def commit():
                with self.settings.guard:
                    settings, _ = self.settings.get()
                    modules = [f'{module.equipment_id}/{module.pm}' for module in settings.modules if module.default_profile_version == version]
                    def remove(unit):
                        precondition(row_for(unit, version), expected)
                        jobs = unit.scalar('SELECT count(*) FROM analysis_job WHERE profile_version=?', (version,))
                        baselines = unit.scalar('SELECT count(*) FROM normal_baseline WHERE profile_version=?', (version,))
                        latest = unit.scalar('SELECT profile_version FROM parsing_profile WHERE ' + BUILTIN_SQL +
                                             " ORDER BY json_extract(profile_json,'$.version') DESC LIMIT 1")
                        reasons = (('analysis_job', jobs and f'이 프로파일로 접수한 분석이 {jobs}건 있습니다.'),
                                   ('normal_baseline', baselines and f'이 프로파일로 만든 정상 기준이 {baselines}개 있습니다.'),
                                   ('modules', modules and f'모듈 {len(modules)}개의 기본 프로파일입니다: ' + ', '.join(modules)),
                                   ('builtin', latest == version and '앱 기본 프로파일의 최신 버전입니다.'))
                        details = [ErrorDetail(field=field, reason=reason) for field, reason in reasons if reason]
                        if details:
                            raise ApiError(409, 'PROFILE_IN_USE', '사용 중인 프로파일은 삭제할 수 없습니다.', details=details)
                        unit.execute('DELETE FROM parsing_profile WHERE profile_version=?', (version,))
                    self.database.write(remove)
            await self._finish(commit)

    async def close(self):
        self.closed = True;self.runner.closed = True
        tasks = tuple(task for task in self.tasks if task is not asyncio.current_task())
        for task in tasks:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        with self.list_guard:
            self.paging.close()
