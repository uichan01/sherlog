"""Whole-selection profile trial. Return compact evidence, never the raw day of logs."""
from __future__ import annotations
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import PurePosixPath
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from analysis.ordering import segments, stream_file
from analysis.pairing import pair_runs
from parsing.engine import match_file, parse_file
from parsing.models import EventType, ParseStatus
from parsing.runner import run_jobs
from parsing.profile_quality import sufficient

BOUNDARIES = {EventType.PROCESS_RUN, EventType.PROCESS_END, EventType.FUNCTION_RUN,
              EventType.FUNCTION_END, EventType.SUBFUNCTION_START, EventType.SUBFUNCTION_END}


class TrialLines(BaseModel):
    """-579: one log type's share of the whole-period check, so a failure can name the kind."""
    model_config = ConfigDict(extra='forbid')
    lines: int = Field(ge=0)
    unparsed: int = Field(ge=0)
    partial: int = Field(ge=0)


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
    failure_event_ids: dict[str, list[str]] = Field(default_factory=dict)
    failure_ids_truncated: dict[str, int] = Field(default_factory=dict)
    failure_fingerprints: dict[str, str] = Field(default_factory=dict)
    kind_lines: dict[str, TrialLines] = Field(default_factory=dict)  # empty in checks saved before -579
    can_approve: bool


def _trial_file(path, log_file, log_profile, profile_version, pm, pm_aliases):
    events, _ = parse_file(path, source_root=log_file.source_root, source_file=log_file.source_file,
                           log_profile=log_profile, profile_version=profile_version, pm=pm,
                           pm_aliases=pm_aliases)
    missing = Counter()
    examples = defaultdict(list)
    failure_ids = defaultdict(list)
    truncated = Counter()
    fingerprints = defaultdict(hashlib.sha256)

    def failure(field, event_id):
        fingerprints[field].update(event_id.encode('utf-8')+b'\0')
        if len(failure_ids[field]) < 1000:
            failure_ids[field].append(event_id)
        else:
            truncated[field] += 1
    for event in events:
        if event.parse_status in (ParseStatus.UNPARSED, ParseStatus.PARTIAL):
            label = event.parse_status.value
            failure(label,event.event_id)
            if len(examples[label]) < 5:
                examples[label].append(event.event_id)
        if event.event_type != EventType.PROCESS_RUN:
            continue
        fields = ('recipe', 'wafer', 'lot', 'slot') if event.process_type and event.process_type.value == 'PROC' else ('recipe',)
        for field in fields:
            if not event.attrs.get(field):
                missing[field] += 1
                failure(field,event.event_id)
                if len(examples[field]) < 5:
                    examples[field].append(event.event_id)
    return {
        'lines': len(events),
        'unparsed': sum(e.parse_status == ParseStatus.UNPARSED for e in events),
        'partial': sum(e.parse_status == ParseStatus.PARTIAL for e in events),
        'missing': dict(missing), 'examples': dict(examples), 'failure_ids':dict(failure_ids),
        'truncated':dict(truncated),
        'fingerprints':{field:value.hexdigest() for field,value in fingerprints.items()},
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
    kinds = defaultdict(Counter)
    missing = Counter()
    examples = defaultdict(list)
    failure_ids = defaultdict(list)
    failure_ids_truncated = Counter()
    fingerprint_parts = defaultdict(list)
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
        kinds[job.log_file.log_type].update(lines=value['lines'], unparsed=value['unparsed'], partial=value['partial'])
        missing.update(value['missing'])
        for field, ids in value['examples'].items():
            examples[field].extend(ids[:max(0, 5-len(examples[field]))])
        for field, ids in value['failure_ids'].items():
            remaining=max(0, 1000-len(failure_ids[field]))
            failure_ids[field].extend(ids[:remaining])
            failure_ids_truncated[field]+=max(0,len(ids)-remaining)
        failure_ids_truncated.update(value['truncated'])
        for field, fingerprint in value['fingerprints'].items():
            fingerprint_parts[field].append((key,fingerprint))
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
                     kind_lines={kind: TrialLines(lines=c['lines'], unparsed=c['unparsed'], partial=c['partial'])
                                 for kind, c in kinds.items()},
                     missing_metadata=dict(missing), file_captures=dict(file_captures), examples=dict(examples),
                     failure_event_ids=dict(failure_ids),failure_ids_truncated=dict(failure_ids_truncated),
                     failure_fingerprints={field:hashlib.sha256(json.dumps(sorted(parts),
                         ensure_ascii=False).encode('utf-8')).hexdigest()
                         for field,parts in fingerprint_parts.items()},
                     can_approve=not failed and counts['checked'] == len(jobs) and not missing
                     and sufficient(counts['lines'], counts['lines']-counts['unparsed']-counts['partial'])
                     and (profile.source == 'llm' or not (counts['unparsed'] or counts['partial'])))
