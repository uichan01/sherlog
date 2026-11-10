"""Toby v3 experiment: a focused, evidence-linked parallel review after Toby."""
from __future__ import annotations

import json

from .incident_analyzer import CALL_USAGE, _json_response
from .incident_analyzer_v2 import analyze_v2
from .llm_tools import event_dict
from .parallel_evidence_tools import InvestigationToolsV3


FOLLOWUP_SYSTEM = """Review parallel execution evidence for one selected incident.
Return a JSON object only: {"parallel_assessments": [...]}.
Return exactly one assessment for each parallel candidate in the user input, in order:
{"execution_id": integer, "signal_event_ids": [integers],
 "supporting_event_ids": [integers], "counter_event_ids": [integers],
 "relation": "linked_candidate|separate_or_recovered|not_established",
 "recovery_status": "recovered|not_observed|unknown", "reason": "Korean sentence"}.
Copy execution_id and signal_event_ids exactly from each candidate. Cite only raw
event IDs in the user input. A shared identifier in failed messages on two modules
supports a possible link, never a proven physical cause. A different identifier
or an explicit same-request recovery is counterevidence. The same number under
different identifier names is not a shared identifier. Time overlap alone leaves
the relation not_established. For a recovered warning on a different request,
use separate_or_recovered and recovery_status recovered. If the same request later
fails after a recovery, report the recovery and explain that the later relation
remains uncertain. Do not infer a hardware fault.
"""


def semantic_issues(expected: dict, assessment: dict) -> list[str]:
    """Flag claims that need review against deterministic log comparisons.

    This checks evidence consistency, not whether an observed link caused the
    incident. A missing shared ID does not rule out a semantic log link.
    """
    issues = []
    relation = assessment.get("relation")
    recovery_status = assessment.get("recovery_status")
    links = expected["shared_identifier_links"]
    different = expected["different_identifiers"]
    recovery_ids = {x["event_id"] for x in expected["recovery_observations"]}
    counter_values = assessment.get("counter_event_ids")
    support_values = assessment.get("supporting_event_ids")
    counter_ids = set(counter_values) if isinstance(counter_values, list) and all(
        type(x) is int for x in counter_values) else set()
    support_ids = set(support_values) if isinstance(support_values, list) and all(
        type(x) is int for x in support_values) else set()
    if relation == "linked_candidate" and not links:
        issues.append("link_claim_without_shared_identifier")
    if relation == "linked_candidate" and not support_ids:
        issues.append("link_claim_without_supporting_citation")
    if relation == "linked_candidate" and different:
        issues.append("link_claim_with_different_identifiers")
    if links and relation == 'not_established' and not support_ids and not counter_ids:
        issues.append('observed_identifier_link_not_addressed_by_citations')
    linked_focus_ids = {item["focus_event_id"] for item in links}
    if relation == "linked_candidate" and linked_focus_ids & counter_ids:
        issues.append("shared_identifier_focus_event_used_as_counter")
    if recovery_ids and recovery_status != "recovered":
        issues.append("observed_recovery_not_reported")
    if recovery_status == "recovered" and not recovery_ids:
        issues.append("recovery_claim_without_observed_record")
    if recovery_ids and not recovery_ids.issubset(counter_ids):
        issues.append("recovery_record_missing_from_counterevidence")
    if recovery_ids & support_ids:
        issues.append("recovery_record_used_as_link_support")
    return issues


def _followup_input(tools: InvestigationToolsV3, first_answer: dict, *, max_raw_events=48) -> dict:
    candidates = tools.last_facts.get("parallel_relation_evidence", [])
    ids = set()
    for item in candidates:
        ids.update(item["signal_event_ids"])
        ids.update(x["event_id"] for x in item["recovery_observations"])
        for link in item["shared_identifier_links"]:
            ids.add(link["parallel_event_id"])
            ids.add(link["focus_event_id"])
    ids.update(x["event_id"] for x in tools.last_facts["normal_range_deviations"])
    ids.update(x["event_id"] for x in tools.last_facts["explicit_signals"])
    primary = first_answer.get("primary_event_id")
    if type(primary) is int:
        ids.add(primary)
    # The direct error on the aborted function matters even without shared IDs.
    focus_ids = {item["focus_execution_id"] for item in candidates}
    for execution_id in focus_ids:
        rows = tools.db.execute("""SELECT * FROM events WHERE execution_id=?
            AND kind IN ('error','alarm','warning') ORDER BY ts,id LIMIT 8""",
            (execution_id,)).fetchall()
        ids.update(row["id"] for row in rows)
    rows = [tools.db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
            for event_id in sorted(ids)]
    rows = [row for row in rows if row is not None]
    rows.sort(key=lambda row: (row["ts"], row["id"]))
    if len(rows) > max_raw_events:
        raise ValueError("parallel follow-up evidence budget exceeded; partition candidates")
    return {"incident": tools.incident,
            "first_analysis": {"primary_event_id": primary,
                               "physical_cause_confirmed": first_answer.get("physical_cause_confirmed")},
            "parallel_candidates": candidates,
            "raw_events": [event_dict(row) for row in rows],
            "instruction": "Assess observed cross-execution evidence; do not copy the first analysis conclusion."}


def analyze_v3(tools: InvestigationToolsV3, *, base_url: str | None, model: str | None,
               dry_run: bool = False, rounds: int = 10) -> dict:
    result = analyze_v2(tools, base_url=base_url, model=model, dry_run=dry_run, rounds=rounds)
    result["strategy"] = "Toby-v3-parallel-followup"
    if dry_run:
        return result
    expected = {x["execution_id"]: x for x in tools.last_facts.get("parallel_relation_evidence", [])}
    followup = _followup_input(tools, result["answer"])
    result["parallel_followup_input"] = followup
    if expected:
        response = _json_response(base_url, model, FOLLOWUP_SYSTEM,
                                  json.dumps(followup, ensure_ascii=False), max_tokens=1500)
    else:
        response = {"parallel_assessments": []}
    result["parallel_followup_response"] = response
    result["api_calls"] = CALL_USAGE.copy()
    assessments = response.get("parallel_assessments")
    issues = []
    if not isinstance(assessments, list):
        assessments = []
        issues.append("parallel_assessments_missing_or_invalid")
    by_execution = {}
    cited = set()
    evidence_warnings = []
    for assessment in assessments:
        if not isinstance(assessment, dict) or type(assessment.get("execution_id")) is not int:
            issues.append("assessment_execution_id_invalid")
            continue
        eid = assessment["execution_id"]
        if eid in by_execution:
            issues.append("duplicate_parallel_assessment")
        by_execution[eid] = assessment
        if eid not in expected:
            issues.append("unknown_parallel_execution_id")
        if assessment.get("relation") not in (
            "linked_candidate", "separate_or_recovered", "not_established"
        ):
            issues.append(f"invalid_parallel_relation:{eid}")
        if assessment.get("recovery_status") not in ("recovered", "not_observed", "unknown"):
            issues.append(f"invalid_parallel_recovery:{eid}")
        for key in ("signal_event_ids", "supporting_event_ids", "counter_event_ids"):
            values = assessment.get(key)
            if not isinstance(values, list) or any(type(x) is not int for x in values):
                issues.append(f"invalid_{key}:{eid}")
            else:
                cited.update(values)
        if eid in expected and assessment.get("signal_event_ids") != expected[eid]["signal_event_ids"]:
            issues.append(f"parallel_signal_ids_mismatch:{eid}")
        if eid in expected:
            evidence_warnings.extend(f"{name}:{eid}" for name in semantic_issues(expected[eid], assessment))
    if set(by_execution) != set(expected):
        issues.append("parallel_execution_coverage_mismatch")
    visible = {x["id"] for x in followup["raw_events"]}
    invalid = sorted(cited - visible)
    if invalid:
        issues.append("parallel_event_id_not_in_followup_raw_input")
    result["parallel_assessment_issues"] = sorted(set(issues))
    result["parallel_evidence_warnings"] = sorted(set(evidence_warnings))
    result["parallel_relation_validation"] = (
        "INVALID_OUTPUT" if issues else "NEEDS_REVIEW" if evidence_warnings else "CONSISTENT_WITH_EXTRACTED_FACTS")
    result["invalid_parallel_citation_ids"] = invalid
    result["answer"]["parallel_assessments"] = assessments
    known = {item["event_id"] for item in result["sources"]}
    for event_id in sorted((cited & visible) - known):
        row = tools.db.execute("SELECT source_file,source_line,module,ts FROM events WHERE id=?",
                               (event_id,)).fetchone()
        result["sources"].append({"event_id": event_id, "source_file": row[0],
                                  "source_line": row[1], "source_module": row[2], "ts": row[3]})
    result["sources"].sort(key=lambda x: x["event_id"])
    if issues and result["status"] == "VALID_CITATIONS":
        result["status"] = "INVALID_PARALLEL_ASSESSMENT"
    return result
