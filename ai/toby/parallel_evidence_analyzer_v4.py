"""Toby v4: neutral observations, evidence-first relation, targeted review."""
from __future__ import annotations

import json

from .incident_analyzer import CALL_USAGE, _json_response
from .incident_analyzer_v2 import analyze_v2
from .cause_candidate_summary import build_cause_candidates
from .answer_reconciliation import reconcile_answer
from .signal_lifecycle import observe_lifecycles, resolve_first_signal
from .attribution_validation import validate_attribution
from .parallel_evidence_analyzer import semantic_issues
from .parallel_evidence_tools import InvestigationToolsV3
from .review_context import build_review_input
from .partial_output import invalid_model_response


FOLLOWUP_SYSTEM = """선택된 사건과 다른 실행에서 관측한 징후의 관련 가능성을 검토한다.
앞선 Step의 실행과 병렬 실행을 모두 다룬다. 입력은 관측 자료이며 정답이나 확정 원인이 아니다.
반드시 다음 JSON만 반환한다: {"parallel_assessments": [objects]}.
observed_parallel_executions의 각 항목에 대해 입력 순서대로 한 객체를 반환한다.
필드: execution_id(integer), signal_event_ids(입력 그대로), supporting_event_ids(integer 배열),
counter_event_ids(integer 배열), relation(linked_candidate|separate_or_recovered|not_established),
recovery_status(recovered|not_observed|unknown), reason(한국어).

각 항목에서 먼저 원문과 normal_comparisons로 어떤 비정상 관측이 있는지 확인한다.
이어서 그 관측과 선택한 사건이 같은 계측 대상/요청인지, 원문이 나타내는 실패 조건과
관측 변화가 관련될 수 있는지, 선후 관계와 복구 또는 상충하는 기록이 있는지 확인한다.
식별자는 키와 값을 함께 비교한다. 동일한 Process 또는 시간상 근접만으로는 부족하다.
공유 식별자가 없어도 원문이 실행 사이의 연결을 설명하면 그 원문을 검토한다.

relation의 의미:
- linked_candidate: 해당 사건과 관련 가능성을 뒷받침하는 로그가 있어 조사할 가치가 있음.
  계측 대상의 이상과 그 대상을 사용하는 실패 조건 사이에 가능한 연결이 있는지 판단한다.
  물리적 고장 증명이 없어도 선택할 수 있다. 공유 식별자만 일치하면 자동 선택하지 않는다.
  supporting_event_ids에는 관측과 사건을 연결하는 양쪽 원문을 인용한다.
- separate_or_recovered: 별개의 요청/대상이거나, 관련 징후가 복구된 근거가 있음.
  복구 뒤 재발했는지도 확인하고 복구 원문은 counter_event_ids에 기록한다.
- not_established: 사건과의 관련 가능성을 판단할 연결 근거가 부족함.
  공유 식별자가 있는데도 이 값을 선택한다면 그 연결만으로 부족한 이유와 확인할 근거를 적는다.
  물리적 원인 미확정이라는 사실 하나로 이 값을 선택하지 않는다.

reason에는 관측 내용, 사건과의 연결 판단, 남은 불확실성을 간결히 적는다.
search_memory와 search_history의 관측 및 미조회 범위를 이어서 사용한다.
정상 비교는 각 이벤트의 Recipe/Step/계측명/단위와 일치해야 한다.
처음 확보한 이탈이 실제 최초 발생임을 보장하지 않으며 미조회 구간은 복구 부재를 증명하지 않는다.
recovery_status=recovered에는 동일 대상의 복구 원문이 필요하다.
원문이 실제 제공된 ID만 인용하고, 정상 요약의 ID만 보고 인용하지 않는다.
어떤 relation을 고르더라도 로그에 없는 하드웨어 고장을 확정하지 않는다.
"""


REVIEW_SYSTEM = """관측 원문과 계산한 비교값으로 실행 하나의 관련성 판단을 재검토한다.
validation_issues는 재검토할 불일치이며 원인 정답을 알려주는 정보가 아니다.
반드시 JSON {"parallel_assessments": [object]}만 반환하고 객체는 하나여야 한다.
execution_id와 signal_event_ids는 observed_execution의 값을 그대로 복사한다.
객체의 전체 필드와 허용값:
- execution_id: integer
- signal_event_ids, supporting_event_ids, counter_event_ids: integer 배열
- relation: linked_candidate | separate_or_recovered | not_established
- recovery_status: recovered | not_observed | unknown
- reason: 한국어 문자열

recovered는 동일 대상의 복구 원문이 있을 때, not_observed는 조사한 기록에서
복구를 관측하지 못했을 때, unknown은 자료만으로 판단하기 어려울 때 사용한다.
not_observed가 실제로 복구되지 않았다는 확정은 아니다. 허용값을 새로 만들지 않는다.
각 수치는 자신의 Recipe/Step/단위에 대응하는 normal_comparisons로 판단한다.
서로 다른 Step의 절대값이 작아진 사실만으로 복구를 주장하지 않는다.
해당 Step의 정상 범위를 계속 벗어나면 정상 범위 복귀 근거로 사용하지 않는다.

키와 값이 함께 일치하는 식별자, 관측 순서, 복구·재발, 지지와 반증을 확인한다.
linked_candidate는 관련 가능성을 지지하는 근거가 있어 조사할 가치가 있다는 뜻이며
물리 원인을 증명했다는 뜻이 아니다. 연결 양쪽 원문을 supporting_event_ids에 인용한다.
separate_or_recovered는 별개 대상 또는 복구 근거가 있을 때 사용하고 반증을 인용한다.
not_established는 관련 가능성을 판단할 근거가 부족할 때 사용한다.
공유 식별자가 있는데도 관련성을 배제하거나 보류한다면 부족한 연결 근거를 설명한다.
물리적 고장 미확정이라는 이유만으로 가능한 연결을 부정하지 않는다.
반대로 시간상 근접이나 식별자 일치만으로 실제 인과관계를 확정하지 않는다.
원문으로 제시된 ID만 인용한다.
"""


def _validate(assessments: object, observed: list[dict], visible: set[int]) -> tuple[list[str], list[str], list[int]]:
    issues: list[str] = []
    warnings: list[str] = []
    cited: set[int] = set()
    if not isinstance(assessments, list):
        return ["parallel_assessments_missing_or_invalid"], [], []
    expected = {x["execution_id"]: x for x in observed}
    seen: set[int] = set()
    for item in assessments:
        if not isinstance(item, dict) or type(item.get("execution_id")) is not int:
            issues.append("assessment_execution_id_invalid")
            continue
        eid = item["execution_id"]
        if set(item) - {'execution_id','signal_event_ids','supporting_event_ids','counter_event_ids',
                         'relation','recovery_status','reason'}:
            issues.append(f'unknown_fields:{eid}')
        if eid in seen:
            issues.append(f"duplicate_parallel_assessment:{eid}")
        seen.add(eid)
        if eid not in expected:
            issues.append(f"unknown_parallel_execution_id:{eid}")
            continue
        if item.get("signal_event_ids") != expected[eid]["signal_event_ids"]:
            issues.append(f"parallel_signal_ids_mismatch:{eid}")
        if item.get("relation") not in ("linked_candidate", "separate_or_recovered", "not_established"):
            issues.append(f"invalid_relation:{eid}")
        if item.get("recovery_status") not in ("recovered", "not_observed", "unknown"):
            issues.append(f"invalid_recovery_status:{eid}")
        if not isinstance(item.get('reason'), str) or not 0 < len(item['reason'].strip()) <= 4000:
            issues.append(f"invalid_reason:{eid}")
        for key in ("signal_event_ids", "supporting_event_ids", "counter_event_ids"):
            values = item.get(key)
            if not isinstance(values, list) or len(values) > 100 or any(type(x) is not int for x in values):
                issues.append(f"invalid_{key}:{eid}")
            else:
                cited.update(values)
        warnings.extend(f"{name}:{eid}" for name in semantic_issues(expected[eid], item))
    if seen != set(expected):
        issues.append("parallel_execution_coverage_mismatch")
    invalid = sorted(cited - visible)
    if invalid:
        issues.append("parallel_event_id_not_in_followup_raw_input")
    return sorted(set(issues)), sorted(set(warnings)), invalid


def analyze_v4(tools: InvestigationToolsV3, *, base_url: str | None,
               model: str | None, dry_run: bool = False, rounds: int = 10,
               search_ledger: bool = False) -> dict:
    result = analyze_v2(tools, base_url=base_url, model=model, dry_run=dry_run,
                        rounds=rounds, search_ledger=search_ledger)
    result["strategy"] = "Toby-v4-neutral-evidence-review"
    if dry_run:
        return result
    followup = build_review_input(tools, result)
    observed = followup['observed_parallel_executions']
    result["parallel_followup_input"] = followup
    visible = {x["id"] for x in followup["raw_events"]}
    if observed:
        try:
            response = _json_response(base_url, model, FOLLOWUP_SYSTEM,
                                      json.dumps(followup, ensure_ascii=False), max_tokens=1500)
        except ValueError as error:
            if not invalid_model_response(error):
                raise
            response = {'parallel_assessments': []}
    else:
        response = {"parallel_assessments": []}
    first = response.get("parallel_assessments")
    issues, warnings, invalid = _validate(first, observed, visible)
    result["parallel_first_response"] = response
    result["parallel_first_validation"] = {"issues": issues, "warnings": warnings, "invalid_ids": invalid}

    final = list(first) if isinstance(first, list) else []
    review_calls = []
    by_id = {x.get("execution_id"): x for x in final if isinstance(x, dict) and type(x.get("execution_id")) is int}
    # Retry only entries with deterministic inconsistencies, retaining all raw
    # evidence and comparison facts. Never auto-promote or auto-reject causality.
    for obs in observed:
        eid = obs["execution_id"]
        related = [x for x in [*issues, *warnings] if x.endswith(f":{eid}")]
        if not related and eid in by_id and not invalid:
            continue
        payload = {"observed_execution": obs, "previous_assessment": by_id.get(eid),
                   "validation_issues": related or issues,
                   "raw_events": followup["raw_events"],
                   "normal_comparisons": followup['normal_comparisons'],
                   "search_memory": followup['search_memory'],
                   "search_history": followup['search_history'],
                   "review_coverage": followup['review_coverage']}
        try:
            revised = _json_response(base_url, model, REVIEW_SYSTEM,
                                     json.dumps(payload, ensure_ascii=False), max_tokens=650)
        except ValueError as error:
            if not invalid_model_response(error):
                raise
            revised = {'parallel_assessments': [], 'response_error': 'invalid_model_response'}
        review_calls.append({"execution_id": eid, "input": payload, "response": revised})
        items = revised.get("parallel_assessments")
        if isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict) and items[0].get("execution_id") == eid:
            by_id[eid] = items[0]
    final = [by_id[x["execution_id"]] for x in observed if x["execution_id"] in by_id]
    issues, warnings, invalid = _validate(final, observed, visible)
    result["parallel_review_calls"] = review_calls
    result["parallel_followup_response"] = {"parallel_assessments": final}
    result["parallel_assessment_issues"] = issues
    result["parallel_evidence_warnings"] = warnings
    result["parallel_relation_validation"] = (
        "INVALID_OUTPUT" if issues else "NEEDS_REVIEW" if warnings else "CONSISTENT_WITH_EXTRACTED_FACTS")
    result["invalid_parallel_citation_ids"] = invalid
    # Invalid follow-up entries must not erase an otherwise usable analysis.
    # Keep each independently verified assessment; never strip a bad citation
    # and preserve the unsupported relation it was meant to establish.
    if issues:
        result['withheld_parallel_assessments'] = final
        final = [item for item in final if isinstance(item, dict) and
                 not _validate([item], [x for x in observed if x['execution_id'] == item.get('execution_id')], visible)[0]
                 and isinstance(item.get('reason'), str) and 0 < len(item['reason'].strip()) <= 4000]
        result['answer'].setdefault('limitations', []).append('다른 실행과의 관련성 검토 중 검증하지 못한 항목을 제외했습니다. 누락된 항목을 무관하거나 복구된 것으로 판단하지 않습니다.')
    result["answer"]["parallel_assessments"] = final
    cited = {eid for item in final for key in ("signal_event_ids", "supporting_event_ids", "counter_event_ids")
             for eid in item.get(key, []) if type(eid) is int}
    known = {x["event_id"] for x in result["sources"]}
    for eid in sorted((cited & visible) - known):
        row = tools.db.execute("SELECT source_file,source_line,module,ts FROM events WHERE id=?", (eid,)).fetchone()
        result["sources"].append({"event_id": eid, "source_file": row[0], "source_line": row[1],
                                  "source_module": row[2], "ts": row[3]})
    result["sources"].sort(key=lambda x: x["event_id"])
    result["api_calls"] = CALL_USAGE.copy()
    if reconcile_answer(result) and result["status"] == "VALID_CITATIONS":
        result["status"] = "INCONSISTENT_FINAL_ANSWER"
    result["signal_lifecycles"] = observe_lifecycles(tools, result)
    resolve_first_signal(tools, result)
    validate_attribution(tools, result)
    from .partial_output import issues as output_issues, retain_valid_parts
    source_ids = {row['event_id'] for row in result['sources']}
    remaining = output_issues(result['answer'], source_ids, tools.incident['kind'])
    if remaining:
        result['post_review_partial_result'] = retain_valid_parts(
            result['answer'], source_ids, tools.incident['kind'], result.get('selected_observation'))
        rejected = set((result.get('post_review_partial_result') or {}).get('rejected_lead_ids', []))
        result['answer']['parallel_assessments'] = [item for item in result['answer'].get('parallel_assessments', [])
            if not rejected.intersection([*item['signal_event_ids'], *item['supporting_event_ids'], *item['counter_event_ids']])]
    result["answer"]["cause_candidates"] = build_cause_candidates(result)
    from .selected_observation import align_deviation_conclusion
    align_deviation_conclusion(result)
    # Reconciliation may modify findings after the first model-answer check.
    # Keep Toby's publication status aligned with the public finding contract.
    from .incident_analyzer import _schema_issues
    result["post_review_schema_issues"] = _schema_issues(result["answer"])
    if result["post_review_schema_issues"] and result["status"] == "VALID_CITATIONS":
        result["status"] = "INVALID_SCHEMA"
    return result
