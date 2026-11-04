"""Toby v4: neutral observations, evidence-first relation, targeted review."""
from __future__ import annotations

import json

from .incident_analyzer import CALL_USAGE, _json_response
from .incident_analyzer_v2 import analyze_v2
from .cause_candidate_summary import build_cause_candidates
from .answer_reconciliation import reconcile_answer
from .signal_lifecycle import observe_lifecycles, resolve_first_signal
from .attribution_validation import validate_attribution
from .parallel_evidence_analyzer import _followup_input, semantic_issues
from .parallel_evidence_tools import InvestigationToolsV3
from .review_context import build_review_input


FOLLOWUP_SYSTEM = """Review observed parallel executions for one selected incident.
The input lists observations, not proposed causes. Explore the supplied raw events
and computed comparisons. Decide the relationship only after choosing evidence.
Return JSON only: {"parallel_assessments": [objects]} with exactly one object per
observed_parallel_executions entry, in order. Each object has:
execution_id (integer), signal_event_ids (copy exactly), supporting_event_ids
(raw IDs directly supporting a relationship), counter_event_ids (raw IDs that
weaken the relationship, including observed recovery), relation
(linked_candidate|separate_or_recovered|not_established), recovery_status
(recovered|not_observed|unknown), reason (Korean sentence).

Compare identifier KEY and VALUE, not a bare number. An alarm_code is not a
request_id. A shared key+value in messages on two modules supports only a
possible link, not physical causation. A different request ID or a recovery
weakens the proposed link. Time overlap and same Process alone do not link
executions. A link without a shared identifier is possible only if raw text
explicitly describes a cross-module connection; cite that text and explain it.
If no link is observed, use not_established. If a different request's warning
recovered, use separate_or_recovered. If the same request recovered before a
later failure, preserve the recovery as counterevidence and state uncertainty.
Never cite a recovery as supporting a failure link. Cite only visible raw IDs.

These entries may include earlier executions discovered during search, not only
functions whose lifetimes overlap. Review the retained search memory and the
per-event normal comparisons, including earlier Steps. A comparison against a
different Step's reference is invalid. First retained evidence is not necessarily
the true onset, and missing coverage is not evidence of no recovery.

Judge three separate questions: what abnormality was observed, what raw evidence
connects it to the selected incident, and whether a physical cause is confirmed.
linked_candidate means an investigation candidate with a supported POSSIBLE
relationship; it does not mean proven physical causation. Lack of physical proof
alone is not a reason for not_established. A shared identifier alone also does not
force linked_candidate: evaluate the meaning of the messages, chronology,
condition-matched deviations, recovery and conflicting identifiers. Cite both
ends of a proposed link and retain counterevidence. Never infer hardware failure.
"""


REVIEW_SYSTEM = """Review ONE parallel assessment against the raw events and
computed comparisons. The issues are consistency warnings, not a claim about
physical cause. Return JSON only with a single corrected assessment under
"parallel_assessments". Copy execution_id and signal_event_ids exactly.
Use the same fields and allowed values as the prior assessment. Check key+value
identity, recovery chronology, support versus counter IDs. A physical cause
cannot be inferred from time overlap or shared identifier alone.
linked_candidate denotes a possible incident relationship, not proof of physical
causation. Lack of physical proof alone does not refute an observed possible link.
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
        for key in ("signal_event_ids", "supporting_event_ids", "counter_event_ids"):
            values = item.get(key)
            if not isinstance(values, list) or any(type(x) is not int for x in values):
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
               model: str | None, dry_run: bool = False, rounds: int = 5,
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
        response = _json_response(base_url, model, FOLLOWUP_SYSTEM,
                                  json.dumps(followup, ensure_ascii=False), max_tokens=1500)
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
        raw_ids = set(obs["signal_event_ids"])
        raw_ids.update(x["event_id"] for x in obs["recovery_observations"])
        for link in obs["shared_identifier_links"]:
            raw_ids.update((link["parallel_event_id"], link["focus_event_id"]))
        raw_ids.update(x["id"] for x in followup["raw_events"] if x["execution_id"] == obs["focus_execution_id"])
        payload = {"observed_execution": obs, "previous_assessment": by_id.get(eid),
                   "validation_issues": related or issues,
                   "raw_events": followup["raw_events"],
                   "normal_comparisons": followup['normal_comparisons'],
                   "search_memory": followup['search_memory'],
                   "search_history": followup['search_history'],
                   "review_coverage": followup['review_coverage']}
        revised = _json_response(base_url, model, REVIEW_SYSTEM,
                                 json.dumps(payload, ensure_ascii=False), max_tokens=650)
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
    if issues and result["status"] == "VALID_CITATIONS":
        result["status"] = "INVALID_PARALLEL_ASSESSMENT"
    if reconcile_answer(result) and result["status"] == "VALID_CITATIONS":
        result["status"] = "INCONSISTENT_FINAL_ANSWER"
    result["signal_lifecycles"] = observe_lifecycles(tools, result)
    resolve_first_signal(tools, result)
    validate_attribution(tools, result)
    result["answer"]["cause_candidates"] = build_cause_candidates(result)
    return result
