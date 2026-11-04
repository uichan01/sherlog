"""Map Toby's validated explanation into public IDs without exposing prompts."""
from api.analysis_models import AnalysisResponse, TobyExplanation
from api.toby_retrieval import retrieval_history


def public_response(result):
    refs, answer = result['backend_refs'], result['answer']
    if not refs['valid_for_publication'] or result['status'] != 'VALID_CITATIONS':
        raise ValueError('Toby result did not pass raw-evidence validation.')
    detail = TobyExplanation(
        **{key: refs[key] for key in ('anchor_event_id', 'process_execution_id', 'incident_execution_id',
              'baseline_id', 'primary_event_id', 'first_observed_signal_id', 'last_observed_event_id',
              'abort_observation_event_ids', 'parallel_context_event_ids', 'findings', 'cause_candidates', 'sources', 'parallel_assessments')},
        incident_kind=result['incident']['kind'], cause_status=answer['roles']['cause_status'],
        physical_cause_confirmed=answer['physical_cause_confirmed'],
        retrieval_history=retrieval_history(result))
    calls = [item.get('usage', {}) for item in result.get('api_calls', [])]
    def total(key):
        return sum(item[key] for item in calls) if calls and all(type(item.get(key)) is int for item in calls) else None
    return AnalysisResponse(engine='toby', toby=detail, classification=None, selection_reason=None,
        observed_facts=[], suspected_points=[], selection_evidence_refs=[], next_checks=[],
        evidence=[{key: source[key] for key in ('job_id', 'event_id', 'source_root', 'source_file', 'line_no', 'ts')}
                  for source in refs['sources']], limitations=answer['limitations'],
        usage=dict(input_tokens=total('prompt_tokens'), output_tokens=total('completion_tokens')))


def validation_report():
    return dict(evidence_version='toby-v1', schema='passed', citations='passed', roles='passed',
                sources='passed', numbers='not_checked', claims='not_checked',
                causal_correctness='not_verified')


def verify_stored_sources(database, job_id, response):
    from api.event_repository import event_row
    with database.reader() as unit:
        for source in response.toby.sources:
            if source.job_id != job_id:
                raise ValueError('Cross-job Toby source')
            row = event_row(unit, job_id, source.event_id)
            if (source.source_root, source.source_file, source.line_no, source.ts) != (
                row['source_root'], row['source_file'], int(row['event_id'].rsplit(':', 1)[1]), row['ts']):
                raise ValueError('Stored Toby source changed')
