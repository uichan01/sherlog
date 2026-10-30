"""Merge Toby's first answer and its parallel review into one public answer."""
from __future__ import annotations

from copy import deepcopy


RELATION = {
    "linked_candidate": "plausible",
    "separate_or_recovered": "not_established",
    "not_established": "not_established",
}


def reconcile_answer(result: dict) -> list[str]:
    """Update all public fields derived from the parallel review.

    The first-stage answer is retained for audit. This reconciles reported
    observations; it does not certify a physical cause or reinterpret raw logs.
    """
    answer = result["answer"]
    result["pre_reconciliation_answer"] = deepcopy(answer)
    raw = {x["id"]: x for x in result["parallel_followup_input"]["raw_events"]}
    known = {x["event_id"]: x for x in result.get("sources", [])}
    findings = answer.get("findings")
    if not isinstance(findings, list):
        findings = []
        answer["findings"] = findings
    by_event = {x.get("event_id"): x for x in findings if isinstance(x, dict)}
    issues: list[str] = []
    for assessment in answer.get("parallel_assessments", []):
        relation = RELATION.get(assessment.get("relation"))
        if relation is None:
            issues.append("unknown_parallel_relation")
            continue
        recovery = assessment.get("recovery_status", "unknown")
        support = [x for x in assessment.get("supporting_event_ids", [])
                   if type(x) is int and x in known]
        counter = [x for x in assessment.get("counter_event_ids", [])
                   if type(x) is int and x in known]
        for event_id in assessment.get("signal_event_ids", []):
            if type(event_id) is not int or event_id not in known:
                issues.append(f"parallel_signal_missing_source:{event_id}")
                continue
            observation = raw.get(event_id)
            if observation is None:
                issues.append(f"parallel_signal_missing_raw:{event_id}")
                continue
            finding = by_event.get(event_id)
            if finding is None:
                finding = {"event_id": event_id}
                findings.append(finding)
                by_event[event_id] = finding
            finding.update({
                "evidence_event_ids": [x for x in support if x != event_id],
                "counter_event_ids": [x for x in counter if x != event_id],
                "observation_status": "directly_observed",
                "incident_relation": relation,
                "recovery_status": recovery,
                "description": observation["message"],
                "relation_reason": assessment.get("reason", ""),
            })
    roles = answer.get("roles")
    if not isinstance(roles, dict):
        roles = {}
        answer["roles"] = roles
    roles["parallel_context_event_ids"] = sorted({eid for item in answer.get("parallel_assessments", [])
                                                   for eid in item.get("signal_event_ids", [])
                                                   if type(eid) is int and eid in known},
                                                  key=lambda eid: (known[eid]["ts"], eid))
    # A candidate lead is the most useful representative of that candidate;
    # it is not necessarily the first abnormal observation. Preserve the
    # first-stage signal unless the parallel review supplies an earlier,
    # explicitly linked and unrecovered signal that the first stage had not
    # incorporated. Do not promote mere time overlap or a recovered warning.
    first = roles.get("first_observed_signal_id")
    linked_signals = [event_id for item in answer.get("parallel_assessments", [])
                      if item.get("relation") == "linked_candidate"
                      and item.get("recovery_status") != "recovered"
                      for event_id in item.get("signal_event_ids", [])
                      if type(event_id) is int and event_id in raw and event_id in known]
    if linked_signals:
        earliest_linked = min(linked_signals, key=lambda eid: (known[eid]["ts"], eid))
        if first is None or (type(first) is int and first in known and
                             (known[earliest_linked]["ts"], earliest_linked) <
                             (known[first]["ts"], first)):
            roles["first_observed_signal_id"] = earliest_linked
    for item in answer.get("parallel_assessments", []):
        expected = RELATION.get(item.get("relation"))
        for event_id in item.get("signal_event_ids", []):
            finding = by_event.get(event_id)
            if finding and (finding.get("incident_relation") != expected or
                            finding.get("recovery_status") != item.get("recovery_status")):
                issues.append(f"parallel_finding_disagrees:{event_id}")
    result["answer_consistency_issues"] = sorted(set(issues))
    return result["answer_consistency_issues"]
