"""Public search coverage must describe executed queries, not inferred coverage."""
import json

from api.toby_retrieval import retrieval_history


def audit_result(outputs, **extra):
    return dict(trace=[dict(round=1, tool_results=outputs),
                       dict(round=2, decision=dict(phase='finish'))],
                api_calls=[{}, {}, {}],
                private_prompt_audit=[dict(user=json.dumps(dict(
                    boundary_events=[dict(id=1, message='Run')],
                    protected_raw_events=[dict(id=2, message='Reading')],
                    summary=dict(event_id=99))) + '\n[ROUND 1/5]'),
                    dict(user=json.dumps(dict(raw_events=[dict(id=2, message='Reading'),
                                                         dict(id=3, message='Error')])))],
                final_input_raw_event_ids=[2, 3], **extra)


def output(request, *, cursor=0, next_cursor=None, rows=30):
    return dict(request=request, result=dict(summary=dict(rows_scanned=rows, cursor=cursor,
        candidate_count=25, next_cursor=next_cursor), raw_events=[dict(id=2), dict(id=3)]))


def test_visible_vs_returned_counts_and_unread_pages_do_not_leak_private_content():
    result = audit_result([output(dict(tool='get_events_around', event_id=1, before_seconds=5,
        after_seconds=5, hidden='PRIVATE'), next_cursor=1)])
    result['trace'][0]['tool_results'][0]['result']['summary'].update(
        start='2026-10-06T08:16:55.871000', end='2026-10-06T08:17:05.871000',
        includes_other_processes=True, scope='same_pm_time_window', secret='PRIVATE')
    result['trace'][0]['tool_results'][0]['result']['raw_events'][0]['message'] = 'PRIVATE'
    history = retrieval_history(result)
    assert history.model_calls == 3 and history.tool_calls == 1
    assert history.model_visible_raw_count == 3 and history.final_input_raw_count == 2
    assert history.raw_returned_total == 2 and history.rows_scanned_total == 30
    assert history.pending_queries == 1 and history.calls[0].unread_next_page
    assert history.calls[0].arguments.event_id == 1
    assert history.calls[0].arguments_omitted
    assert history.calls[0].start_ts == '2026-10-06T08:16:55.871000'
    assert history.calls[0].includes_other_processes
    assert history.id_namespace == 'analysis_snapshot' and history.stopped_by_model
    assert 'PRIVATE' not in history.model_dump_json()


def test_pages_are_matched_per_exact_query_and_effective_cursor():
    page0 = output(dict(tool='get_events_around', event_id=1), next_cursor=1)
    # Explicit tool defaults describe the same query, not another search.
    page1 = output(dict(tool='get_events_around', event_id=1,
        before_seconds=60, after_seconds=10, cursor=1), cursor=1)
    history = retrieval_history(audit_result([page0, page1]))
    assert history.pending_queries == 0
    assert history.raw_returned_total == 4 and history.rows_scanned_total == 60
    # Requesting another window's page does not read this query's page 1.
    page1['request']['before_seconds'] = 5
    assert retrieval_history(audit_result([page0, page1])).pending_queries == 1
    # A requested cursor that the tool corrected to zero is not a read of page 1.
    page1['request'].pop('before_seconds')
    page1['result']['summary'].update(cursor=0, cursor_corrected_from=1)
    history = retrieval_history(audit_result([page0, page1]))
    assert history.pending_queries == 1 and history.calls[1].effective_cursor == 0


def test_duplicate_and_failed_requests_do_not_clear_pending_pages_or_leak_error_text():
    page0 = output(dict(tool='get_process_inventory'), next_cursor=1)
    duplicate = dict(request=dict(tool='get_process_inventory', cursor=1), error='duplicate request')
    failed = dict(request=dict(tool='get_process_inventory', cursor=1), error='PRIVATE FAILURE')
    history = retrieval_history(audit_result([page0, duplicate, failed, dict(error='invalid request')]))
    assert history.tool_calls == 2 and len(history.calls) == 4
    assert [call.status for call in history.calls] == ['succeeded', 'skipped', 'failed', 'skipped']
    assert history.pending_queries == 1 and history.rows_scanned_total is None
    assert history.calls[2].error_code == 'tool_error'
    assert 'PRIVATE' not in history.model_dump_json()


def test_older_results_remain_null_and_no_search_is_not_missing_audit():
    assert retrieval_history({}) is None
    history = retrieval_history(audit_result([]))
    assert history.tool_calls == history.rows_scanned_total == history.pending_queries == 0
    assert history.model_calls == 3 and history.model_visible_raw_count == 3


def test_rejected_finish_is_not_reported_as_a_model_stop():
    result = audit_result([])
    result['trace'][-1]['finish_accepted'] = False
    assert not retrieval_history(result).stopped_by_model
    result['trace'].append(dict(round=3, decision=dict(phase='finish'), finish_accepted=True))
    assert retrieval_history(result).stopped_by_model
