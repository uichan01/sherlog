"""Whole-selection profile trial. Return compact evidence, never the raw day of logs."""
from collections import Counter, defaultdict
from pathlib import PurePosixPath
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from analysis.ordering import segments, stream_file
from analysis.pairing import pair_runs
from parsing.engine import match_file, parse_file
from parsing.models import EventType, ParseStatus
from parsing.runner import run_jobs

BOUNDARIES = {EventType.PROCESS_RUN, EventType.PROCESS_END, EventType.FUNCTION_RUN,
              EventType.FUNCTION_END, EventType.SUBFUNCTION_START, EventType.SUBFUNCTION_END}


class FullTrial(BaseModel):
    model_config = ConfigDict(extra='forbid')
    files: int = Field(ge=0)
    checked_files: int = Field(ge=0)
    lines: int = Field(ge=0)
    unparsed_lines: int = Field(ge=0)
    partial_lines: int = Field(ge=0)
    failed_files: dict[str, str]
    pair_statuses: dict[str, int]
    missing_metadata: dict[str, int]
    file_captures: dict[str, int]
    examples: dict[str, list[str]]
    can_approve: bool


def _trial_file(path, log_file, log_profile, profile_version, pm, pm_aliases):
    events, _ = parse_file(path, source_root=log_file.source_root, source_file=log_file.source_file,
                           log_profile=log_profile, profile_version=profile_version, pm=pm,
                           pm_aliases=pm_aliases)
    missing = Counter()
    examples = defaultdict(list)
    for event in events:
        if event.parse_status in (ParseStatus.UNPARSED, ParseStatus.PARTIAL):
            label = event.parse_status.value
            if len(examples[label]) < 5:
                examples[label].append(event.event_id)
        if event.event_type != EventType.PROCESS_RUN:
            continue
        fields = ('recipe', 'wafer', 'lot', 'slot') if event.process_type and event.process_type.value == 'PROC' else ('recipe',)
        for field in fields:
            if not event.attrs.get(field):
                missing[field] += 1
                if len(examples[field]) < 5:
                    examples[field].append(event.event_id)
    return {
        'lines': len(events),
        'unparsed': sum(e.parse_status == ParseStatus.UNPARSED for e in events),
        'partial': sum(e.parse_status == ParseStatus.PARTIAL for e in events),
        'missing': dict(missing), 'examples': dict(examples),
        'boundaries': [e for e in events if e.event_type in BOUNDARIES],
    }


def trial_parse(jobs, profile, *, pm_aliases=None, workers=2, timeout_s=60, cancel_event=None, mp_context=None):
    """Parse every selected file and pair boundary events across contiguous files."""
    jobs = list(jobs)
    by_type = {item.log_type: item for item in profile.log_types}
    items = [(job, dict(path=job.path, log_file=job.log_file,
                        log_profile=by_type[job.log_file.log_type], profile_version=profile.version_id,
                        pm=job.pm, pm_aliases=pm_aliases))
             for job in jobs if job.log_file.log_type in by_type]
    failed = {job.log_file.source_file: 'unknown_log_type' for job in jobs if job.log_file.log_type not in by_type}
    counts = Counter()
    missing = Counter()
    examples = defaultdict(list)
    boundaries = {}
    file_captures = Counter()
    for job in jobs:
        kind = job.log_file.log_type
        if kind not in by_type or kind == 'alarm':
            continue
        groups = match_file(by_type[kind], PurePosixPath(job.log_file.source_file).name) or {}
        file_captures['hour_present' if groups.get('hour') is not None else 'hour_absent'] += 1
        if kind == 'submodule':
            file_captures['submodule_present' if groups.get('submodule') else 'submodule_absent'] += 1
    for job, value, error in run_jobs(items, _trial_file, workers=workers, timeout_s=timeout_s,
                                      cancel_event=cancel_event, mp_context=mp_context):
        key = job.log_file.source_file
        if error or value is None:
            failed[key] = error or 'trial_failed'
            continue
        counts['checked'] += 1
        counts['lines'] += value['lines']
        counts['unparsed'] += value['unparsed']
        counts['partial'] += value['partial']
        missing.update(value['missing'])
        for field, ids in value['examples'].items():
            examples[field].extend(ids[:max(0, 5-len(examples[field]))])
        boundaries[key] = value['boundaries']
    pair_statuses = Counter()
    stream_files = [stream_file(job.log_file.source_file, job.log_file, profile) for job in jobs
                    if job.log_file.source_file in boundaries and job.log_file.log_type != 'alarm']
    for segment in segments(stream_files):
        events = [event for file in segment for event in boundaries[file.file_id]]
        for pair in pair_runs(events, complete=False):
            label = 'leading_orphan_end' if pair.status == 'orphan_end' and pair.leading else pair.status
            pair_statuses[label] += 1
            if label not in ('paired',) and len(examples[label]) < 5:
                examples[label].append((pair.run or pair.end).event_id)
    return FullTrial(files=len(jobs), checked_files=counts['checked'], lines=counts['lines'],
                     unparsed_lines=counts['unparsed'], partial_lines=counts['partial'],
                     failed_files=failed, pair_statuses=dict(pair_statuses),
                     missing_metadata=dict(missing), file_captures=dict(file_captures), examples=dict(examples),
                     can_approve=not failed and counts['checked'] == len(jobs) and counts['unparsed'] == 0
                     and counts['partial'] == 0 and not missing)
