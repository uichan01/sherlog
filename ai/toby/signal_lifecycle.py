"""Observed recovery chronology and evidence-backed first-signal validation.

Recovery is a log observation, not proof of hardware health or causality.
"""
from __future__ import annotations

from copy import deepcopy
import re


RECOVERY = re.compile(r"\b(recovered|restored|cleared|normalized|normalised|retry\s+success|ready)\b", re.I)
NEGATED = re.compile(r"\b(not|never|failed\s+to)\s+(?:be\s+)?(?:recovered|restored|cleared|ready)\b", re.I)
IDENTIFIER = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*(?:_id|_no|_number))\s*[:=]\s*([A-Za-z0-9_.-]+)", re.I)


def _identifiers(message: str) -> set[tuple[str, str]]:
    return {(key.lower(), value.lower()) for key, value in IDENTIFIER.findall(message or "")}


def _recovery(message: str) -> bool:
    return bool(RECOVERY.search(message or "") and not NEGATED.search(message or ""))


def _matching_request(first: str, later: str) -> bool:
    left, right = _identifiers(first), _identifiers(later)
    return not left or not right or bool(left & right)


def classify_signal_ids(tools, ids) -> dict[int, dict]:
    """Classify selected signals using same-execution events up to anchor."""
    ids = {x for x in ids if type(x) is int}
    output: dict[int, dict] = {}
    for event_id in ids:
        row = tools.db.execute("SELECT id,ts,module,message,execution_id FROM events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            continue
        recovery_id = event_id if _recovery(row["message"]) else None
        recurrence_id = None
        recurrence_basis = None
        if row["execution_id"] is not None:
            later = tools.db.execute("""SELECT id,ts,kind,message FROM events
                WHERE execution_id=? AND (ts>? OR (ts=? AND id>?)) AND ts<=?
                ORDER BY ts,id""", (row["execution_id"], row["ts"], row["ts"], event_id,
                                     tools.anchor["ts"])).fetchall()
            for item in later:
                if not _matching_request(row["message"], item["message"]):
                    continue
                if _recovery(item["message"]):
                    recovery_id = item["id"]
                    recurrence_id = None
                    recurrence_basis = None
                elif recovery_id is not None and item["kind"] in ("error", "alarm", "warning"):
                    recurrence_id = item["id"]
                    left, right = _identifiers(row["message"]), _identifiers(item["message"])
                    recurrence_basis = ("matching_identifier" if left and right and left & right else
                                        "same_execution_only")
        status = ("recurred_after_recovery" if recurrence_id is not None and
                  recurrence_basis == "matching_identifier" else
                  "possible_recurrence_same_execution" if recurrence_id is not None else
                  "recovered_before_incident" if recovery_id is not None else "not_observed")
        output[event_id] = {"status": status, "recovery_event_id": recovery_id,
                            "recurrence_event_id": recurrence_id,
                            "recurrence_basis": recurrence_basis,
                            "basis": "same_execution_message_chronology_not_causal_proof"}
    return output


def observe_lifecycles(tools, result: dict) -> dict[int, dict]:
    answer = result.get("answer", {})
    ids = {x.get("event_id") for x in answer.get("findings", []) if isinstance(x, dict)}
    ids.add(answer.get("roles", {}).get("first_observed_signal_id"))
    ids.update(x.get("event_id") for x in tools.last_facts.get("explicit_signals", []))
    return classify_signal_ids(tools, ids)


def resolve_first_signal(tools, result: dict) -> None:
    """Repair a recovered/unrelated first signal using cited relevant raw evidence."""
    answer = result["answer"]
    roles = answer.get("roles") or {}
    old = roles.get("first_observed_signal_id")
    lifecycle = result.get("signal_lifecycles", {})
    by_id = {f.get("event_id"): f for f in answer.get("findings", []) if isinstance(f, dict)}
    first_finding = by_id.get(old, {})
    old_status = lifecycle.get(old, {}).get("status")
    recovered = old_status == "recovered_before_incident"
    unrelated = first_finding.get("incident_relation") in ("not_established", "unrelated")
    recurrence_possible = old_status in ("recurred_after_recovery", "possible_recurrence_same_execution")
    llm_recovered = first_finding.get("recovery_status") == "recovered" and not recurrence_possible
    if not (recovered or unrelated or llm_recovered):
        result["first_signal_resolution"] = {"changed": False, "reason": "no_recovered_or_unrelated_first_signal"}
        return
    result["pre_first_signal_resolution_answer"] = deepcopy(answer)
    paired = {x["event_id"] for x in tools.last_facts.get("paired_measurement_target_differences", [])}
    visible = set(result.get("final_input_raw_event_ids", []))
    visible.update(x["id"] for x in result.get("parallel_followup_input", {}).get("raw_events", []))
    eligible = []
    for finding in answer.get("findings", []):
        if finding.get("incident_relation") not in ("direct_log_link", "plausible"):
            continue
        finding_status = lifecycle.get(finding.get("event_id"), {}).get("status")
        if (finding.get("recovery_status") == "recovered" and
                finding_status not in ("recurred_after_recovery", "possible_recurrence_same_execution")):
            continue
        for event_id in [finding.get("event_id"), *finding.get("evidence_event_ids", [])]:
            if type(event_id) is not int or event_id not in visible:
                continue
            event_status = lifecycle.get(event_id, {}).get("status")
            if event_status == "recovered_before_incident":
                continue
            # A supporting ID may also have its own finding that marks it as
            # recovered or unrelated. Do not reintroduce it through a later
            # finding unless a recurrence is observed for that same event.
            own_finding = by_id.get(event_id, {})
            if own_finding.get("incident_relation") in ("not_established", "unrelated"):
                continue
            if (own_finding.get("recovery_status") == "recovered" and
                    event_status not in ("recurred_after_recovery", "possible_recurrence_same_execution")):
                continue
            row = tools.db.execute("SELECT id,ts,kind,execution_id FROM events WHERE id=?", (event_id,)).fetchone()
            # A baseline-range difference in a supporting row is not by itself
            # evidence that it was the first signal of this failure. The LLM
            # must promote such a row to its own relevant finding first.
            # An event cited only as support, with no execution assignment,
            # has no established relation to this incident. Require an
            # independent finding before promoting it as the first signal.
            independently_assessed = event_id == finding.get("event_id") or event_id in by_id
            if row and row["execution_id"] is None and not independently_assessed:
                continue
            if row and (row["kind"] in ("error", "alarm", "warning") or
                        event_id in paired or independently_assessed):
                eligible.append((row["ts"], event_id))
    new = min(eligible)[1] if eligible else None
    roles["first_observed_signal_id"] = new
    result["first_signal_resolution"] = {"changed": new != old, "previous_event_id": old,
                                         "resolved_event_id": new,
                                         "reason": "earliest_relevant_unrecovered_cited_observation" if new else
                                                   "no_eligible_visible_observation"}
