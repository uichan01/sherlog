"""Allowlisted transport of executed searches; never publish prompts/raw results."""
import json

from ai.toby.backend_bridge import _raw_ids_in_model_requests
from api.analysis_models import TobyRetrievalHistory, TobyToolArguments


TOOLS = frozenset(('get_process_inventory', 'get_execution_context', 'get_events_around',
                   'get_normal_comparison', 'get_parameter_history', 'open_events'))
INTEGER_ARGUMENTS = frozenset(('execution_id', 'event_id', 'cursor', 'before_seconds', 'after_seconds'))
STRING_ARGUMENTS = frozenset(('relation', 'module', 'metric'))


def _arguments(request):
    allowed = {}
    omitted = False
    for key, value in request.items():
        if key == 'tool':
            continue
        if ((key in INTEGER_ARGUMENTS and type(value) is int)
                or (key in STRING_ARGUMENTS and isinstance(value, str))
                or (key == 'event_ids' and isinstance(value, list)
                    and all(type(item) is int for item in value))):
            allowed[key] = value
        else:
            omitted = True
    return allowed, omitted


def _count(summary, key):
    value = summary.get(key)
    return value if type(value) is int and value >= 0 else None


def retrieval_history(result):
    """Aggregate trace output, not model claims. Older results remain nullable.

    Returned rows and scanned rows are per-call sums (duplicates included).
    Only an actually executed page counts as visited; cursor correction uses
    the returned effective cursor, not the model's requested page number.
    """
    if not all(key in result for key in ('trace', 'api_calls', 'private_prompt_audit')):
        return None
    calls, visited, query_keys = [], set(), []
    for entry in result['trace']:
        for output in entry.get('tool_results', []):
            request = output.get('request')
            valid_request = isinstance(request, dict)
            request = request if valid_request else {}
            tool = request.get('tool')
            tool = tool if isinstance(tool, str) and tool in TOOLS else 'unsupported_tool'
            arguments, omitted = _arguments(request)
            payload = output.get('result') or {}
            summary = payload.get('summary') or {}
            error = output.get('error') or payload.get('error')
            if not valid_request:
                status, error_code = 'skipped', 'invalid_request'
            elif error == 'duplicate request':
                status, error_code = 'skipped', 'duplicate_request'
            elif error:
                status, error_code = 'failed', 'tool_error'
            else:
                status, error_code = 'succeeded', None
            # Keep original arguments visible; canonicalize only the page identity.
            canonical = {'tool': request.get('tool'),
                         **{k: v for k, v in request.items() if k not in ('tool', 'cursor')}}
            if tool == 'get_execution_context':
                canonical.setdefault('relation', 'self')
            elif tool == 'get_events_around':
                canonical.setdefault('before_seconds', 60)
                canonical.setdefault('after_seconds', 10)
            query = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
            effective = _count(summary, 'cursor')
            if status == 'succeeded' and effective is None:
                effective = 0  # Tools without pagination have a single first page.
            if status == 'succeeded':
                visited.add((query, effective))
            query_keys.append(query)
            calls.append(dict(round=entry['round'], tool=tool,
                arguments=TobyToolArguments(**arguments), arguments_omitted=omitted,
                status=status, error_code=error_code,
                scope=summary.get('scope'), start_ts=summary.get('start'), end_ts=summary.get('end'),
                includes_other_processes=summary.get('includes_other_processes'),
                rows_scanned=_count(summary, 'rows_scanned'),
                candidate_count=_count(summary, 'candidate_count'),
                raw_returned=len(payload.get('raw_events', [])), effective_cursor=effective,
                next_cursor=_count(summary, 'next_cursor'), unread_next_page=False))
    pending = set()
    for call, query in zip(calls, query_keys):
        if (call['status'] == 'succeeded' and call['next_cursor'] is not None
                and (query, call['next_cursor']) not in visited):
            call['unread_next_page'] = True
            pending.add(query)
    executed = [call for call in calls if call['status'] != 'skipped']
    final_ids = result.get('final_input_raw_event_ids')
    audit = result['private_prompt_audit']
    return TobyRetrievalHistory(model_calls=len(result['api_calls']), tool_calls=len(executed), calls=calls,
        rows_scanned_total=(sum(call['rows_scanned'] for call in executed)
                            if all(call['rows_scanned'] is not None for call in executed) else None),
        raw_returned_total=sum(call['raw_returned'] for call in executed),
        model_visible_raw_count=len(_raw_ids_in_model_requests(audit)) if audit else None,
        final_input_raw_count=len(set(final_ids)) if final_ids is not None else None,
        pending_queries=len(pending),
        stopped_by_model=any(entry.get('decision', {}).get('phase') == 'finish'
                             and entry.get('finish_accepted', True) for entry in result['trace']))
