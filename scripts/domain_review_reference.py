"""Executable domain decisions for Jira -22; not a product execution engine.

Authorization records user acceptance/delegation, never invented peer approval.
Standard library only so CI can check Word/Markdown parity without Office.
"""
from __future__ import annotations

import json
import hashlib
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PACKET = ROOT / "docs/requirements/DOMAIN_REVIEW_CASES.json"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
PAIRING = {"paired", "missing_end", "duplicate_run", "orphan_end", "range_cut", "boundary_only"}
CLASSIFICATIONS = {"core_error", "anomaly", "related_alarm", "reference_alarm"}


def time_key(value):
    # Local log timestamps are naive; do not invent a timezone or round via float.
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?", value):
        raise ValueError("invalid local timestamp")
    return datetime.fromisoformat(value)


def evaluate(kind, data):
    if kind == "order":
        events = data["events"]
        physical = lambda e: (e["file_id"], e["byte_offset"], e["event_id"])
        timeline = sorted(events, key=lambda e: (time_key(e["ts"]), *physical(e)))
        source = sorted(events, key=physical)
        inversions = [b["event_id"] for a, b in zip(source, source[1:])
                      if a["file_id"] == b["file_id"] and time_key(b["ts"]) < time_key(a["ts"])]
        return {"source_ids": [e["event_id"] for e in source],
                "timeline_ids": [e["event_id"] for e in timeline], "inversion_ids": inversions}
    if kind == "duration":
        if data["pairing_status"] not in PAIRING:
            raise ValueError("invalid pairing status")
        start = data.get("start")
        end = data.get("end")
        boundary = data.get("boundary")
        if data["pairing_status"] in {"range_cut", "orphan_end", "duplicate_run"} or not start:
            return {"duration_ms": None, "method": "unavailable", "null_reason": "incomplete_boundary"}
        if not end and not boundary:
            return {"duration_ms": None, "method": "unavailable", "null_reason": "missing_end"}
        delta = time_key(end or boundary) - time_key(start)
        micros = (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds
        if micros < 0:
            return {"duration_ms": None, "method": "unavailable", "null_reason": "negative_duration"}
        return {"duration_ms": str(Decimal(micros) / 1000),
                "method": "run_end" if end else "boundary_only", "null_reason": None}
    if kind == "timeout":
        if data.get("actual_end"):
            return {"pairing_status": "paired", "candidate": False}
        if data["coverage"] != "observed" or not data["ingestion_complete"]:
            return {"pairing_status": "range_cut", "candidate": False}
        if data.get("boundary_available"):
            return {"pairing_status": "boundary_only", "candidate": False}
        if data["elapsed_ms"] is None or Decimal(str(data["elapsed_ms"])) < 0:
            return {"pairing_status": "missing_end", "candidate": None, "null_reason": "invalid_observation_time"}
        expired = Decimal(str(data["elapsed_ms"])) >= Decimal(str(data["threshold_minutes"])) * 60000
        return {"pairing_status": "missing_end", "candidate": expired}
    if kind == "duplicate":
        # Scope includes verified parent/stream/call identity, never name alone.
        # An End closes the latest open Run (stack), so overlapping runs both pair; a Run left
        # open after a later Run of the same key is a duplicate.
        pending, last = {}, {}
        result = []
        for event in data["events"]:
            key = tuple(event[k] for k in ("job_id", "source_stream", "parent_execution_id", "module", "level", "name"))
            key += (event.get("call_id"),)
            if event["type"] == "run":
                pending.setdefault(key, []).append(event["id"])
                last[key] = event["id"]
            else:
                stack = pending.get(key)
                run = stack.pop() if stack else None
                result.append({"run": run, "end": event["id"], "status": "paired" if run else "orphan_end"})
        result.extend({"run": run, "end": None, "status": "missing_end" if run == last[key] else "duplicate_run"}
                      for key, stack in pending.items() for run in stack)
        return result
    if kind == "metadata":
        values = sorted(set(data["values"]))
        return {"state": "missing" if not values else "confirmed" if len(values) == 1 else "conflict",
                "value": values[0] if len(values) == 1 else None, "evidence_refs": data["evidence_refs"]}
    if kind == "group":
        proof = data["relation_kind"] == "explicit" or (
            data["relation_kind"] == "identity_and_sequence" and data["identity_state"] == "confirmed"
            and data.get("same_stream", False) and not data.get("intervening_proc", True))
        confirmed = (data["same_job_pm"] and data.get("same_profile", True) and data["relation_evidence"]
                     and not data["metadata_conflict"] and data["confirmed_candidates"] == 1 and proof)
        return {"grouped": bool(confirmed), "wafer_run_id": data["wafer_run_id"] if confirmed else None}
    if kind == "tiles":
        # Groups must already be proved. Never infer wafer identity from adjacency.
        states = {}
        incidents = set()
        for group in data["groups"]:
            gid = group["wafer_run_id"]
            if gid in states or not gid:
                raise ValueError("one confirmed group per wafer_run_id required")
            runs = group["runs"]
            for run in runs:
                if run["pairing_status"] not in PAIRING:
                    raise ValueError("invalid pairing status")
                incidents.update(run["candidate_ids"])
            aborted = any(r["end_status"] == "ABORTED" for r in runs)
            incomplete = not runs or not group.get("expected_parts_present", True) or any(r["pairing_status"] != "paired" or r["coverage"] != "observed"
                                         or r["end_status"] not in {"SUCCESS", "ABORTED"} for r in runs)
            warning = any(r["candidate_ids"] for r in runs)
            states[gid] = "interrupted" if aborted else "unknown" if incomplete else "attention" if warning else "clear"
        counts = {"total": len(states), **{s: list(states.values()).count(s)
                   for s in ("interrupted", "attention", "clear", "unknown")}}
        return {"wafer_states": states, "tiles": counts, "candidate_count": len(incidents)}
    if kind == "classification":
        visible = (data["state"] == "completed" and data["validation_passed"]
                   and data["task_type"] in {"selection", "selection_and_explanation"})
        selected = data["ai_classification"]
        if selected is not None and selected not in CLASSIFICATIONS:
            raise ValueError("invalid AI classification")
        return {"classification": selected if visible else None,
                "end_status": data["end_status"], "candidate_type": data["candidate_type"],
                "feedback": data["feedback"]}
    if kind == "deviation":
        null = "unit_mismatch" if data["unit"] != data["reference_unit"] else (
            "missing_value" if data["value"] is None or data["reference"] is None else None)
        if null:
            return {"percent": None, "candidate": None, "color": None, "null_reason": null}
        value, reference = Decimal(str(data["value"])), Decimal(str(data["reference"]))
        if not reference:
            return {"percent": None, "candidate": None, "color": None, "null_reason": "zero_reference"}
        percent = (value - reference) / abs(reference) * 100
        magnitude = abs(percent)
        return {"percent": str(percent), "candidate": magnitude > Decimal(str(data["threshold_percent"])),
                "color": "red" if magnitude >= 10 else "orange" if magnitude >= 5 else "none", "null_reason": None}
    if kind == "metric":
        required = {"rules_version", "evidence_refs", "metric_key", "occurrence", "value", "unit", "null_reason"}
        valid = required <= data.keys()
        if valid:
            valid = (bool(data["rules_version"]) and bool(data["evidence_refs"]) and bool(data["metric_key"])
                     and isinstance(data["occurrence"], int) and not isinstance(data["occurrence"], bool)
                     and data["occurrence"] >= 1 and bool(data["unit"])
                     and ((data["value"] is None and bool(data["null_reason"]))
                          or (data["value"] is not None and data["null_reason"] is None)))
        return {"valid": bool(valid)}
    if kind == "compatibility":
        fields = ("recipe", "process_type", "profile_version", "metric_key", "occurrence", "unit")
        mismatches = [key for key in fields if data["observed"][key] != data["baseline"][key]]
        if data["observed"]["unit"] == "unknown" and "unit" not in mismatches:
            mismatches.append("unit")
        return {"comparable": not mismatches, "mismatched_fields": mismatches}
    if kind == "cross_file":
        return {"linkable": bool(data["same_scope"] and data["continuation_confirmed"]
                                 and data["candidate_count"] == 1 and data["evidence_refs"])}
    if kind == "training_sample":
        reasons = []
        for ok, reason in [(data["job_terminal"], "job_not_terminal"),
                           (data["pairing_status"] == "paired" and data["end_status"] == "SUCCESS", "incomplete_or_unsuccessful"),
                           (data["coverage"] == "observed", "incomplete_coverage"),
                           (data["compatible"], "incompatible_item")]:
            if not ok:
                reasons.append(reason)
        if data["has_candidates"] and not (data.get("explicit_include") and data.get("include_reason")):
            reasons.append("candidate_requires_user_selection")
        return {"eligible": not reasons, "reasons": reasons}
    if kind == "sample_policy":
        count = len(data["values"])
        warnings = ["low_sample_count"] if 0 < count < 5 else []
        if count == 1:
            warnings.append("zero_stddev")
        return {"valid": count >= 1, "sample_count": count, "warnings": warnings,
                "sigma_available": count > 1 and len(set(data["values"])) > 1}
    if kind == "incident_merge":
        a, b = data["left"], data["right"]
        scope = a["job_id"] == b["job_id"] and a["process_id"] == b["process_id"]
        shared_anchor = (a["anchor_confirmed"] and b["anchor_confirmed"]
                         and a["anchor_id"] is not None and a["anchor_id"] == b["anchor_id"])
        same_episode = (a["execution_id"] == b["execution_id"] and a["occurrence"] == b["occurrence"]
                        and a["signal"] is not None and a["signal"] == b["signal"]
                        and a["episode_id"] is not None and a["episode_id"] == b["episode_id"])
        return {"merge": bool(scope and (shared_anchor or same_episode))}
    if kind == "context":
        retrieved, raw, summary, excluded = [set(data[k]) for k in ("retrieved", "included_raw", "included_summary", "excluded")]
        reasons = []
        if any(len(data[k]) != len(set(data[k])) for k in ("retrieved", "included_raw", "included_summary", "excluded", "visible_event_ids")):
            reasons.append("duplicate_event_ids")
        if raw & summary or raw & excluded or summary & excluded or raw | summary | excluded != retrieved:
            reasons.append("invalid_context_partition")
        if set(data["visible_event_ids"]) != raw:
            reasons.append("visible_ids_mismatch")
        if not set(data["mandatory_ids"]) <= raw:
            reasons.append("mandatory_evidence_missing")
        if set(data["exclusion_reasons"]) != excluded or any(not x for x in data["exclusion_reasons"].values()):
            reasons.append("exclusion_reason_missing")
        if not data["tokenizer_available"]:
            reasons.append("tokenizer_unavailable")
        budgets = [data[k] for k in ("input_tokens", "reserved_output_tokens", "max_evidence_lines")]
        valid_budget = (all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in budgets)
                        and data["reserved_output_tokens"] > 0 and data["max_evidence_lines"] > 0)
        if not valid_budget:
            reasons.append("invalid_token_budget")
        elif data["input_tokens"] + data["reserved_output_tokens"] > 30000 or len(raw) > data["max_evidence_lines"]:
            reasons.append("evidence_budget_exceeded")
        return {"valid": not reasons, "reasons": reasons}
    if kind == "citations":
        events = {(e["job_id"], e["event_id"]): e for e in data["events"]}
        allowed = {(data["job_id"], id) for id in data["included_raw"]}
        refs = {(r["job_id"], r["event_id"]) for r in data["citations"]}
        citations_valid = bool(refs) and refs <= allowed and refs <= events.keys()
        first = (data["job_id"], data["first_event_id"])
        resolved = events.get(first) if first in refs and first in allowed else None
        source = resolved.get("source_module") if resolved else None
        source_conflict = bool(source and source != data["llm_source_module"])
        state_ok = data["llm_terminal_status"] == data["observed_terminal_status"]
        needs_review = not citations_valid or not source or not state_ok or data["claims_physical_cause"]
        return {"citations_valid": citations_valid, "resolved_source": source,
                "source_module_conflict": source_conflict, "needs_review": needs_review,
                "physical_cause": "unconfirmed"}
    if kind == "p2_observation":
        no_end = not data["actual_end"]
        return {"end_not_recorded": no_end, "ingestion_incomplete": not data["ingestion_complete"],
                "log_cutoff_suspected": bool(no_end and data["cutoff_evidence_refs"]),
                "physical_cause": "unconfirmed"}
    if kind == "fingerprint":
        def digest(value):
            return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                              separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        return {"same": digest(data["left"]) == digest(data["right"])}
    raise ValueError(f"unknown case kind: {kind}")


def markdown_blocks(path):
    """Extract paragraphs/headings/tables in order, ignoring presentation markup."""
    blocks, paragraph, table = [], [], []
    def flush():
        if paragraph:
            blocks.append(("p", " ".join(paragraph)))
            paragraph.clear()
        if table:
            blocks.append(("table", table.copy()))
            table.clear()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            if paragraph:
                flush()
            cells = [x.strip() for x in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                table.append(cells)
        elif not line.strip():
            flush()
        else:
            if table:
                flush()
            if line.startswith(("- ", "#", "> ")) and paragraph:
                flush()
            paragraph.append(re.sub(r"^#{1,6} |^> |^- ", "", line))
    flush()
    return blocks


def plain(value):
    value = re.sub(r"\[([^\]]+)\]\([A-Za-z./][^)]+\)", r"\1", value)
    value = re.sub(r"<br\s*/?>", " ", value)
    return re.sub(r"\s+", " ", value.replace("**", "").replace("`", "")).strip()


def docx_blocks(path):
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    def cell_text(element):
        return " ".join("".join(t.text or "" for t in p.findall(".//w:t", NS))
                        for p in element.findall(".//w:p", NS))
    blocks = []
    for child in root.find("w:body", NS):
        if child.tag == f"{{{NS['w']}}}p":
            value = "".join(t.text or "" for t in child.findall(".//w:t", NS))
            if value.strip():
                blocks.append(("p", value))
        elif child.tag == f"{{{NS['w']}}}tbl":
            blocks.append(("table", [[cell_text(c) for c in row.findall("w:tc", NS)]
                                      for row in child.findall("w:tr", NS)]))
    return blocks


def check_document_parity(folder=None):
    folder = folder or ROOT / "docs/requirements"
    md = markdown_blocks(folder / "REQUIREMENTS_SPEC.md")
    word = docx_blocks(folder / "REQUIREMENTS_SPEC.docx")
    # The Word cover uses separate SHERLOG/title paragraphs, without the MD file note.
    md = md[3:]
    word = word[3:]
    assert len(md) == len(word), f"Word/MD block count differs: {len(md)} != {len(word)}"
    for number, (left, right) in enumerate(zip(md, word), 1):
        assert left[0] == right[0], f"Word/MD block type differs at {number}"
        if left[0] == "table":
            assert len(left[1]) == len(right[1]), f"Word/MD row count differs at {number}"
            for row, (a, b) in enumerate(zip(left[1], right[1]), 1):
                assert [plain(x) for x in a] == [plain(x) for x in b], f"Word/MD table {number} row {row} differs"
        else:
            assert plain(left[1]) == plain(right[1]), f"Word/MD paragraph {number} differs"
    return len(md)


def verify(packet):
    assert packet["status"] == "decided" and packet["peer_reviewers"] == [], "do not invent peer approval"
    authorization = packet["authorization"]
    assert authorization["source"] == "user_message" and authorization["date"] == "2026-10-27", "user authorization required"
    assert set(authorization["instructions"]) == {f"D{n:02}" for n in range(1, 7)}
    assert authorization["instructions"]["D01"] == "너가 추천한대로 진행해줘."
    for id in ("D02", "D03", "D04", "D06"):
        assert authorization["instructions"][id] == "너가 알아서 제일 좋은 방향으로 진행해줘."
    assert authorization["instructions"]["D05"] == "P2_INCIDENT_ANALYSIS_DESIGN.md를 같이 보내줄게. 이걸 참고해서 너가 알아서 제일 좋은 방향으로 진행해줘."
    assert packet["production_enabled"] is False, "review examples must not enable production rules"
    ids = [c["id"] for c in packet["cases"]]
    assert len(ids) == packet["case_count"], "case count drift"
    assert len(ids) == len(set(ids)), "duplicate case IDs"
    decisions = {d["id"] for d in packet["decisions"]}
    assert decisions == {f"D{n:02}" for n in range(1, 7)}
    for decision in packet["decisions"]:
        assert decision["status"] == "decided" and decision["owners"]
        assert decision["authorization_ref"] == decision["id"]
        assert decision["decision_mode"] == ("user_acceptance" if decision["id"] == "D01" else "user_delegation")
    for case in packet["cases"]:
        assert set(case["decision_ids"]) <= decisions and case["decision_ids"]
        assert case["basis"] in {"existing_contract", "delegated_decision"} and case["source"]
        actual = evaluate(case["kind"], case["input"])
        assert actual == case["expected"], f"{case['id']}: {actual!r} != {case['expected']!r}"
    return len(ids)


if __name__ == "__main__":
    packet = json.loads(PACKET.read_text(encoding="utf-8"))
    count = verify(packet)
    blocks = check_document_parity()
    print(f"PASS: {count} domain cases; {blocks} Word/Markdown blocks; user-authorized decisions, product engine separate")
