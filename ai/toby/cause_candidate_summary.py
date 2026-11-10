"""Present multiple evidence-linked investigation candidates without fake probabilities."""
from __future__ import annotations


def build_cause_candidates(analysis: dict) -> list[dict]:
    """Summarize direct failures and plausible preceding signals.

    Evidence strength describes the *stated log relationship*, never the
    probability of a physical root cause. Existing findings and parallel
    assessments remain available for observations excluded from this list.
    """
    answer = analysis.get("answer") or {}
    known = {row["event_id"] for row in analysis.get("sources", [])}
    assessments = answer.get("parallel_assessments") or []
    lifecycles = analysis.get("signal_lifecycles") or {}
    parallel_signals = {event_id for item in assessments
                        for event_id in item.get("signal_event_ids", [])}
    candidates = []
    observation_only = set((analysis.get('incident_interpretation') or {}).get('observation_only_event_ids', []))

    for finding in answer.get("findings") or []:
        event_id = finding.get("event_id")
        if type(event_id) is not int or event_id not in known or event_id in parallel_signals or event_id in observation_only:
            continue
        lifecycle_status = lifecycles.get(event_id, {}).get("status")
        if (lifecycle_status == "recovered_before_incident" or
                (finding.get("recovery_status") == "recovered" and
                 lifecycle_status not in ("recurred_after_recovery",
                                          "possible_recurrence_same_execution"))):
            continue
        relation = finding.get("incident_relation")
        if relation not in ("direct_log_link", "plausible"):
            continue
        support = [x for x in finding.get("evidence_event_ids", [])
                   if type(x) is int and x in known]
        candidates.append({
            "candidate_id": f"direct:{event_id}",
            "role": "direct_failure" if relation == "direct_log_link" else "other_observation",
            "lead_event_id": event_id,
            "supporting_event_ids": support,
            "counter_event_ids": [],
            "incident_relation": relation,
            "evidence_strength": "high" if relation == "direct_log_link" and
                                 finding.get("observation_status") == "directly_observed" else "low",
            "evidence_strength_basis": (
                "로그에 기록된 직접 오류와 사건의 연결 근거" if relation == "direct_log_link"
                else "관련 가능성은 있으나 직접 연결 근거는 제한적"),
            "physical_cause_status": "not_confirmed",
            "description": finding.get("description", ""),
        })

    warning_executions = {int(text.rsplit(":", 1)[-1]) for text in
                          analysis.get("parallel_evidence_warnings", [])
                          if text.rsplit(":", 1)[-1].isdigit()}
    for item in assessments:
        if item.get("relation") != "linked_candidate":
            continue
        eid = item.get("execution_id")
        signals = [x for x in item.get("signal_event_ids", []) if type(x) is int and x in known]
        support = [x for x in item.get("supporting_event_ids", []) if type(x) is int and x in known]
        counter = [x for x in item.get("counter_event_ids", []) if type(x) is int and x in known]
        if not signals or not support:
            continue
        review = eid in warning_executions or bool(analysis.get("parallel_assessment_issues"))
        candidates.append({
            "candidate_id": f"parallel:{eid}",
            "role": "preceding_signal",
            "lead_event_id": signals[0],
            "supporting_event_ids": support,
            "counter_event_ids": counter,
            "incident_relation": "linked_candidate",
            "evidence_strength": "low" if review or item.get("recovery_status") == "recovered" else "medium",
            "evidence_strength_basis": (
                "근거 검증 경고 또는 복구 기록이 있어 추가 확인 필요" if review or item.get("recovery_status") == "recovered"
                else "병렬 실행과 사건에 연결 가능한 원문 근거가 있음; 인과관계는 미확정"),
            "physical_cause_status": "not_confirmed",
            "description": item.get("reason", ""),
        })
    return candidates
