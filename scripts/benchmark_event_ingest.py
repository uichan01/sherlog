"""Reproducible synthetic BE 1 ingestion costs; never open an existing result DB.

Run from repository root: python scripts/benchmark_event_ingest.py --output-dir .build/ingest-run
The measurement includes synthetic generation, not real DATA parsing/BE 2/AI.
"""
import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import platform
import sqlite3
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from api.event_ingest import BatchLimits
from api.job_service import JobContext, JobService
from api.profile_repository import ProfileRepository
from parsing.engine import IncrementalRead
from parsing.models import FileState, LogFile, ParseStats, ParsedEvent
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, FileResult
from storage import Database, DatabaseSettings, encode_json


async def measure(options):
    output = options.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    database = Database(DatabaseSettings(output, synchronous=options.synchronous)).open()
    try:
        value = ParsingProfile.model_validate_json((ROOT / 'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
        service = JobService(database, None, None)
        def seed(unit):
            ProfileRepository(database).insert(unit, value)
            unit.execute("INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at) VALUES ('synthetic',?,'Module1','20261006','queued',?,'2026-11-02T00:00:00Z')",
                         (value.version_id, encode_json({'mode': 'full', 'roots': {'Module1': {}}})))
        database.write(seed)
        await service.repository.start('synthetic')
        context = JobContext(service, 'synthetic', asyncio.Event())
        for number in range(options.files):
            await context.put_file(dict(file_id=str(number), source_root='Module1', source_file=f'20261006/sequence{number}.log',
                                        log_type='sequence', size_bytes=options.events_per_file*256, mtime=0,
                                        read_offset=0, line_count=0, state='pending', stats=None, error=None))

        async def source():
            for number in range(options.files):
                name = f'20261006/sequence{number}.log'
                count = options.events_per_file
                events = [ParsedEvent(event_id=f'Module1/{name}:{line}', source_root='Module1', source_file=name,
                                      line_no=line, byte_offset=(line-1)*256, pm='Module1', log_type='sequence',
                                      ts='2026-10-06T12:00:00.120000', event_type='info', parse_status='ok',
                                      message='Synthetic event ' + 'x'*120, profile_version=value.version_id)
                          for line in range(1, count+1)]
                log = LogFile(source_root='Module1', source_file=name, date='20261006', log_type='sequence', size=count*256, mtime=0)
                state = FileState(source_root='Module1', source_file=name, log_type='sequence', size=log.size,
                                  mtime=0, read_offset=log.size, line_count=count, profile_version=value.version_id)
                stats = ParseStats(source_root='Module1', source_file=name, ok=count, partial=0, unparsed=0, elapsed_ms=0)
                item = FileResult(FileJob(output / name, log), IncrementalRead(events, stats, state, False))
                yield item
                del item, events

        limits = BatchLimits(options.batch_rows, options.batch_bytes)
        if options.trace_memory:
            tracemalloc.start()
        start = time.perf_counter()
        metrics = await context.persist_files(source(), limits=limits)
        ingest_elapsed = time.perf_counter()-start
        peak = tracemalloc.get_traced_memory()[1] if options.trace_memory else None
        if options.trace_memory:
            tracemalloc.stop()
        start = time.perf_counter()
        count = 0
        max_page = 0
        for number in range(options.files):
            pages = context.event_batches(str(number), limits=limits)
            while True:
                page = next(pages, None)
                if page is None:
                    break
                count += len(page)
                max_page = max(max_page, len(page))
                del page
        if count != options.files*options.events_per_file:
            raise RuntimeError('Synthetic event count mismatch.')
        result = dict(kind='synthetic-be1-only', python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                      platform=platform.platform(), synchronous=options.synchronous, files=options.files,
                      events_per_file=options.events_per_file, limits=asdict(limits), trace_memory=options.trace_memory,
                      python_tracemalloc_peak_bytes=peak, ingest_seconds=ingest_elapsed,
                      projection_seconds=time.perf_counter()-start, projected_events=count, max_page_rows=max_page,
                      metrics=metrics, note='No real parsing, BE 2, AI, target PC, continuous RSS/temp peak or forced WAL checkpoint.')
        (output / 'measurement.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        database.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True, help='New directory; existing paths are refused.')
    parser.add_argument('--files', type=int, default=20)
    parser.add_argument('--events-per-file', type=int, default=1000)
    parser.add_argument('--batch-rows', type=int, default=5000)
    parser.add_argument('--batch-bytes', type=int, default=4*1024*1024)
    parser.add_argument('--synchronous', choices=('FULL', 'NORMAL'), default='FULL')
    parser.add_argument('--trace-memory', action='store_true', help='Python allocations only; adds timing overhead.')
    options = parser.parse_args()
    if options.files < 1 or options.events_per_file < 1:
        parser.error('files and events-per-file must be positive.')
    asyncio.run(measure(options))


if __name__ == '__main__':
    main()
