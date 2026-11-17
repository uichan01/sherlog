"""Toby: investigate one rule-selected incident using database tools and an LLM."""
from __future__ import annotations

import json
import os
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
import urllib.error
import urllib.request
from .llm_tools import InvestigationTools
from .log_pipeline import NUMBER, extract_readings
from .failures import TobyFailure, failure_code
from .token_budget import estimate_tokens

GMS_ENDPOINT="https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions"
CALL_USAGE=[]
_REQUEST_AUDIT: ContextVar[list | None] = ContextVar("toby_request_audit", default=None)
_TOKEN_COUNTER: ContextVar[object | None] = ContextVar("toby_token_counter", default=None)
_CONNECTION_KEY: ContextVar[str | None] = ContextVar("toby_connection_key", default=None)
_REQUEST_DEADLINE: ContextVar[float | None] = ContextVar('toby_deadline', default=None)


@contextmanager
def request_audit(records: list, *, count_tokens=None, api_key: str | None = None, deadline=None):
    """Capture exact model inputs privately without changing Toby decisions."""
    token = _REQUEST_AUDIT.set(records)
    counter_token = _TOKEN_COUNTER.set(count_tokens)
    key_token = _CONNECTION_KEY.set(api_key)
    deadline_token = _REQUEST_DEADLINE.set(deadline)
    try:
        yield
    finally:
        _REQUEST_DEADLINE.reset(deadline_token)
        _CONNECTION_KEY.reset(key_token)
        _TOKEN_COUNTER.reset(counter_token)
        _REQUEST_AUDIT.reset(token)


def _api_key(base_url: str) -> str:
    configured = _CONNECTION_KEY.get()
    if configured is not None:
        return configured or 'EMPTY'
    if "gms.ssafy.io" in base_url:
        value=os.environ.get("GMS_API_KEY")
        if not value:
            raise RuntimeError("GMS_API_KEY is required for GMS requests")
        return value
    return os.environ.get("OPENAI_API_KEY", "EMPTY")

SEARCH = """Investigate the selected incident. Return a JSON object only.
To search: {"phase":"search","requests":[{"tool":"get_process_inventory"}],"reason":"..."}
To stop: {"phase":"finish","requests":[],"reason":"..."}
Available tools: get_process_inventory(cursor), get_execution_context(execution_id,relation=self|parents_children,cursor), get_events_around(event_id,before_seconds,after_seconds,cursor), get_normal_comparison(execution_id,cursor), get_parameter_history(module,metric,cursor), open_events(event_ids).
For the first page OMIT cursor. Use a positive cursor only when a tool returned that exact next_cursor for the same query. Cursor is a page number, not a search round or Step number. Always return one of the two phase schemas above; never copy the input JSON as your response.
IDs must come from supplied data. At most two requests per round. Check the observed Process broadly when needed. Seek direct messages, prior same-module activity, parent/child execution and concurrent module evidence. A relationship inferred from time alone is uncertain. Summaries identify places to inspect; cite raw events for claims. If no cause is observed, say so. Do not assume the provided normal corpus was engineer approved."""

FINAL = """Return a JSON object only with keys primary_event_id, findings, physical_cause_confirmed, limitations.
findings is an array of objects with event_id, evidence_event_ids, observation_status, incident_relation, recovery_status, description.
observation_status: directly_observed|inferred|unknown. incident_relation: direct_log_link|plausible|not_established|unrelated. recovery_status: recovered|not_observed|unknown.
Keep the relationship and recovery fields separate: recovered is valid only for recovery_status, never for incident_relation. A recovery record alone does not prove that an observation is unrelated to the selected incident.
primary_event_id is the most useful raw event for an engineer to inspect, or null. For an ABORT/ALARM boundary, seek an earlier abnormal event. For a Run with no End in the supplied capture, consider the last observed unfinished child event after the Run. An open execution does not prove a log cutoff, PC shutdown, or hardware failure; the capture may be incomplete. A downstream ABORT, selected alarm, or Run/End boundary is not a proven source. Distinguish what the logs say from a physical hardware cause. Use only supplied raw event IDs. An event's module is the log source, not necessarily the failed hardware. If logs do not show a cause, use null and explain the limit."""
FINAL += "\nphysical_cause_confirmed MUST be true or false, NEVER null; use false when uncertain. limitations MUST be an array. Write descriptions and limitations in Korean."


def _json_response(base_url: str, model: str, system: str, user: str, max_tokens: int = 3000, *, retry_truncated: bool = True) -> dict:
    from . import http_trace
    url=base_url
    payload={"model":model,"messages":[{"role":"system","content":system},
        {"role":"user","content":user}],"max_tokens":max_tokens,"temperature":0,
        "response_format":{"type":"json_object"}}
    counter = _TOKEN_COUNTER.get() or estimate_tokens
    input_tokens = None
    if counter is not None:
        try:
            input_tokens = counter(model, payload["messages"])
        except TobyFailure:
            raise
        except Exception:
            raise TobyFailure('AI_TOKENIZER_FAILED') from None
        if type(input_tokens) is not int or input_tokens < 0:
            raise TobyFailure('AI_TOKENIZER_FAILED')
        if input_tokens + max_tokens > 30_000:
            raise TobyFailure('TOKEN_BUDGET_EXCEEDED')
    data=json.dumps(payload,ensure_ascii=False).encode("utf-8")
    req=urllib.request.Request(url,data=data,headers={"Content-Type":"application/json",
        "Authorization":"Bearer "+_api_key(base_url)})
    began=time.perf_counter()
    for attempt in range(4):
        remaining = (_REQUEST_DEADLINE.get() - time.monotonic()) if _REQUEST_DEADLINE.get() else 180
        if remaining <= 0:
            raise TobyFailure('AI_TIMEOUT')
        try:
            trace = http_trace.start(url, req.headers, data)
            with urllib.request.urlopen(req,timeout=min(180, remaining)) as response:
                raw=response.read()
                http_trace.finish(trace, getattr(response, 'status', 200), getattr(response, 'headers', {}), raw)
                body=json.loads(raw)
            break
        except urllib.error.HTTPError as error:
            http_trace.finish(trace, error.code, error.headers or {}, error.read())
            if error.code not in (429,500,502,503,504) or attempt==3:
                raise TobyFailure(failure_code(error)) from None
            time.sleep(2**attempt)
        except (urllib.error.URLError,TimeoutError) as error:
            http_trace.failed(trace, error)
            if attempt==3:
                raise TobyFailure(failure_code(error)) from None
            time.sleep(2**attempt)
    if (not isinstance(body, dict) or not isinstance(body.get('choices'), list) or not body['choices']
            or not isinstance(body['choices'][0], dict)
            or not isinstance(body['choices'][0].get('message'), dict)
            or not isinstance(body['choices'][0]['message'].get('content'), str)):
        raise TobyFailure('AI_RESPONSE_INVALID')
    CALL_USAGE.append({"usage":body.get("usage",{}),"elapsed_seconds":round(time.perf_counter()-began,3),
                       "model":body.get("model",model)})
    content=body["choices"][0]["message"]["content"].strip()
    audit = _REQUEST_AUDIT.get()
    if audit is not None:
        audit.append({"model": model, "system": system, "user": user,
                      "input_tokens_preflight": input_tokens,
                      "max_output_tokens": max_tokens, "usage": body.get("usage", {}),
                      "finish_reason": body["choices"][0].get("finish_reason"),
                      "response_content": content})
    if content.startswith("```"):
        content=content.split("\n",1)[-1].rsplit("```",1)[0].strip()
    try:
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise TobyFailure('AI_RESPONSE_INVALID')
        return parsed
    except json.JSONDecodeError as exc:
        if retry_truncated and body["choices"][0].get("finish_reason")=="length" and max_tokens<6000:
            return _json_response(base_url,model,system,user,max_tokens=6000)
        raise ValueError(f"LLM returned invalid JSON (finish_reason={body['choices'][0].get('finish_reason')}, chars={len(content)})") from exc


def _bounded(value: dict, max_chars: int) -> str:
    """Remove trailing raw rows before serialization crosses a conservative limit."""
    copy=json.loads(json.dumps(value,ensure_ascii=False,default=str))
    while len(json.dumps(copy,ensure_ascii=False))>max_chars:
        nested=[o.get("result",{}) for o in copy.get("tool_results",[])]
        # Tool summaries can be larger than their raw page (many channels,
        # normal comparisons, or execution groups). Preserve raw evidence by
        # reducing only these descriptive lists first, with explicit coverage.
        bulk=[]
        def metadata_lists(node, path=()):
            if not isinstance(node,dict):
                return
            for key,child in node.items():
                if key in ('raw_events','protected_raw_events','boundary_events'):
                    continue
                if isinstance(child,list) and child and key not in ('required_raw_event_ids',):
                    bulk.append((len(json.dumps(child,ensure_ascii=False)),node,key,path+(key,)))
                elif isinstance(child,dict):
                    metadata_lists(child,path+(key,))
        for index,node in enumerate(nested):
            metadata_lists(node,(str(index),))
        if bulk:
            _,node,key,path=max(bulk,key=lambda x:x[0])
            node[key].pop()
            omissions=copy.setdefault('omitted_tool_metadata',{})
            label='.'.join(path)
            omissions[label]=omissions.get(label,0)+1
            copy['tool_metadata_complete']=False
            continue
        with_raw=[x for x in nested if x.get("raw_events")]
        if with_raw:
            max(with_raw,key=lambda x:len(x["raw_events"]))["raw_events"].pop()
        elif copy.get("raw_events"):
            copy["raw_events"].pop()
        elif copy.get("boundary_events"):
            copy["boundary_events"].pop()
            copy["boundaries_truncated"]=True
        elif copy.get("execution_graph"):
            copy["execution_graph"].pop()
            copy["graph_truncated"]=True
        elif copy.get("deviations"):
            copy["deviations"].pop()
        elif copy.get("search_summaries"):
            copy["search_summaries"].pop()
        else:
            raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
    return json.dumps(copy,ensure_ascii=False,default=str)


def _final_context_text(value: dict, required_raw_ids: set[int], max_chars=52000) -> str:
    """Bound final input while preserving incident and retained search evidence.

    The graph already summarizes boundary rows. Optional boundary duplicates
    must not displace the direct error, recovered signal or earliest retained
    measurement. Fail explicitly if required evidence itself cannot fit.
    """
    packet = json.loads(json.dumps(value, ensure_ascii=False))
    required_boundaries = {packet['anchor']['id']}
    for node in packet.get('execution_graph', []):
        if node['id'] in (packet['incident'].get('execution_id'), packet['incident'].get('process_id')):
            required_boundaries.update((node.get('start_event_id'), node.get('end_event_id')))
    original_ids = {r['id'] for r in packet.get('raw_events', [])}
    while len(json.dumps(packet, ensure_ascii=False)) > max_chars:
        boundary = next((r for r in reversed(packet.get('boundary_events', []))
                         if r['id'] not in required_boundaries and r['id'] not in required_raw_ids), None)
        optional = next((r for r in reversed(packet.get('raw_events', []))
                         if r['id'] not in required_raw_ids), None)
        if boundary is not None:
            packet['boundary_events'].remove(boundary)
            packet['boundaries_truncated'] = True
        elif optional is not None:
            packet['raw_events'].remove(optional)
            packet['normal_comparisons'] = [c for c in packet.get('normal_comparisons', [])
                                            if c['event_id'] != optional['id']]
        else:
            raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
    included = {r['id'] for r in packet.get('raw_events', [])}
    if not (required_raw_ids & original_ids) <= included:
        raise ValueError('Required raw evidence was lost from final context')
    return json.dumps(packet, ensure_ascii=False)


def _search_history_entry(number: int, decision: dict, outputs: list[dict]) -> dict:
    """Keep the model's purpose separate from facts returned by search tools."""
    entry = {"round": number, "llm_reason_unverified": str(decision.get("reason", ""))[:240],
             "tool_observations": []}
    for output in outputs:
        request = output.get("request", {})
        result = output.get("result", {})
        summary = result.get("summary", {})
        entry["tool_observations"].append({
            "tool": request.get("tool"),
            "scope": {k: v for k, v in request.items() if k != "tool"},
            "llm_tool_reason_unverified": output.get("llm_tool_reason_unverified"),
            "summary": {k: summary[k] for k in
                        ("scope", "rows_scanned", "candidate_count", "raw_count",
                         "cursor", "next_cursor", "start", "end", "execution_id", "step",
                         "includes_other_processes") if k in summary},
            "returned_raw_event_ids": [x["id"] for x in result.get("raw_events", [])[:20]],
            "error": output.get("error"),
        })
    return entry


def _compact_history(history: list[dict], max_chars: int = 8000) -> list[dict]:
    """Retain query identity and paging; trim commentary before observed scope."""
    compact = json.loads(json.dumps(history, ensure_ascii=False))
    size = lambda: len(json.dumps(compact, ensure_ascii=False))
    if size() <= max_chars:
        return compact
    for entry in compact:
        entry['llm_reason_unverified'] = entry.get('llm_reason_unverified', '')[:80]
        for observation in entry['tool_observations']:
            observation['llm_tool_reason_unverified'] = None
            ids = observation['returned_raw_event_ids']
            if len(ids) > 4:
                observation['returned_raw_event_ids_omitted'] = len(ids) - 4
                observation['returned_raw_event_ids'] = ids[:2] + ids[-2:]
    if size() > max_chars:
        # The full audit is retained privately; never imply omitted queries
        # were not made, or that their results established a causal fact.
        omitted = 0
        while len(compact) > 1 and size() > max_chars - 100:
            compact.pop(0)
            omitted += 1
        compact.insert(0, {'earlier_rounds_omitted': omitted,
                          'full_history_available_in_private_audit': True})
    if size() > max_chars:
        raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
    return compact


def _search_memory(trace: list[dict], max_chars: int = 10000) -> dict:
    """Summarize observed rows, never inferred causes or unseen normal values.

    Repeated query rows count once. Numeric groups preserve Step/execution/
    metric/unit identity. First observed here does not mean first occurrence
    in the equipment or even in the complete supplied logs.
    """
    known = {}
    for entry in trace:
        for output in entry.get('tool_results', []):
            for row in output.get('result', {}).get('raw_events', []):
                if type(row.get('id')) is int:
                    known[row['id']] = row
    rows = sorted(known.values(), key=lambda row: (row.get('ts', ''), row['id']))
    metrics, templates = {}, {}
    for row in rows:
        identity = (row.get('pm'), row.get('module'), row.get('step_id'), row.get('execution_id'))
        group = (*identity, row.get('kind'), NUMBER.sub('<NUM>', row.get('message', '')))
        templates.setdefault(group, []).append(row)
        seen_readings = set()
        for metric, value, unit in extract_readings(row.get('message', '')):
            if (metric, unit) in seen_readings:
                continue
            seen_readings.add((metric, unit))  # Match the parser's INSERT OR IGNORE semantics.
            key = (*identity, metric, unit)
            metrics.setdefault(key, []).append((row, value))
    summaries, representatives = [], []
    for key, readings in metrics.items():
        first, last = readings[0], readings[-1]
        low, high = min(readings, key=lambda item: item[1]), max(readings, key=lambda item: item[1])
        point = lambda item: dict(event_id=item[0]['id'], ts=item[0].get('ts'), value=item[1])
        summaries.append(dict(pm=key[0], module=key[1], step_id=key[2], execution_id=key[3],
                              metric=key[4], unit=key[5], observed_samples=len(readings),
                              first=point(first), last=point(last), minimum=point(low), maximum=point(high)))
        representatives.extend(item[0] for item in (first, last, low, high))
    for group in templates.values():
        representatives.extend((group[0], group[-1]))
    comparisons = {}
    for entry in trace:
        for output in entry.get('tool_results', []):
            result = output.get('result', {})
            for deviation in result.get('deviations', []):
                row = known.get(deviation.get('event_id'), {})
                scope = result.get('summary', {})
                reference_step = deviation.get('step', scope.get('step'))
                group = (scope.get('execution_id'), reference_step, row.get('step_id'),
                         deviation.get('type'), deviation.get('metric'))
                point = dict(deviation, reported_reference_step=reference_step,
                             reported_recipe=deviation.get('recipe', scope.get('recipe')), event_step_id=row.get('step_id'),
                             reference_is_tool_reported_not_independently_verified=True)
                comparisons.setdefault(group, []).append(point)
    comparison_rows = []
    for group in comparisons.values():
        comparison_rows.append(group[0])
        if group[-1] != group[0]:
            comparison_rows.append(group[-1])
    unique = {row['id']: row for row in representatives}
    selected = sorted(unique.values(), key=lambda row: (row.get('ts', ''), row['id']))
    memory = dict(version='observed-search-memory-v1', observed_only=True, complete_coverage=False,
                  first_observed_is_not_confirmed_onset=True,
                  observed_unique_raw_count=len(rows), known_raw_event_ids=sorted(known),
                  known_ids_omitted=0, metric_summaries=summaries, omitted_metric_groups=0,
                  comparison_observations=comparison_rows, omitted_comparison_observations=0,
                  raw_events=selected, omitted_raw_events=len(rows) - len(selected))
    size = lambda: len(json.dumps(memory, ensure_ascii=False))
    # Earlier evidence survives later page turns. Discarded raw rows remain
    # reopenable by known ID, or by replaying the original query in the audit.
    while size() > max_chars and memory['raw_events']:
        memory['raw_events'].pop()
        memory['omitted_raw_events'] += 1
    while size() > max_chars and memory['metric_summaries']:
        memory['metric_summaries'].pop()
        memory['omitted_metric_groups'] += 1
    while size() > max_chars and memory['comparison_observations']:
        memory['comparison_observations'].pop()
        memory['omitted_comparison_observations'] += 1
    while size() > max_chars and memory['known_raw_event_ids']:
        memory['known_raw_event_ids'].pop()
        memory['known_ids_omitted'] += 1
    if size() > max_chars:
        raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
    return memory


def _normalize_recovered_relation(answer: dict, warnings: list[str]) -> None:
    """Keep a recovery observation without inventing an incident link."""
    if not isinstance(answer, dict) or not isinstance(answer.get("findings"), list):
        return
    for n, finding in enumerate(answer["findings"]):
        if (isinstance(finding, dict) and finding.get("incident_relation") == "recovered"
                and finding.get("recovery_status") == "recovered"):
            finding["incident_relation"] = "not_established"
            warnings.append(f"finding_{n}_recovered_relation_conservatively_not_established")


def _schema_issues(answer: dict) -> list[str]:
    issues=[]
    if not isinstance(answer,dict):
        return ["answer_not_object"]
    if answer.get("primary_event_id") is not None and type(answer["primary_event_id"])!=int:
        issues.append("primary_event_id_not_int_or_null")
    if type(answer.get("physical_cause_confirmed")) is not bool:
        issues.append("physical_cause_confirmed_not_boolean")
    if not isinstance(answer.get("limitations"),list):
        issues.append("limitations_not_array")
    if not isinstance(answer.get("findings"),list):
        issues.append("findings_not_array")
    else:
        for n, finding in enumerate(answer["findings"]):
            if not isinstance(finding,dict) or type(finding.get("event_id"))!=int or not isinstance(finding.get("evidence_event_ids"),list):
                issues.append(f"finding_{n}_invalid")
                continue
            if any(type(eid) is not int for eid in finding["evidence_event_ids"]):
                issues.append(f"finding_{n}_evidence_event_ids_not_integer_array")
            if finding.get("observation_status") not in ("directly_observed", "inferred", "unknown"):
                issues.append(f"finding_{n}_observation_status_invalid")
            if finding.get("incident_relation") not in ("direct_log_link", "plausible", "not_established", "unrelated"):
                issues.append(f"finding_{n}_incident_relation_must_be_direct_log_link_plausible_not_established_or_unrelated")
            if finding.get("recovery_status") not in ("recovered", "not_observed", "unknown"):
                issues.append(f"finding_{n}_recovery_status_invalid")
            if not isinstance(finding.get("description"),str) or not finding["description"]:
                issues.append(f"finding_{n}_description_missing")
    return issues


def analyze(tools: InvestigationTools, *, base_url: str | None, model: str | None,
            rounds: int = 10, dry_run: bool = False, final_system: str | None = None,
            search_system: str | None = None, search_ledger: bool = False) -> dict:
    CALL_USAGE.clear()
    initial=tools.initial()
    from .selected_observation import (PROMPT as OBSERVATION_PROMPT, build_observation,
                                       explanation_issues, referenced_ids, retain_unexplained_measurements)
    observation = build_observation(tools.incident)
    require_roles = observation is not None or (final_system is not None and 'roles' in final_system)
    from .search_completion import check_completion
    final_system=final_system or FINAL
    if observation is not None:
        final_system = final_system.replace(
            'Return a JSON object only with keys primary_event_id, findings, physical_cause_confirmed, limitations.',
            'Return a JSON object with keys selected_observation_explanations, primary_event_id, findings, '
            'physical_cause_confirmed, limitations, roles. selected_observation_explanations is REQUIRED.')
        final_system = OBSERVATION_PROMPT + '\n' + final_system
        initial['selected_observation'] = observation
    search_system=search_system or SEARCH
    constraints_prompt = ('\nInput may be incomplete. Read incident.analysis_constraints and parsing_quality. '
        'Use verified event timestamps for time queries when execution identity is unavailable; never invent '
        'a parent/child relationship. Missing parsed End or recovery is not proof of absence in raw logs. '
        'If a normal reference is unavailable, investigate observed raw events without inventing a baseline. '
        'Report supported observations even when their cause or execution ownership remains unknown.')
    search_system += constraints_prompt
    final_system += constraints_prompt
    search_system += ("\nget_parameter_history summarizes the requested module/metric through the incident, "
                      "using each record's own Step reference, identifier groups, first departure, numeric "
                      "return/re-exit and last sample; important checkpoint raw events are paged. "
                      "A normal-range return is not proof of equipment recovery. "
                      "A SEARCH COMPLETION CHECK may reject finish when an already observed, linked "
                      "numeric deviation has no history inspection. Choose an appropriate tool to resolve "
                      "the stated missing evidence; this check is not a root-cause verdict. "
                      "Do not repeat failed or identical requests. If coverage remains incomplete at the "
                      "round limit, state that limitation rather than claiming the true onset was found.")
    if search_ledger:
        search_system += ("\nReview SEARCH HISTORY and SEARCH MEMORY before choosing a tool or finishing. "
                          "History reasons are unverified model interpretations, not observed facts. "
                          "Memory values summarize only raw events actually returned by tools, grouped by "
                          "Step/execution/metric/unit; they are not normal ranges or complete coverage. "
                          "The first row of the latest page does not replace an earlier observation in memory. "
                          "A first retained abnormal row does not prove the onset without earlier coverage. "
                          "Reopen raw IDs when a summary needs verification. Cite a memory ID only if its "
                          "raw message is supplied, not merely because the ID appears in a summary. "
                          "Use the existing phase/requests/reason response schema.")
    # Character bound is intentionally below 30k tokens; the exact tokenizer
    # remains deployment-specific and must be checked against server usage.
    initial_text=_bounded(initial,26000)
    visible_initial=json.loads(initial_text)
    trace=[]
    history=[]
    if dry_run:
        probes={"process_inventory":tools.call("get_process_inventory"),
                "time_window":tools.call("get_events_around",event_id=tools.anchor["id"],
                                          before_seconds=60,after_seconds=10)}
        if tools.incident.get("execution_id") is not None:
            probes["execution_context"]=tools.call("get_execution_context",
                execution_id=tools.incident["execution_id"],relation="parents_children")
        step=next((x for x in initial["execution_graph"] if x["kind"]=="step"),None)
        if step:
            probes["normal_comparison"]=tools.call("get_normal_comparison",execution_id=step["id"])
        return {"status":"DRY_RUN","initial_context":initial,"first_search_system":search_system,
                "first_search_user":initial_text,"tool_probes":probes,"llm_called":False}
    if not base_url or not model:
        raise ValueError("LLM requires --base-url and --model")
    latest=""
    called=set()
    completion_feedback=''
    completion=None
    for number in range(1,rounds+1):
        if _REQUEST_DEADLINE.get() and _REQUEST_DEADLINE.get() - time.monotonic() < 60:
            trace.append({'round': number, 'decision': {'phase': 'budget_stop'},
                          'stop_reason': 'time_reserved_for_final_judgement'})
            break
        history_text=("\n[SEARCH HISTORY: tool observations are facts; LLM reasons are unverified]\n"+
                      json.dumps(_compact_history(history),ensure_ascii=False) if search_ledger and history else "")
        memory_text=("\n[SEARCH MEMORY: observed rows, not a diagnosis]\n"+
                     json.dumps(_search_memory(trace),ensure_ascii=False) if search_ledger and trace else "")
        prompt=(initial_text+history_text+memory_text+"\n[LAST TOOL RESULT]\n"+latest
                +completion_feedback+f"\n[ROUND {number}/{rounds}]")
        decision=_json_response(base_url,model,search_system,prompt)
        if decision.get("phase") not in ("search","finish"):
            decision=_json_response(base_url,model,search_system+"\nPrevious response omitted the required phase. Reply only with phase/search or phase/finish JSON.",prompt)
        trace.append({"round":number,"decision":decision})
        if decision.get("phase")=="finish":
            completion=check_completion(tools,visible_initial,trace)
            accepted=completion['pending_count']==0
            trace[-1]['finish_accepted']=accepted
            trace[-1]['completion_check']=completion
            if accepted:
                break
            completion_feedback='\n[SEARCH COMPLETION CHECK: unresolved observations, not causes]\n'+json.dumps(completion,ensure_ascii=False)
            continue
        if decision.get("phase")!="search" or not isinstance(decision.get("requests"),list):
            latest=json.dumps({"error":"invalid phase or requests"}); continue
        outputs=[]
        for request in decision["requests"][:2]:
            if not isinstance(request,dict):
                outputs.append({"error":"invalid request"});continue
            request_reason=str(request.get("reason", ""))[:180] if search_ledger else None
            request={k:v for k,v in request.items() if k!="reason"}
            if request.get("cursor") in (None,0,""):
                request.pop("cursor",None)
            signature=json.dumps(request,sort_keys=True,ensure_ascii=False)
            if signature in called:
                output={"error":"duplicate request","request":request}
                if search_ledger:
                    output["llm_tool_reason_unverified"]=request_reason
                outputs.append(output);continue
            called.add(signature)
            try:
                result=tools.call(**request)
                output={"request":request,"result":result}
            except (ValueError,TypeError) as exc:
                output={"request":request,"error":str(exc)}
            if search_ledger:
                output["llm_tool_reason_unverified"]=request_reason
            outputs.append(output)
        latest=_bounded({"tool_results":outputs},16000)
        trace[-1]["tool_results"]=outputs
        # Retain exactly what this search request was shown for completion checks.
        trace[-1]['presented_tool_results']=json.loads(latest).get('tool_results', [])
        if json.loads(latest).get('omitted_tool_metadata'):
            trace[-1]['omitted_tool_metadata']=json.loads(latest)['omitted_tool_metadata']
        completion=check_completion(tools,visible_initial,trace)
        completion_feedback='\n[SEARCH COMPLETION CHECK: unresolved observations, not causes]\n'+json.dumps(completion,ensure_ascii=False)
        if search_ledger:
            history.append(_search_history_entry(number, decision, outputs))
    # Preserve raw evidence from each tool round while bounding the final call.
    evidence=[]
    for item in trace:
        for output in item.get("tool_results",[]):
            evidence.extend(output.get("result",{}).get("raw_events",[]))
    protected=initial.get("protected_raw_events",[])
    memory = _search_memory(trace) if search_ledger else None
    completion=check_completion(tools,visible_initial,trace)
    completion['status']='budget_exhausted' if completion['pending_count'] else 'no_pending_observed_history'
    unique={e["id"]:e for e in [*(memory['raw_events'] if memory else []),*protected,*evidence]}
    final_context={"incident":initial["incident"],"anchor":initial["anchor"],
                   "verified_input_conditions": initial.get('verified_input_conditions', {}),
                   "normal_reference_status": initial.get('normal_reference_status'),
                   "approved_normal_statistics": initial.get('approved_normal_statistics', []),
                   "normal_comparison_semantics": initial.get('normal_comparison_semantics'),
                   "execution_graph":initial["execution_graph"],
                   "boundary_events":initial["boundary_events"],
                   "raw_events":list(unique.values()),
                   "search_completion":completion,
                   "search_summaries":[o.get("result",{}).get("summary",{}) for t in trace for o in t.get("tool_results",[])]}
    if "observed_facts" in initial:
        final_context["observed_facts"]=initial["observed_facts"]
    if 'input_quality' in initial:
        final_context['input_quality'] = initial['input_quality']
    if 'parsing_quality' in initial:
        final_context['parsing_quality'] = initial['parsing_quality']
    if search_ledger:
        final_context["search_history"]=_compact_history(history)
        final_context['search_memory']={key: value for key, value in memory.items() if key != 'raw_events'}
    if callable(getattr(tools, 'normal_comparisons', None)):
        representatives = {row['id']: row for row in [*(memory['raw_events'] if memory else []), *protected]}
        final_context['normal_comparisons'] = [comparison for row in representatives.values()
                                               for comparison in tools.normal_comparisons(row)]
        final_context['normal_comparison_scope'] = 'retained_representatives_only_not_full_process'
    required_raw_ids={r['id'] for r in [*protected, *(memory['raw_events'] if memory else [])]}
    required_raw_ids.update(r['id'] for r in evidence if r.get('kind') in ('error', 'alarm'))
    if observation is not None:
        final_context['selected_observation'] = observation
    from .incident_interpretation import add_outcome_evidence, interpretation_issues, retain_observed_interpretation
    add_outcome_evidence(tools, final_context, required_raw_ids)
    final_text = _final_context_text(final_context, required_raw_ids)
    provided=json.loads(final_text)
    visible={provided['anchor']['id'], *(e['id'] for e in provided.get('boundary_events', [])),
             *(e['id'] for e in provided.get('raw_events', []))}
    answer=_json_response(base_url,model,final_system,final_text,max_tokens=3000)
    from .partial_output import issues as partial_issues, retain_valid_parts, invalid_model_response
    def output_issues(value):
        return (_schema_issues(value) + explanation_issues(value, observation, visible)
                + partial_issues(value, visible, tools.incident['kind'], require_roles=require_roles)
                + interpretation_issues(value, provided, visible))
    raw_schema_issues=output_issues(answer)
    normalization_warnings=[]
    _normalize_recovered_relation(answer, normalization_warnings)
    issues=output_issues(answer)
    if issues:
        try:
            answer=_json_response(base_url,model,final_system+"\nCorrect these schema errors: "+", ".join(issues),
                                  final_text+"\n[PREVIOUS ANSWER]\n"+json.dumps(answer,ensure_ascii=False),max_tokens=3000)
        except ValueError as error:
            if not invalid_model_response(error):
                raise
            normalization_warnings.append('unreadable_repair_response_original_items_revalidated')
        _normalize_recovered_relation(answer, normalization_warnings)
        issues=output_issues(answer)
    withheld_explanations = retain_unexplained_measurements(answer, observation)
    if withheld_explanations:
        normalization_warnings.append('measurement_only_cause_explanation_withheld_after_repair')
    partial_result = (retain_valid_parts(answer, visible, tools.incident['kind'], observation)
                      if output_issues(answer) else None)
    if partial_result:
        normalization_warnings.append('invalid_claims_withheld_after_repair')
    interpretation = retain_observed_interpretation(answer, provided, visible)
    if answer.get("physical_cause_confirmed") is None:
        answer["physical_cause_confirmed"]=False
        normalization_warnings.append("null_physical_cause_conservatively_set_false")
    if isinstance(answer.get("limitations"),str):
        answer["limitations"]=[answer["limitations"]]
        normalization_warnings.append("string_limitations_wrapped_as_array")
    if completion['pending_count'] and isinstance(answer.get('limitations'),list):
        answer['limitations'].append(f"탐색 예산 내에 관련 수치 {completion['pending_count']}개 계열의 이전·후속 이력 확인을 마치지 못했습니다.")
    normal_status = initial.get('normal_reference_status')
    if normal_status in ('all_training_raw_deleted', 'partial_training_raw', 'training_raw_cannot_be_reconstructed'):
        answer.setdefault('limitations', []).append('승인된 정상 통계는 유지되지만 정상 원문의 일부 또는 전체를 비교할 수 없습니다. 원문 표본 범위와 승인된 실행 평균 범위를 구분해야 합니다.')
    if any(t.get('stop_reason') == 'time_reserved_for_final_judgement' for t in trace):
        answer.setdefault('limitations', []).append('최종 판단 시간을 확보하기 위해 추가 탐색을 종료했습니다.')
    issues=_schema_issues(answer) + explanation_issues(answer, observation, visible)
    provided=json.loads(final_text)
    visible={provided["anchor"]["id"]}
    visible.update(e["id"] for e in provided.get("boundary_events",[]))
    visible.update(e["id"] for e in provided.get("raw_events",[]))
    for finding in answer.get("findings",[]):
        eid=finding.get("event_id")
        if (type(eid)==int and eid in visible and finding.get("observation_status")=="inferred"):
            observed=tools.db.execute("SELECT kind FROM events WHERE id=?",(eid,)).fetchone()
            if observed and observed[0] in ("error","alarm","warning"):
                finding["observation_status"]="directly_observed"
                normalization_warnings.append(f"observed_log_event_{eid}_was_labeled_inferred")
    cited=referenced_ids(observation, answer.get('selected_observation_explanations'))
    if partial_result:
        cited.append(tools.anchor['id'])  # Verified incident remains accessible even if every claim was rejected.
    for finding in answer.get("findings",[]):
        cited.extend(finding.get("evidence_event_ids",[]))
        cited.extend(finding.get('counter_event_ids', []))
        if finding.get("event_id") is not None:
            cited.append(finding["event_id"])
    if answer.get("primary_event_id") is not None:
        cited.append(answer["primary_event_id"])
    invalid=[x for x in cited if type(x)!=int or x not in visible]
    source=[]
    for eid in sorted(set(x for x in cited if type(x)==int and x in visible)):
        row=tools.db.execute("SELECT source_file,source_line,module,ts FROM events WHERE id=?",(eid,)).fetchone()
        source.append({"event_id":eid,"source_file":row[0],"source_line":row[1],
                       "source_module":row[2],"ts":row[3]})
    status="INVALID_SCHEMA" if issues else ("VALID_CITATIONS" if not invalid else "INVALID_CITATIONS")
    return {"status":status,"schema_issues":issues,"raw_schema_issues":raw_schema_issues,
            "normalization_warnings":normalization_warnings,
            "incident":tools.incident,"answer":answer,"invalid_citation_ids":invalid,
            "selected_observation": observation,
            "withheld_observation_explanations": withheld_explanations,
            "partial_result": partial_result,
            "incident_interpretation": interpretation,
            "sources":source,"trace":trace,"llm_called":True,
            "search_history":history if search_ledger else None,
            "search_memory":memory,
            "search_completion":completion,
            "final_input_raw_event_ids":[e["id"] for e in provided.get("raw_events",[])],
            "initial_input_raw_event_ids":[e["id"] for e in json.loads(initial_text).get("protected_raw_events",[])],
            "api_calls":CALL_USAGE.copy(),
            "note":"Citation validity and source module do not prove causal correctness."}
