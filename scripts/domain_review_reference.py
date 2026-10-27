"""Executable review examples for Jira -22; never imported by the product engine.

An expected answer here is a review proposal, not evidence of team approval.
Standard library only so CI can check Word/Markdown parity without Office.
"""
from __future__ import annotations

import json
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
        if data["coverage"] != "observed":
            return {"pairing_status": "range_cut", "candidate": False}
        expired = Decimal(str(data["elapsed_ms"])) >= Decimal(str(data["threshold_minutes"])) * 60000
        return {"pairing_status": "missing_end" if expired else None, "candidate": expired}
    if kind == "duplicate":
        # Proposal only: the latest matching Run owns End; preserve earlier Runs.
        pending = {}
        result = []
        for event in data["events"]:
            key = tuple(event[k] for k in ("job_id", "module", "level", "name"))
            if event["type"] == "run":
                if key in pending:
                    result.append({"run": pending.pop(key), "end": None, "status": "duplicate_run"})
                pending[key] = event["id"]
            else:
                run = pending.pop(key, None)
                result.append({"run": run, "end": event["id"], "status": "paired" if run else "orphan_end"})
        result.extend({"run": run, "end": None, "status": None} for run in pending.values())
        return result
    if kind == "metadata":
        values = sorted(set(data["values"]))
        return {"state": "missing" if not values else "confirmed" if len(values) == 1 else "conflict",
                "value": values[0] if len(values) == 1 else None, "evidence_refs": data["evidence_refs"]}
    if kind == "group":
        confirmed = data["same_job_pm"] and data["relation_evidence"] and not data["metadata_conflict"]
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
            incomplete = not runs or any(r["pairing_status"] != "paired" or r["coverage"] != "observed"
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
        return {"comparable": not mismatches, "mismatched_fields": mismatches}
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
    assert packet["status"] == "review_required" and packet["reviewed_by"] == [], "approval evidence required"
    assert packet["production_enabled"] is False, "review examples must not enable production rules"
    ids = [c["id"] for c in packet["cases"]]
    assert len(ids) == len(set(ids)), "duplicate case IDs"
    decisions = {d["id"] for d in packet["decisions"]}
    assert decisions == {f"D{n:02}" for n in range(1, 7)}
    for decision in packet["decisions"]:
        assert decision["status"] == "review_required" and decision["reviewed_by"] == []
        assert decision["open_question"] and decision["owners"]
    for case in packet["cases"]:
        assert set(case["decision_ids"]) <= decisions and case["decision_ids"]
        assert case["basis"] in {"existing_contract", "review_proposal"} and case["source"]
        actual = evaluate(case["kind"], case["input"])
        assert actual == case["expected"], f"{case['id']}: {actual!r} != {case['expected']!r}"
    return len(ids)


if __name__ == "__main__":
    packet = json.loads(PACKET.read_text(encoding="utf-8"))
    count = verify(packet)
    blocks = check_document_parity()
    print(f"PASS: {count} review cases; {blocks} Word/Markdown blocks; team approval still required")
