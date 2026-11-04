"""Validate observed event roles without claiming a physical root cause.

The validator can confirm event identity, execution membership, cited support,
and a recorded measurement/target pair. It cannot prove that an earlier
measurement physically caused a later failure.
"""
from __future__ import annotations

from copy import deepcopy
import re


LOW = re.compile(r"\b(below|under|lower|low|less than)\b", re.I)
HIGH = re.compile(r"\b(above|over|upper|high|greater than)\b", re.I)
TARGET = re.compile(r"\b(setpoint|set point|target|desired|expected|requested|commanded)\b", re.I)


def _paired_reading(tools, event_id: int) -> dict | None:
    """Read a cited raw row even if it was outside the bounded initial facts."""
    rows = tools.db.execute(
        "SELECT metric,value,unit FROM readings WHERE event_id=?", (event_id,)
    ).fetchall()
    targets = [x for x in rows if TARGET.search(x["metric"])]
    measured = [x for x in rows if not TARGET.search(x["metric"])]
    if len(targets) != 1 or len(measured) != 1 or targets[0]["unit"] != measured[0]["unit"]:
        return None
    if targets[0]["value"] == measured[0]["value"]:
        return None
    return {"event_id": event_id, "measured_value": measured[0]["value"],
            "target_value": targets[0]["value"]}


def _direction_matches(error_message: str, pair: dict) -> bool:
    measured = pair["measured_value"]
    target = pair["target_value"]
    return ((measured < target and bool(LOW.search(error_message))) or
            (measured > target and bool(HIGH.search(error_message))))


def _row(tools, event_id):
    if type(event_id) is not int:
        return None
    return tools.db.execute(
        "SELECT id,ts,pm,kind,module,execution_id,process_id,step_id,message "
        "FROM events WHERE id=?", (event_id,)
    ).fetchone()


def _direct_findings(tools, answer):
    found = []
    for finding in answer.get("findings", []):
        if not isinstance(finding, dict):
            continue
        row = _row(tools, finding.get("event_id"))
        if (row is not None and row["pm"] == tools.anchor["pm"] and
                row["process_id"] in (None, tools.process_id) and
                row["ts"] <= tools.anchor["ts"] and
                row["kind"] in ("error", "alarm") and
                finding.get("incident_relation") in ("direct_log_link", "plausible")):
            found.append((finding, row))
    return found


def _abnormal_basis(tools, row, findings, direct) -> str | None:
    if row is None:
        return None
    if row['kind'] in ('error', 'alarm', 'warning'):
        return 'explicit_log_signal'
    if any(item['outside_normal_range'] for item in tools.normal_comparisons(row)):
        return 'event_step_normal_range_deviation'
    pair = _paired_reading(tools, row['id'])
    if pair and any(row['execution_id'] == error['execution_id']
                    and row['id'] in finding.get('evidence_event_ids', [])
                    and _direction_matches(error['message'], pair) for finding, error in direct):
        return 'cited_measurement_target_difference_matching_error'
    # Unfamiliar text may have no numeric/keyword rule. Preserve a separately
    # described model finding as unverified interpretation, not code-proven
    # abnormality. Supporting context alone is never enough.
    own = findings.get(row['id'], {})
    if (row['kind'] not in ('run', 'end', 'step_start') and own.get('description')
            and own.get('incident_relation') in ('plausible', 'direct_log_link')):
        return 'model_described_abnormality_not_independently_verified'
    return None


def validate_attribution(tools, result: dict) -> dict:
    """Check and conservatively repair the first-signal role.

    A paired reading may precede a directly recorded error. It is eligible
    only when the model cited it for that error, both events share the same
    execution, and the raw reading was visible. A free-standing baseline
    deviation in another Step/module remains a separate observation.
    """
    answer = result["answer"]
    roles = answer.get("roles") or {}
    first_id = roles.get("first_observed_signal_id")
    last_id = roles.get("last_observed_event_id")
    direct = _direct_findings(tools, answer)
    visible = set(result.get("final_input_raw_event_ids", []))
    visible.update(x["id"] for x in result.get("parallel_followup_input", {}).get("raw_events", []))
    paired = {x["event_id"]: x for x in
              tools.last_facts.get("paired_measurement_target_differences", [])}
    linked_parallel = {event_id for assessment in answer.get("parallel_assessments", [])
                       if assessment.get("relation") == "linked_candidate"
                       and assessment.get("recovery_status") != "recovered"
                       for event_id in assessment.get("signal_event_ids", [])}
    first_row = _row(tools, first_id)
    findings_by_id = {f.get('event_id'): f for f in answer.get('findings', []) if isinstance(f, dict)}
    abnormal_basis = _abnormal_basis(tools, first_row, findings_by_id, direct)
    support_ids = {eid for finding, _ in direct
                   for eid in finding.get("evidence_event_ids", [])
                   if type(eid) is int}
    direct_ids = {row["id"] for _, row in direct}
    link_supported = (
        first_id is None or
        (first_id in visible and first_id in linked_parallel) or
        (first_row is not None and first_id in visible and
         first_row["process_id"] == tools.process_id and
         (first_id in direct_ids or first_id in support_ids or
          (first_row["kind"] in ("error", "alarm", "warning")) or
          any(first_row["execution_id"] is not None and
              first_row["execution_id"] == row["execution_id"]
              for _, row in direct)))
    )
    supported = first_id is None or (link_supported and abnormal_basis is not None)
    # Reject only a narrow, demonstrably unlinked case: a baseline outlier
    # from another Step/module that no direct error cites. Other cross-Step
    # signals remain uncertain, not automatically excluded.
    deviation_ids = {x["event_id"] for x in
                     tools.last_facts.get("normal_range_deviations", [])}
    cross_step_outlier = (
        first_row is not None and first_id in deviation_ids and
        first_id not in support_ids and first_id not in linked_parallel and
        bool(direct) and all(
            first_row["step_id"] != row["step_id"] and
            first_row["module"] != row["module"] for _, row in direct)
    )
    # A cited same-execution reading with a measured/target pair is a
    # stronger *observed signal* than its later explicit ERROR. This is not a
    # universal numeric threshold or a physical-cause assertion.
    eligible = []
    for finding, error in direct:
        if error["id"] in visible:
            eligible.append((error["ts"], error["id"], "direct_error"))
        for eid in finding.get("evidence_event_ids", []):
            pair = paired.get(eid) or _paired_reading(tools, eid)
            if pair is None or eid not in visible or not _direction_matches(
                    error["message"], pair):
                continue
            reading = _row(tools, eid)
            if (reading is not None and reading["pm"] == tools.anchor["pm"] and
                    reading["process_id"] in (None, tools.process_id) and
                    reading["execution_id"] is not None and
                    reading["execution_id"] == error["execution_id"] and
                    reading["ts"] <= error["ts"]):
                eligible.append((reading["ts"], eid, "cited_same_execution_measured_target_pair"))
    for finding in answer.get('findings', []):
        eid = finding.get('event_id')
        if (eid not in visible or finding.get('incident_relation') not in ('plausible', 'direct_log_link')
                or finding.get('recovery_status') == 'recovered'):
            continue
        row = _row(tools, eid)
        if (row is None or row['process_id'] != tools.process_id or row['ts'] > tools.anchor['ts']
                or result.get('signal_lifecycles', {}).get(eid, {}).get('status') == 'recovered_before_incident'):
            continue
        basis = _abnormal_basis(tools, row, findings_by_id, direct)
        if basis and (eid in linked_parallel or eid in direct_ids or any(
                row['execution_id'] is not None and row['execution_id'] == error['execution_id']
                for _, error in direct)):
            eligible.append((row['ts'], eid, basis))
    eligible.sort()
    replacement = None
    reason = "supported_or_no_direct_error"
    if first_id is not None and cross_step_outlier:
        replacement = eligible[0] if eligible else None
        reason = "cross_step_baseline_outlier_without_link"
    elif first_id is not None and abnormal_basis is None:
        replacement = eligible[0] if eligible else None
        reason = 'first_signal_has_no_abnormal_observation_basis'
    elif first_row is not None and first_id in direct_ids:
        # Only refine the error that the model itself marked as the direct
        # incident link. An earlier plausible finding may be independent.
        lead = next((finding for finding, row in direct
                     if row["id"] == first_id and
                     finding.get("incident_relation") == "direct_log_link"), None)
        lead_pairs = [item for item in eligible
                      if item[2] == "cited_same_execution_measured_target_pair"
                      and lead is not None and item[1] in lead.get("evidence_event_ids", [])]
        if lead_pairs and (lead_pairs[0][0], lead_pairs[0][1]) < (first_row["ts"], first_row["id"]):
            replacement = lead_pairs[0]
            reason = "earlier_cited_same_execution_signal"
    if replacement is not None or (first_id is not None and (cross_step_outlier or abnormal_basis is None)):
        result["pre_attribution_answer"] = deepcopy(answer)
        roles["first_observed_signal_id"] = replacement[1] if replacement else None
        first_id = roles["first_observed_signal_id"]
    tails = {x["last_event_id"] for x in tools.last_facts.get("open_execution_tails", [])}
    cutoff = result.get("incident", {}).get("kind") in ("OPEN_AT_CAPTURE_END", "END_NOT_RECORDED")
    report = {
        "first_signal_original_id": result.get("pre_attribution_answer", answer)
            .get("roles", {}).get("first_observed_signal_id"),
        "first_signal_final_id": first_id,
        "first_signal_changed": result.get("pre_attribution_answer") is not None,
        "first_signal_basis": reason,
        "first_signal_link_supported": link_supported,
        "first_signal_original_abnormality_basis": abnormal_basis,
        "first_signal_original_role_supported": supported,
        "first_signal_final_abnormality_basis": _abnormal_basis(tools, _row(tools, first_id), findings_by_id, direct),
        "cross_step_outlier_without_link": cross_step_outlier,
        "last_observed_event_id": last_id,
        "last_observed_matches_open_tail": last_id in tails if cutoff else None,
        "cutoff_first_signal_null": first_id is None if cutoff else None,
        "note": "Execution/support checks do not prove physical causation.",
    }
    result["attribution_validation"] = report
    # The first-signal role can now cite a previously visible supporting raw
    # event that was not a finding lead. Keep source linking complete.
    known = {x["event_id"] for x in result.get("sources", [])}
    if type(first_id) is int and first_id in visible and first_id not in known:
        row = tools.db.execute(
            "SELECT source_file,source_line,module,ts FROM events WHERE id=?",
            (first_id,)
        ).fetchone()
        if row is not None:
            result["sources"].append({
                "event_id": first_id, "source_file": row[0],
                "source_line": row[1], "source_module": row[2], "ts": row[3],
            })
            result["sources"].sort(key=lambda x: x["event_id"])
    return report
