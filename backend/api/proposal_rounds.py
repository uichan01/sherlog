"""Pure proposal-round rules of ProposalService (split out in -551).

No web stack, database or settings. Checks raise
ValueError/TypeError; callers map them to their own errors.
"""
from api.proposal_provider import CONTEXT_TOKENS, OUTPUT_TOKENS, ProposalOutput, accepted_output
from parsing.engine import decode_line
from parsing.profile import ParsingProfile
from parsing.sampling import SampleLine, SAMPLE_TOKENS, _private_pattern, _pseudonym, _shape, estimate_tokens

KINDS = ('sequence', 'submodule', 'alarm')


def generation_usage(rounds):
    """Count discarded repair replies too; unavailable usage must remain unknown."""
    result = {}
    for kind in KINDS:
        if not any(kind in row['outputs'] for row in rounds):
            continue  # -572: a kind that was never generated (no Alarm sample) is absent, not unknown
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


def checked_candidate(raw, request, count):
    """One generated kind -> (profile, output). Raises ValueError/TypeError when it is not this kind's draft."""
    output = ProposalOutput.model_validate(raw).model_copy(deep=True)
    profile = ParsingProfile.model_validate_json(output.profile_json, strict=True)
    if (profile.name,profile.version,profile.status,profile.source) != (request.name,request.version,'draft','llm'):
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
    return profile, output


def checked_repair(raw, request):
    """One scoped repair -> (revised one-kind profile, output). Raises ValueError/TypeError."""
    output=ProposalOutput.model_validate(raw)
    revised=ParsingProfile.model_validate_json(output.profile_json,strict=True)
    if ([item.log_type for item in revised.log_types]!=[request.sample.log_type]
            or (revised.name,revised.version,revised.status,revised.source)
            !=(request.name,request.version,'draft','llm')
            or not output.attempts or not accepted_output(output)):
        raise ValueError('Invalid scoped repair result')
    for usage in [output.usage]+[item.usage for item in output.attempts]:
        if usage is not None and ((usage.input_tokens or 0)+(usage.output_tokens or 0)>CONTEXT_TOKENS
                or (usage.output_tokens or 0)>OUTPUT_TOKENS):
            raise ValueError('Repair exceeded token budget')
    return revised, output


def trial_feedback(trial):
    """Model instruction for the next full-period repair round."""
    return (f'Full-period trial failed. Repair the parsing rules for the extra failed raw lines '
        f'and file names in the sample. Preserve formats that already passed. '
        f'Unparsed={trial.unparsed_lines}; partial={trial.partial_lines}; '
        f'missing metadata={trial.missing_metadata}; '
        f'unrecognized files={list(trial.failed_files)[:8]}; '
        f'failure examples={ {k:v[:5] for k,v in trial.examples.items() if k in ("unparsed","partial","recipe","wafer","lot","slot")} }.')
