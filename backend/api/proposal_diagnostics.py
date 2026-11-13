"""Reviewed failure codes only; no raw prompts, model replies or credentials."""
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from api.models import ErrorDetail
from storage.errors import StorageError
from storage.ownership import ensure_single_file, local_directory

PROBLEMS = frozenset({
    'file_pattern_mismatch', 'missing_or_wrong_file_capture:submodule',
    'file_pattern_matches_other_log_type', 'ambiguous_file_submodule',
    'missing_process_file_pattern', 'missing_process_type_map', 'header_mismatch',
    'ts_format_mismatch', 'ts_truncated', 'bad_format:ts', 'empty_message',
    'no_rule_matched', 'missing_capture:module', 'missing_or_wrong_capture:submodule',
    'wrong_role:function_boundary', 'wrong_capture:function', 'wrong_file_owner:submodule',
    'consumed_without_capture:alarm_payload', 'identifier_probe:module',
})
STAGES = frozenset({'settings', 'rules', 'sample', 'schema', 'call_limit'})


def public_diagnostics(error, request, body):
    details = [ErrorDetail(field='generation.stage', reason=error.stage if error.stage in STAGES else 'schema'),
               ErrorDetail(field='generation.log_type', reason=request.sample.log_type)]
    if error.reason in {'response_truncated', 'response_refused', 'response_envelope_invalid', 'response_too_large'}:
        details.append(ErrorDetail(field='ai.validation', reason=error.reason))
    sources = {row.source_file for row in request.sample.block + request.sample.lines}
    seen = set()
    for issue in error.issues[:24]:
        source = issue.get('source_file')
        index = next((i for i, f in enumerate(body.samples.files)
                      if f.source_file == source and f.log_type == request.sample.log_type), None)
        if source not in sources or index is None:
            continue
        for problem in issue.get('problems', []):
            if problem not in PROBLEMS or (index, problem) in seen:
                continue
            seen.add((index, problem))
            details.append(ErrorDetail(field=f'samples.files.{index}', reason=problem))
            if len(details) >= 10:
                return details
    return details


def record_failure(directory, request_id, error, *, trial_attempts=()):
    """Bounded local diagnostics keyed by the public request ID, best effort."""
    if not re.fullmatch(r'[0-9a-f]{32}', request_id):
        return
    try:
        directory = Path(directory)
        folder = local_directory(directory / 'profile-failures')
        if folder != directory.resolve() / 'profile-failures':
            return
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (request_id + '.json')
        ensure_single_file(target)
        record = dict(request_id=request_id, recorded_at=datetime.now(timezone.utc).isoformat(),
                      code=error.code, details=[d.model_dump() for d in error.details],
                      full_trial_attempts=list(trial_attempts)[:6])
        # Public reviewed messages/details only. Never store body/sample/model text.
        target.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        files = sorted((p for p in folder.glob('*.json') if re.fullmatch(r'[0-9a-f]{32}\.json', p.name)),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for stale in files[100:]:
            ensure_single_file(stale)
            stale.unlink()
    except (OSError, ValueError, StorageError):
        logging.getLogger('sherlog.profile_proposal').warning('Profile diagnostic persistence unavailable')
