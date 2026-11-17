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
# -604: problem codes folded into one letter each, so a failure fits one line a person can read out or type.
# N no rule, H header, R wrong role, W wrong/missing capture, T timestamp, I identifier probe, F file rule, M other
FAMILIES = (('N', {'no_rule_matched'}), ('H', {'header_mismatch'}), ('R', {'wrong_role', 'role_conflict'}),
            ('W', {'wrong_capture', 'missing_or_wrong_capture', 'missing_capture', 'missing', 'wrong_header_group',
                   'consumed_without_capture'}),
            ('T', {'ts_truncated', 'ts_format_mismatch', 'bad_format'}), ('I', {'identifier_probe'}),
            ('F', {'file_pattern_mismatch', 'file_pattern_matches_other_log_type', 'ambiguous_file_submodule',
                   'missing_process_file_pattern', 'missing_process_type_map', 'wrong_file_owner',
                   'missing_or_wrong_file_capture'}))
# -607: which part of a broken reply (ai.toby.profile_provider._envelope). Fixed codes; a server's finish_reason
# is kept only when it is a short word.
ENVELOPE = re.compile(r'not_json|choices|tool_calls|content_empty|reasoning_only|usage_invalid|output_over'
                      r'|finish_reason:[A-Za-z_]{1,32}')
SCALARS = (('t', 'total'), ('p', 'passed'), ('pt', 'probe_total'), ('pp', 'probe_passed'), ('c', 'calls'),
           ('u', 'unparsed'), ('q', 'partial'), ('a', 'repairs'))


def summary_details(summary):
    """[`generation.summary` = `t=300;p=261;pt=5;pp=4;c=41;N=36;R=3`] or []. Integers and family letters only:
    a problem code is reduced to its family, so no file name, identifier or log text can pass through."""
    def bounded(value):
        return max(0, min(int(value), 999_999_999))
    try:
        if not summary:
            return []
        parts = [f't={bounded(summary["total"])}', f'p={bounded(summary["passed"])}']
        for key, name in SCALARS[2:]:
            if summary.get(name) is not None and (key not in ('pt', 'pp') or summary.get('probe_total')):
                parts.append(f'{key}={bounded(summary[name])}')
        counts = {}
        for problem, count in (summary.get('problems') or {}).items():
            head = str(problem).split(':', 1)[0]
            letter = next((letter for letter, names in FAMILIES if head in names), 'M')
            counts[letter] = counts.get(letter, 0) + bounded(count)
        parts += [f'{letter}={counts[letter]}' for letter in 'NHRWTIFM' if counts.get(letter)]
        return [ErrorDetail(field='generation.summary', reason=';'.join(parts))]
    except (KeyError, TypeError, ValueError, AttributeError):
        return []


def public_diagnostics(error, request, body):
    details = [ErrorDetail(field='generation.stage', reason=error.stage if error.stage in STAGES else 'schema'),
               ErrorDetail(field='generation.log_type', reason=request.sample.log_type),
               *summary_details(getattr(error, 'summary', None))]
    if error.reason in {'response_truncated', 'response_refused', 'response_envelope_invalid', 'response_too_large',
                        'check_failed'}:
        details.append(ErrorDetail(field='ai.validation', reason=error.reason))
        part = getattr(error, 'detail', None)
        if error.reason == 'response_envelope_invalid' and isinstance(part, str) and ENVELOPE.fullmatch(part):
            details.append(ErrorDetail(field='ai.envelope', reason=part))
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


def log_failure(error):
    """The same stage, kind and counts in the debug log (-604). The counts go in one field: their keys
    (`t`, `p`, ...) must not meet the record's own `t`/`pid`/`proc`, which silently dropped the line (-605)."""
    from parsing import debug_log
    found = {d.field: d.reason for d in error.details if d.field in
             ('generation.stage', 'generation.log_type', 'generation.summary', 'ai.envelope')}
    counts = {}
    for pair in found.get('generation.summary', '').split(';'):
        key, _, value = pair.partition('=')
        if key.isalpha() and value.isdigit():
            counts[key] = int(value)
    debug_log.event('ai_profile_failed', code=debug_log.code(error.code),
                    stage=debug_log.code(found.get('generation.stage')),
                    kind=debug_log.code(found.get('generation.log_type')), counts=counts,
                    envelope=debug_log.code(found['ai.envelope'].replace(':', '.')) if 'ai.envelope' in found else None)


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
