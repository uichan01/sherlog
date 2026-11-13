"""BE 1 file stages for -84; no BE 2 DTO, calculation or terminal-success claim.

Only file metadata is retained here. DATA FileResults flow through EventIngest
one at a time. The later -180 adapter owns analysis order and final validation.
"""
import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import json
import os
import re
import time
from uuid import NAMESPACE_URL, uuid5

from api.catalog_runner import CatalogRunner
from api.errors import ApiError
from api.event_ingest import BatchLimits, IngestMetrics, data_results
from api.job_repository import file_record, job_row
from api.profile_repository import load_profile, row_for
from parsing.catalog import root_dir
from parsing.models import LogFile, TS_PATTERN
from parsing.runner import DEFAULT_WORKERS, FileJob


def parse_workers(running_jobs, cpus=None):
    """-552: DATA's default (up to 4) alone; concurrent analyses split the CPUs, at least 1 each."""
    return max(1, min(DEFAULT_WORKERS, (cpus or os.cpu_count() or 1) // max(1, running_jobs)))


@dataclass(frozen=True)
class FileStageResult:
    file_ids: tuple[str, ...]  # parsed files only
    reused_files: int
    failed_files: int
    unknown_files: tuple[tuple[str, str], ...]
    alarm_files_ready: bool | None
    catalog_seconds: float
    metrics: dict


def invalid(code='INVALID_FILE_STAGE'):
    return ApiError(409, code, '파일 실행 단계와 입력 범위를 확인하세요.')


class FilePipeline:
    """An async-context-owned coordinator, using admission-time roots/profile.

    process_files() reads target/next-day process files once. read_window() uses
    DATA's inclusive local-time window selection for the remaining full inputs.
    Call seal_catalog() after all full windows have been supplied. Neither this
    stage nor returning FileStageResult calls JobContext.complete().
    """
    def __init__(self, context, *, limits=None, report_progress=False):
        self.context = context
        self.database = context.service.database
        self.limits = limits or BatchLimits()
        self.report_progress = report_progress
        self.runner = CatalogRunner(timeout=30, max_workers=1)  # -510: 화면이 기다리지 않는 분석 목록. 공유 경로 여유
        self.gate = asyncio.Lock()
        self.active = False
        self.sealed = False
        self.process_done = False
        self.failed = False
        self.unknown = set()
        self.log_files = {}  # file_id -> LogFile. Metadata only; the executor builds BE 2 streams from it
        self.catalog_seconds = 0

    async def _wait(self, operation):
        # Accept a factory: a rejected checkpoint must not leak an unawaited I/O.
        await self.context.checkpoint()
        work = asyncio.create_task(operation())
        signal = asyncio.create_task(self.context.cancellation.wait())
        try:
            done, _ = await asyncio.wait((work, signal), return_when=asyncio.FIRST_COMPLETED)
            if signal in done:
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
                await self.context.checkpoint()  # makes DB cancellation terminal
                # Shutdown signals can precede JobService's final interrupt unit.
                raise asyncio.CancelledError()
            value = await work
            await self.context.checkpoint()
            return value
        finally:
            signal.cancel()
            if not work.done():
                work.cancel()
            await asyncio.gather(work, signal, return_exceptions=True)

    def _load(self):
        with self.database.reader() as unit:
            row = job_row(unit, self.context.job_id)
            config = json.loads(row['config_json'])
            if row['status'] != 'parsing' or config.get('_lifecycle', {}).get('catalog_complete'):
                raise invalid()
            profile = load_profile(row_for(unit, row['profile_version']))
            if profile.status != 'approved':
                raise invalid('PROFILE_NOT_APPROVED')
            return config, profile, row['target_date']

    async def __aenter__(self):
        if self.active or self.runner.closed:
            raise invalid()
        service = self.context.service
        with service.guard:
            if self.context.job_id in service.file_stages:
                raise invalid('FILE_STAGE_IN_USE')
            service.file_stages[self.context.job_id] = self
        try:
            self.config, self.profile, self.target_date = await self._wait(lambda: asyncio.to_thread(self._load))
            self.target_day = datetime.strptime(self.target_date, '%Y%m%d').date()
            self.next_day = self.target_day + timedelta(days=1)
            self.active = True
            return self
        except BaseException:
            try:
                await self.runner.close()
            finally:
                self._release()
            raise

    def _release(self):
        service = self.context.service
        with service.guard:
            if service.file_stages.get(self.context.job_id) is self:
                service.file_stages.pop(self.context.job_id)

    async def __aexit__(self, *_):
        self.active = False
        try:
            await self.runner.close()
        finally:
            self._release()

    def _check(self):
        if not self.active or self.sealed or self.failed:
            raise invalid()

    async def _problem(self, code, *, source_root=None):
        self.failed = True
        await self.context.issue(code, '필수 파일 입력을 확보하지 못했습니다.', source_root=source_root)
        raise invalid(code)

    async def _catalog(self, source, *, date=None, start=None, end=None):
        root = self.config['roots'][source]
        payload = {'operation': 'files' if date else 'range', 'template': root['path_template'],
                   'profile': self.profile.model_dump(mode='json'), 'pm': source}
        payload.update({'target_date': date} if date else {'start': start, 'end': end})
        started = time.perf_counter()
        try:
            result = await self._wait(lambda: self.runner.run(payload))
            data = self.context.service.catalog._result(result)
            files = [LogFile.model_validate(item) for item in data['items']]
            if any(file.source_root != source for file in files):
                raise invalid('INVALID_CATALOG_RESULT')
            unknown = {(file.source_root, file.source_file) for file in files if file.log_type is None}
            if unknown - self.unknown:
                await self.context.issue('UNKNOWN_FILES', '종류를 확인하지 못한 파일이 있습니다.', source_root=source)
            self.unknown.update(unknown)
            return files
        except ApiError as error:
            # Reviewable codes only, never the filesystem/worker exception text.
            await self.context.issue(error.code, '파일 목록을 확인하지 못했습니다.', source_root=source)
            raise
        finally:
            self.catalog_seconds += time.perf_counter() - started

    async def _stage(self, name):
        with self.database.reader() as unit:
            progress = job_row(unit, self.context.job_id)['progress']
        await self.context.advance('parsing', name, progress)

    async def process_files(self):
        async with self.gate:
            self._check()
            await self._stage('catalog')
            source = self.config['pm']
            current = await self._catalog(source, date=self.target_date)
            if not any(file.is_process_file for file in current):
                await self._problem('NO_PROCESS_FILES', source_root=source)
            following = await self._catalog(source, date=self.next_day.strftime('%Y%m%d'))
            files = [file for file in current + following if file.is_process_file]
            await self._stage('parsing')
            report = await self._ingest(files, seal=self.config['mode'] == 'process_index', progress_range=(0,30))
            self.process_done = True
            return report

    def _window(self, start, end):
        if any(not isinstance(value, str) or re.fullmatch(TS_PATTERN, value) is None for value in (start, end)):
            raise invalid('INVALID_OBSERVATION_RANGE')
        try:
            first, last = datetime.fromisoformat(start), datetime.fromisoformat(end)
        except ValueError:
            raise invalid('INVALID_OBSERVATION_RANGE') from None
        # A job is one target date plus next-day boundary observation. The -180
        # adapter must explicitly extend this policy if longer runs are needed.
        if last < first or first.date() < self.target_day or last.date() > self.next_day:
            raise invalid('INVALID_OBSERVATION_RANGE')
        return first, last

    async def read_window(self, start, end):
        async with self.gate:
            self._check()
            if self.config['mode'] != 'full' or not self.process_done:
                raise invalid()
            first, last = self._window(start, end)
            dates = {first.strftime('%Y%m%d'), last.strftime('%Y%m%d')}
            await self._stage('catalog')
            files = []
            alarm_complete = None
            for source in self.config['roots']:
                try:
                    selected = await self._catalog(source, start=start, end=end)
                except ApiError:
                    if source != 'alarm' or not self.config.get('allow_alarm_unavailable'):
                        raise
                    selected = []
                if source != 'alarm':  # -578: PM 폴더의 알람 모양 파일은 쓰지 않는다. 알람은 알람 경로에서만(표본 검증과 같은 기준)
                    selected = [file for file in selected if file.log_type != 'alarm']
                files.extend(selected)
                if source == 'alarm':
                    alarm_complete = dates <= {file.date for file in selected}
            if alarm_complete is None:
                alarm_complete = False
            if not alarm_complete:
                if not self.config.get('allow_alarm_unavailable'):
                    await self._problem('ALARM_UNAVAILABLE', source_root='alarm')
                await self.context.issue('ALARM_UNAVAILABLE', '알람 파일 입력이 없어 미관측으로 남깁니다.', source_root='alarm')
            await self._stage('parsing')
            return await self._ingest(files, alarm_complete=alarm_complete, progress_range=(30,50))

    def _existing(self):
        with self.database.reader() as unit:
            return {(row['source_root'], row['source_file']): row for row in
                    unit.fetchall('SELECT * FROM log_file WHERE job_id=?', (self.context.job_id,))}

    async def _parsed_results(self, jobs, progress_range):
        """Report only files whose DATA result and event batches have committed.

        Weight by selected bytes, with at most one update per percentage point.
        The remaining full-window inputs have their own fixed progress interval,
        so discovering them cannot move the process-file progress backwards.
        """
        source=data_results(jobs,self.profile,workers=parse_workers(len(getattr(self.context.service,'tasks',())) or 1),
                            pm_aliases=self.config['pm_aliases'])
        start,end=progress_range
        total=sum(max(job.log_file.size,1) for job in jobs)
        completed=0;reported=start
        if self.report_progress:
            reported=max(start,self.context.service.repository.get(self.context.job_id).progress)
        try:
            async for result in source:
                weight=max(result.job.log_file.size,1)
                yield result
                del result
                completed+=weight
                progress=start+(end-start)*completed//total
                if self.report_progress and progress>reported:
                    await self.context.advance('parsing','parsing',progress)
                    reported=progress
        finally:
            await source.aclose()

    async def _ingest(self, candidates, *, seal=False, alarm_complete=None, progress_range=(0,30)):
        unique = {}
        for file in candidates:
            key = (file.source_root, file.source_file)
            if key in unique and unique[key] != file:
                await self._problem('SOURCE_CHANGED', source_root=file.source_root)
            unique[key] = file
        existing = self._existing()
        jobs, ids, reused, new = [], {}, 0, []
        # Validate all reused inputs before admitting any new file metadata.
        for key, file in sorted(unique.items()):
            record = existing.get(key)
            if record is not None:
                if (record['log_type'], record['size_bytes'], record['mtime']) != (file.log_type, file.size, file.mtime):
                    await self._problem('SOURCE_CHANGED', source_root=file.source_root)
                if file_record(record).state == 'pending':
                    await self._problem('FILE_ALREADY_INGESTING', source_root=file.source_root)
                ids[key] = record['file_id']
                reused += 1
        for key, file in sorted(unique.items()):
            if key in ids:
                continue
            # -512: 파일 ID는 이벤트 행과 시각 색인에 줄마다 들어간다. 앞 16자(64비트)면 한 작업의 파일 수천 개에서 겹치지 않고,
            # 겹치면 (job_id, file_id) 기본 키가 막아 그 작업이 실패한다
            file_id = uuid5(NAMESPACE_URL, '\0'.join((self.context.job_id, *key))).hex[:16]
            new.append(dict(file_id=file_id, source_root=file.source_root, source_file=file.source_file,
                            log_type=file.log_type, size_bytes=file.size, mtime=file.mtime,
                            read_offset=0, line_count=0, state='pending', stats=None, error=None))
            ids[key] = file_id
            template = self.config['roots'][file.source_root]['path_template']
            jobs.append(FileJob(root_dir(template) / file.source_file, file,
                                pm=None if file.source_root == 'alarm' else self.config['pm']))
        if new:  # -547: one writer transaction for the stage's new files, not one per file
            await self.context.put_files(new)
        self.log_files.update((ids[key], file) for key, file in unique.items())
        if seal:
            await self._seal()
        if jobs:
            metrics = await self._wait(lambda: self.context.persist_files(
                self._parsed_results(jobs,progress_range), limits=self.limits))
        else:
            empty = IngestMetrics()
            empty.sample(self.database)
            metrics = asdict(empty)
        saved = self._existing()
        failed = [key for key in unique if file_record(saved[key]).state != 'parsed']
        for source, path in failed:
            # -513: a file over the size cap is left out alone (FILE_TOO_LARGE on it, job has_issues); other failures stop the job
            oversize = file_record(saved[(source, path)]).error == 'FILE_TOO_LARGE'
            if unique[(source, path)].log_type is not None and not oversize and (source != 'alarm' or not self.config.get('allow_alarm_unavailable')):
                await self._problem('REQUIRED_FILE_FAILED', source_root=source)
            if source == 'alarm':
                alarm_complete = False
        # Only files with stored events: readers (process_window) cannot read a failed file (-513 lets one through)
        return FileStageResult(tuple(ids[key] for key in sorted(ids) if key not in failed), reused, len(failed),
                               tuple(sorted(self.unknown)), alarm_complete, self.catalog_seconds, metrics)

    async def _seal(self, *, start=None, end=None):
        await self.context.catalog_complete(start=start, end=end,
                                            unknown_files=sorted({path for _, path in self.unknown}))
        self.sealed = True

    async def seal_catalog(self, *, start=None, end=None):
        """Freeze file membership only, after all full windows. No BE 2 completion."""
        async with self.gate:
            self._check()
            if not self.process_done:
                raise invalid()
            if start is not None and end is not None:
                self._window(start, end)
            elif start is not None or end is not None:
                observed = start if start is not None else end
                self._window(observed, observed)
            if any(file_record(row).state == 'pending' for row in self._existing().values()):
                raise invalid('FILES_NOT_READY')
            await self._seal(start=start, end=end)
