"""Run Toby's native input builder on stored BE messages and map output links.

The numeric IDs in this private snapshot are transient. ``event_ids`` is the
only route back to BE's stable (job_id, event_id) identity.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections import defaultdict
from bisect import bisect_right
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sqlite3
import statistics
import threading

from .log_pipeline import MODULE, MODULE_AFTER_ARROW, MODULE_PREFIX, NUMBER, classify, connect, extract_readings


MAX_SNAPSHOT_EVENTS = 200_000
_TOBY_CALL_LOCK = threading.Lock()  # The current Toby LLM client stores usage globally.


class _IntervalIndex:
    """Find a unique active execution without scanning every past execution."""

    def __init__(self, windows):
        ordered = sorted(windows, key=lambda row: row[0])
        self.rows = ordered
        self.starts = [row[0] for row in ordered]
        self.max_end = []
        maximum = ""
        for _, end, _, _ in ordered:
            maximum = max(maximum, end or "9999")
            self.max_end.append(maximum)

    def unique(self, ts: str, pm: str) -> str | None:
        index = bisect_right(self.starts, ts) - 1
        match = None
        while index >= 0 and self.max_end[index] >= ts:
            start, end, owner_pm, execution_id = self.rows[index]
            if owner_pm == pm and (end is None or ts <= end):
                if match is not None:
                    return None
                match = execution_id
            index -= 1
        return match


@dataclass
class TobySnapshot:
    db: sqlite3.Connection
    incident: dict
    event_ids: dict[int, str]
    execution_ids: dict[int, str]
    source_roots: dict[int, str]
    source_timestamps: dict[int, str] | None = None

    def close(self) -> None:
        self.db.close()


def analyze_stored_incident(database, job_id: str, incident_id: str, *,
                            baseline_id: str | None = None, base_url: str | None = None,
                            model: str | None = None, dry_run: bool = False,
                            rounds: int = 10, max_events: int = MAX_SNAPSHOT_EVENTS,
                            count_tokens=None, run_analysis=None, approved_baseline=None,
                            comparison_process_id=None) -> dict:
    """Run native Toby reconstruction/statistics and map citations back.

    ``baseline_id`` must be the BE-validated applied baseline for this Process;
    None explicitly means no normal reference. This callable is the storage
    bridge, not the public asynchronous analysis API or its evidence-v1 plan.
    """
    from .service import analyze_incident_from_db
    from .incident_analyzer import request_audit

    with database.reader() as unit:
        snapshot = build_snapshot(unit, job_id, incident_id, max_events=max_events)
        try:
            comparison_resolution = None
            if comparison_process_id is not None:
                native_process = snapshot.incident.get('process_id')
                matched = snapshot.execution_ids.get(native_process) == comparison_process_id
                comparison_resolution = dict(process_execution_id=comparison_process_id,
                    basis='unique_pm_interval_and_native_identity', native_match=matched)
                if not matched:
                    baseline_id, approved_baseline = None, None
                    snapshot.incident.setdefault('analysis_constraints', []).append(
                        '시간상 비교 후보 공정을 Toby 실행과 유일하게 연결하지 못해 그 공정의 정상 기준을 사용하지 않았습니다.')
            selected = snapshot.incident.get('selected_rule_observation')
            if (selected and selected['candidate_type'] in ('duration', 'parameter')
                    and (baseline_id is None or selected['baseline_id'] != baseline_id)):
                raise ValueError('Selected statistical incident has no matching applied normal baseline')
            if approved_baseline is not None:
                from .native_bridge import approved_normal_reference
                reference = approved_normal_reference(unit, baseline_id, approved_baseline, max_events=max_events)
            else:
                try:
                    reference = build_normal_reference(unit, baseline_id, max_events=max_events)
                except ValueError:
                    from .normal_baseline import load
                    reference = load(None)
                    reference.update(native_sample_status='training_raw_cannot_be_reconstructed')
        except BaseException:
            snapshot.close()
            raise
    try:
        prompt_audit = []
        if run_analysis is not None:
            result = run_analysis(snapshot.db, snapshot.incident, reference,
                                  base_url=base_url, model=model, dry_run=dry_run, rounds=rounds)
            prompt_audit = result.pop('private_prompt_audit')
        else:
            with _TOBY_CALL_LOCK:
                with request_audit(prompt_audit, count_tokens=count_tokens):
                    result = analyze_incident_from_db(snapshot.db, snapshot.incident, reference,
                                                      base_url=base_url, model=model,
                                                      dry_run=dry_run, rounds=rounds)
        result["private_prompt_audit"] = prompt_audit
        if comparison_resolution is not None:
            result['normal_reference_resolution'] = comparison_resolution
        from .native_bridge import VERSION
        result['input_version'] = VERSION
        visible_raw_ids = _raw_ids_in_model_requests(prompt_audit)
        sources = []
        for source in result.get("sources", []):
            internal_id = source["event_id"]
            if internal_id not in snapshot.event_ids:
                raise ValueError("Toby cited an unknown source event")
            if prompt_audit and internal_id not in visible_raw_ids:
                raise ValueError("Toby cited an event absent from every model request")
            stored = snapshot.db.execute(
                "SELECT source_file,source_line,ts,module FROM events WHERE id=?",
                (internal_id,)).fetchone()
            if stored is None:
                raise ValueError("Toby cited an event absent from its search snapshot")
            sources.append({"job_id": job_id, "event_id": snapshot.event_ids[internal_id],
                            "source_root": snapshot.source_roots[internal_id],
                              "source_file": stored["source_file"].replace('\\', '/'),
                              "line_no": stored["source_line"],
                              "ts": (snapshot.source_timestamps or {}).get(internal_id, stored["ts"]),
                            "source_module": stored["module"]})
        cited = {row["event_id"] for row in result.get("sources", [])}
        mapping_issues = []
        def mapped(event_id):
            if event_id is None:
                return None
            if type(event_id) is not int or event_id not in cited:
                # Preserve a failed model result for diagnosis instead of
                # crashing while mapping an already invalid optional role.
                mapping_issues.append({"event_id": event_id, "reason": "not_in_validated_raw_sources"})
                return None
            return snapshot.event_ids[event_id]
        answer = result.get("answer") or {}
        assessments = answer.get('parallel_assessments', [])
        unmapped = [item for item in assessments if not snapshot.execution_ids.get(item.get('execution_id'))]
        if unmapped:
            result['unmapped_parallel_assessments'] = unmapped
            answer['parallel_assessments'] = [item for item in assessments if item not in unmapped]
            answer.setdefault('limitations', []).append('일부 주변 실행의 백엔드 식별자를 확인하지 못해 실행 연결 항목을 제외했습니다. 원문 근거는 유지합니다.')
            result['result_quality'] = 'limited'
        roles = answer.get("roles") or {}
        candidates = []
        for candidate in answer.get("cause_candidates") or []:
            candidates.append({
                "role": candidate.get("role"),
                "lead_event_id": mapped(candidate.get("lead_event_id")),
                "supporting_event_ids": [mapped(eid) for eid in candidate.get("supporting_event_ids", [])],
                "counter_event_ids": [mapped(eid) for eid in candidate.get("counter_event_ids", [])],
                "incident_relation": candidate.get("incident_relation"),
                "evidence_strength": candidate.get("evidence_strength"),
                "physical_cause_status": candidate.get("physical_cause_status"),
                "description": candidate.get("description"),
            })
        selected = result.get('selected_observation')
        if selected is not None:
            selected = {**selected,
                'evidence_event_ids': [mapped(eid) for eid in selected['evidence_event_ids']],
                'metrics': [{**item, 'evidence_event_ids': [mapped(eid) for eid in item['evidence_event_ids']]}
                            for item in selected['metrics']],
                'explanations': [{**{key: item.get(key) for key in
                    ('item_id', 'status', 'deviation_role', 'explanation')},
                    'review_status': item.get('review_status', 'reviewed'),
                    **{key: [mapped(eid) for eid in item.get(key, [])] for key in
                       ('supporting_event_ids', 'counter_event_ids')}}
                    for item in answer.get('selected_observation_explanations', [])
                    if isinstance(item, dict)]}
        result["backend_refs"] = {
            "selected_observation": selected,
            "anchor_event_id": snapshot.event_ids[snapshot.incident["anchor_event_id"]],
            "process_execution_id": (snapshot.execution_ids.get(snapshot.incident["process_id"])
                                     or snapshot.incident.get('backend_process_execution_id')),
            "incident_execution_id": (snapshot.execution_ids.get(snapshot.incident["execution_id"])
                                      or snapshot.incident.get('backend_incident_execution_id')),
            "sources": sources,
            "baseline_id": baseline_id,
            "primary_event_id": mapped(answer.get("primary_event_id")),
            "first_observed_signal_id": mapped(roles.get("first_observed_signal_id")),
            "last_observed_event_id": mapped(roles.get("last_observed_event_id")),
            "abort_observation_event_ids": [mapped(value) for value in roles.get("abort_observation_event_ids", [])],
            "parallel_context_event_ids": [mapped(value) for value in roles.get("parallel_context_event_ids", [])],
            "findings": [{**finding, "event_id": mapped(finding.get("event_id")),
                          "evidence_event_ids": [mapped(value) for value in finding.get("evidence_event_ids", [])],
                          "counter_event_ids": [mapped(value) for value in finding.get("counter_event_ids", [])]}
                         for finding in answer.get("findings", [])],
            "parallel_assessments": [{**item, 'execution_id': snapshot.execution_ids.get(item.get('execution_id')),
                **{key: [mapped(value) for value in item.get(key, [])]
                   for key in ('signal_event_ids', 'supporting_event_ids', 'counter_event_ids')}}
                for item in answer.get('parallel_assessments', [])],
            "cause_candidates": candidates,
            "mapping_issues": mapping_issues,
            "valid_for_publication": result.get("status") == "VALID_CITATIONS" and not mapping_issues,
        }
        if mapping_issues and result.get("status") == "VALID_CITATIONS":
            result["status"] = "INVALID_BACKEND_MAPPING"
        return result
    finally:
        snapshot.close()


def _raw_ids_in_model_requests(audit: list[dict]) -> set[int]:
    """Independently inventory raw rows actually sent to the model.

    Search messages contain an initial JSON object and explicitly marked
    history/memory/latest-result sections. The final and parallel-review
    messages are JSON objects throughout. Numeric
    IDs in summaries or execution metadata do not count as visible raw rows.
    """
    visible = set()

    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("raw_events", "protected_raw_events", "boundary_events") and isinstance(item, list):
                    visible.update(row["id"] for row in item if isinstance(row, dict)
                                   and type(row.get("id")) is int)
                elif key == "anchor" and isinstance(item, dict) and type(item.get("id")) is int:
                    visible.add(item["id"])
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    decoder = json.JSONDecoder()
    section = re.compile(r'\n\[(?:SEARCH HISTORY[^\]\n]*|SEARCH MEMORY[^\]\n]*|LAST TOOL RESULT)\]\n')
    for entry in audit:
        user = entry.get("user", "")
        offset = 0
        while offset < len(user):
            remaining = user[offset:].lstrip()
            json_start = offset + len(user[offset:]) - len(remaining)
            if remaining.startswith(('{', '[')):
                try:
                    document, end = decoder.raw_decode(remaining)
                except json.JSONDecodeError:
                    pass
                else:
                    visit(document)
                    offset = json_start + end
                    continue
            # Advance only across known top-level sections. Never search for
            # JSON inside a raw message or treat summary IDs as visible rows.
            marker = section.search(user, offset)
            if marker is None:
                break
            offset = marker.end()
    return visible


def build_normal_reference(unit, baseline_id: str | None, *, max_events: int = MAX_SNAPSHOT_EVENTS) -> dict:
    from .native_bridge import build_normal_reference as native_normal
    return native_normal(unit, baseline_id, max_events=max_events)


def build_snapshot(unit, job_id: str, incident_id: str, *, max_events: int = MAX_SNAPSHOT_EVENTS) -> TobySnapshot:
    from .native_bridge import build_snapshot as native_snapshot
    return native_snapshot(unit, job_id, incident_id, max_events=max_events)


def _legacy_build_normal_reference(unit, baseline_id: str | None, *, max_events: int = MAX_SNAPSHOT_EVENTS) -> dict:
    """Recompute Toby metrics/templates from BE's explicitly included runs.

    BE's duration statistics have a different meaning. Only approved-inclusion
    samples are read, and an incomplete sample is rejected instead of silently
    treated as a normal run.
    """
    unavailable = {"source": None, "source_policy": "unavailable", "metrics": [], "templates": []}
    if baseline_id is None:
        return unavailable
    baseline = _single(unit, "SELECT * FROM normal_baseline WHERE baseline_id=?", (baseline_id,))
    if baseline is None:
        raise ValueError("unknown applied baseline")
    samples = _rows(unit, """SELECT job_id,execution_id FROM baseline_execution
        WHERE baseline_id=? AND included=1 ORDER BY job_id,execution_id""", (baseline_id,))
    if not samples:
        raise ValueError("applied baseline has no included samples")
    metric_values = defaultdict(list)
    metric_sources = defaultdict(set)
    template_counts = defaultdict(list)
    scanned = 0
    for sample in samples:
        job_id, execution_id = sample["job_id"], sample["execution_id"]
        job_pm = _job_pm(unit, job_id)
        process = _single(unit, """SELECT x.*,s.pm AS pm,s.ts AS start_ts,t.ts AS end_ts,t.status AS end_status
            FROM execution x JOIN parsed_event s ON (s.job_id,s.event_id)=(x.job_id,x.start_event_id)
            LEFT JOIN parsed_event t ON (t.job_id,t.event_id)=(x.job_id,x.end_event_id)
            WHERE x.job_id=? AND x.execution_id=?""", (job_id, execution_id))
        if (process is None or process["execution_type"] != "process" or process["end_ts"] is None
                or process["end_status"] != "SUCCESS"):
            raise ValueError("included baseline sample is not a completed SUCCESS process")
        steps = _rows(unit, """SELECT x.execution_id,x.parent_execution_id,x.step_no,
            s.ts AS start_ts,t.ts AS end_ts,s.attrs_json
            FROM execution x JOIN parsed_event s ON (s.job_id,s.event_id)=(x.job_id,x.start_event_id)
            LEFT JOIN parsed_event t ON (t.job_id,t.event_id)=(x.job_id,x.end_event_id)
            WHERE x.job_id=? AND x.execution_type='step' AND x.parent_execution_id=?
            ORDER BY s.ts,x.ordinal""", (job_id, execution_id))
        all_executions = {row["execution_id"]: row for row in _rows(unit,
            "SELECT execution_id,parent_execution_id,execution_type FROM execution WHERE job_id=?", (job_id,))}
        processes = _rows(unit, """SELECT x.execution_id,s.ts AS start_ts,t.ts AS end_ts,s.pm AS pm
            FROM execution x JOIN parsed_event s ON (s.job_id,s.event_id)=(x.job_id,x.start_event_id)
            LEFT JOIN parsed_event t ON (t.job_id,t.event_id)=(x.job_id,x.end_event_id)
            WHERE x.job_id=? AND x.execution_type='process'""", (job_id,))
        process_index = _IntervalIndex((p["start_ts"], p["end_ts"], p["pm"] or job_pm,
                                        p["execution_id"]) for p in processes)
        for index, step in enumerate(steps):
            step["next_start_ts"] = steps[index + 1]["start_ts"] if index + 1 < len(steps) else None
        events = _rows(unit, """SELECT e.*,f.source_root,f.source_file FROM parsed_event e
            JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
            WHERE e.job_id=? AND (e.pm=? OR (e.pm IS NULL AND ?=?)) AND e.ts BETWEEN ? AND ?
            ORDER BY e.ts,e.file_id,e.byte_offset LIMIT ?""",
            (job_id, process["pm"] or job_pm, job_pm, process["pm"] or job_pm,
             process["start_ts"], process["end_ts"], max_events - scanned + 1))
        scanned += len(events)
        if scanned > max_events:
            raise ValueError("Toby normal reference event budget exceeded")
        one_process_counts = defaultdict(int)
        for event in events:
            chain = _ancestors(all_executions, event["execution_id"])
            owning_process = next((eid for eid in chain
                                   if all_executions[eid]["execution_type"] == "process"), None)
            if owning_process is not None:
                if owning_process != execution_id:
                    continue
            else:
                if process_index.unique(event["ts"], event["pm"] or job_pm) != execution_id:
                    continue
            # BE may know the exact Step. Otherwise use only an unambiguous
            # observed interval, the same rule used for the target snapshot.
            direct = next((s for s in steps if s["execution_id"] == event["execution_id"]), None)
            possible = [s for s in steps if s["start_ts"] <= event["ts"]
                        and (s["next_start_ts"] is None or event["ts"] < s["next_start_ts"])
                        and (s["end_ts"] is None or event["ts"] <= s["end_ts"])]
            step = direct or (possible[0] if len(possible) == 1 else None)
            attrs = json.loads(step["attrs_json"]) if step else {}
            step_name = attrs.get("step_name") or (str(step["step_no"]) if step else "PROCESS")
            module = _module(event)
            template = NUMBER.sub("<NUM>", event["message"])
            key = (baseline["recipe"], step_name, module, template)
            one_process_counts[key] += 1
            for metric, value, unit_name in extract_readings(event["message"]):
                metric_key = (baseline["recipe"], step_name, module, metric, unit_name)
                metric_values[metric_key].append(value)
                metric_sources[metric_key].add((job_id, event["source_file"]))
        for key, count in one_process_counts.items():
            template_counts[key].append(count)
    metrics = [dict(recipe=k[0], step=k[1], module=k[2], metric=k[3], unit=k[4],
                    sample_count=len(v), min=min(v), max=max(v), median=statistics.median(v),
                    source_file_count=len(metric_sources[k])) for k, v in sorted(metric_values.items())]
    templates = [dict(recipe=k[0], step=k[1], module=k[2], template=k[3],
                      process_count=len(v), min_count=min(v), max_count=max(v))
                 for k, v in sorted(template_counts.items())]
    return {"source": baseline_id, "source_policy": "be_applied_included_processes",
            "success_process_count": len(samples), "metrics": metrics, "templates": templates}


def _rows(unit, sql: str, params=()) -> list[dict]:
    if hasattr(unit, "fetchall"):
        return [dict(row) for row in unit.fetchall(sql, params)]
    return [dict(row) for row in unit.execute(sql, params).fetchall()]


def _single(unit, sql: str, params=()) -> dict | None:
    rows = _rows(unit, sql, params)
    return rows[0] if rows else None


def _job_pm(unit, job_id: str) -> str | None:
    row = _single(unit, "SELECT config_json FROM analysis_job WHERE job_id=?", (job_id,))
    return json.loads(row["config_json"]).get("pm") if row else None


def _module(event: dict) -> str:
    message = event["message"]
    found = MODULE.search(message) or MODULE_AFTER_ARROW.search(message) or MODULE_PREFIX.search(message)
    return found.group(1) if found else event.get("submodule") or re.sub(r"_\d+$", "", Path(event["source_file"]).stem)


def _ancestors(executions: dict[str, dict], execution_id: str | None) -> list[str]:
    chain = []
    seen = set()
    while execution_id and execution_id in executions and execution_id not in seen:
        chain.append(execution_id)
        seen.add(execution_id)
        execution_id = executions[execution_id]["parent_execution_id"]
    return chain


def _unique_interval(executions: dict[str, dict], kind: str, ts: str, pm: str,
                     boundaries: dict[str, dict]) -> str | None:
    matches = []
    for execution_id, execution in executions.items():
        if execution["execution_type"] != kind:
            continue
        start = boundaries.get(execution["start_event_id"])
        end = boundaries.get(execution["end_event_id"])
        next_step = None
        if kind == "step" and end is None:
            later = [boundaries.get(other["start_event_id"])
                     for other in executions.values()
                     if other["execution_type"] == "step"
                     and other["parent_execution_id"] == execution["parent_execution_id"]
                     and other["execution_id"] != execution_id]
            next_step = min((row["ts"] for row in later if row and start and row["ts"] > start["ts"]), default=None)
        if (start and start["pm"] == pm and start["ts"] <= ts
                and (end is None or ts <= end["ts"])
                and (next_step is None or ts < next_step)):
            matches.append(execution_id)
    return matches[0] if len(matches) == 1 else None


def _legacy_build_snapshot(unit, job_id: str, incident_id: str, *, max_events: int = MAX_SNAPSHOT_EVENTS) -> TobySnapshot:
    """Build a bounded read-only search snapshot from one stored BE incident.

    BE's confirmed parent links remain intact. A unique time interval may
    provide a process/step search scope, marked ``time_only``; overlapping
    intervals remain unassigned. No time-only relationship becomes a parent.
    """
    incident = _single(unit, "SELECT * FROM incident WHERE job_id=? AND incident_id=?", (job_id, incident_id))
    if incident is None:
        raise ValueError("unknown BE incident")
    evidence = _rows(unit, """SELECT v.event_id,v.role FROM incident_evidence v
        WHERE v.job_id=? AND v.incident_id=? ORDER BY CASE v.role
        WHEN 'trigger' THEN 0 WHEN 'boundary' THEN 1 ELSE 2 END,v.event_id""", (job_id, incident_id))
    if not evidence:
        raise ValueError("incident has no stored evidence")
    executions_list = _rows(unit, "SELECT * FROM execution WHERE job_id=?", (job_id,))
    executions = {row["execution_id"]: row for row in executions_list}
    selected_chain = _ancestors(executions, incident["execution_id"])
    selected_process = next((eid for eid in selected_chain if executions[eid]["execution_type"] == "process"), None)
    evidence_ids = [row["event_id"] for row in evidence]
    anchor_id = evidence_ids[0]
    anchor = _single(unit, """SELECT e.*,f.source_root,f.source_file FROM parsed_event e
        JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
        WHERE e.job_id=? AND e.event_id=?""", (job_id, anchor_id))
    job_pm = _job_pm(unit, job_id)
    if anchor is None or anchor["ts"] is None or (anchor["pm"] or job_pm) is None:
        raise ValueError("incident anchor needs a timestamp and PM")
    anchor["pm"] = anchor["pm"] or job_pm
    evidence_times = _rows(unit, """SELECT e.event_id,e.ts,coalesce(e.pm,?) AS pm FROM parsed_event e
        JOIN incident_evidence v ON (v.job_id,v.event_id)=(e.job_id,e.event_id)
        WHERE v.job_id=? AND v.incident_id=?""", (job_pm, job_id, incident_id))
    if len({row["event_id"] for row in evidence_times}) != len(set(evidence_ids)) or any(
            row["ts"] is None or row["pm"] != anchor["pm"] for row in evidence_times):
        raise ValueError("incident evidence needs comparable timestamps in the selected PM")
    boundaries = {}
    for row in _rows(unit, """SELECT event_id,pm,ts,submodule,function,status,process_type,attrs_json
        FROM parsed_event WHERE job_id=? AND event_id IN (
            SELECT start_event_id FROM execution WHERE job_id=? AND start_event_id IS NOT NULL
            UNION SELECT end_event_id FROM execution WHERE job_id=? AND end_event_id IS NOT NULL)""",
            (job_id, job_id, job_id)):
        row["pm"] = row["pm"] or job_pm
        boundaries[row["event_id"]] = row
    # BE preserves Function roots across separate log streams. A unique
    # Process interval can scope the search without inventing a parent edge.
    if selected_process is None:
        selected_process = _unique_interval(executions, "process", anchor["ts"], anchor["pm"], boundaries)
    if selected_process and executions[selected_process]["start_event_id"] in boundaries:
        start = boundaries[executions[selected_process]["start_event_id"]]["ts"]
    else:
        start = (datetime.fromisoformat(anchor["ts"]) - timedelta(minutes=10)).isoformat(timespec="milliseconds")
    start = min(start, *(row["ts"] for row in evidence_times))
    end = max(row["ts"] for row in evidence_times)
    if selected_process:
        process_end = boundaries.get(executions[selected_process]["end_event_id"])
        if process_end and process_end["ts"] > end:
            end = process_end["ts"]
    end = (datetime.fromisoformat(end) + timedelta(seconds=120)).isoformat(timespec="milliseconds")
    events = _rows(unit, """SELECT e.*,f.source_root,f.source_file FROM parsed_event e
        JOIN log_file f ON (f.job_id,f.file_id)=(e.job_id,e.file_id)
        WHERE e.job_id=? AND (e.pm=? OR (e.pm IS NULL AND ?=?)) AND e.ts BETWEEN ? AND ?
        ORDER BY e.ts,e.file_id,e.byte_offset LIMIT ?""",
        (job_id, anchor["pm"], job_pm, anchor["pm"], start, end, max_events + 1))
    for row in events:
        row["pm"] = row["pm"] or job_pm
    if len(events) > max_events:
        raise ValueError("Toby snapshot event budget exceeded; narrow the incident scope")
    present = {row["event_id"] for row in events}
    if not set(evidence_ids) <= present:
        raise ValueError("incident evidence falls outside the observed search interval")
    # A Toby execution requires its actual Run boundary. Do not synthesize a
    # start for orphan BE executions or for other executions outside the scope.
    executions_list = [row for row in executions_list if row["start_event_id"] in present]
    executions = {row["execution_id"]: row for row in executions_list}
    if selected_process and selected_process not in executions:
        raise ValueError("selected process start is outside the observed search interval")
    process_index = _IntervalIndex(
        (boundaries[row["start_event_id"]]["ts"],
         boundaries.get(row["end_event_id"], {}).get("ts"),
         boundaries[row["start_event_id"]]["pm"], row["execution_id"])
        for row in executions_list if row["execution_type"] == "process"
        and row["start_event_id"] in boundaries)
    # The stable sort makes numeric Toby IDs deterministic for this immutable job.
    event_to_int = {row["event_id"]: i for i, row in enumerate(events, 1)}
    execution_to_int = {row["execution_id"]: i for i, row in enumerate(executions_list, 1)}
    db = connect(Path(":memory:"))
    try:
        # The BE execution tree omits a Process→Function edge unless the logs
        # establish it. Preserve this distinction in the Toby graph.
        recipes = {}
        for row in events:
            recipe = json.loads(row["attrs_json"]).get("recipe")
            if recipe and row["execution_id"]:
                for eid in _ancestors(executions, row["execution_id"]):
                    if executions[eid]["execution_type"] == "process":
                        recipes.setdefault(eid, set()).add(recipe)
        for row in executions_list:
            eid = row["execution_id"]
            start_event = boundaries.get(row["start_event_id"])
            end_event = boundaries.get(row["end_event_id"])
            attrs = json.loads(start_event["attrs_json"]) if start_event else {}
            kind = row["execution_type"]
            name = (attrs.get("step_name") or str(row["step_no"])) if kind == "step" else (
                start_event.get("function") if start_event else None)
            if kind == "process":
                name = start_event.get("process_type") if start_event else "PROCESS"
            if not name:
                name = attrs.get("subfunction") or kind.upper()
            status = (end_event.get("status") or "UNKNOWN") if row["pairing_status"] == "paired" else (
                "OPEN" if row["pairing_status"] == "range_cut" else "END_NOT_RECORDED"
                if row["pairing_status"] == "missing_end" else row["pairing_status"].upper())
            values = recipes.get(eid, set())
            recipe = next(iter(values)) if len(values) == 1 else None
            module = start_event.get("submodule") if start_event else None
            db.execute("""INSERT INTO executions(id,kind,pm,module,name,recipe,parent_id,start_event_id,
                end_event_id,start_ts,end_ts,status,edge_basis) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (execution_to_int[eid], kind, (start_event or anchor)["pm"], module or anchor["pm"],
                 name, recipe, execution_to_int.get(row["parent_execution_id"]),
                 event_to_int[row["start_event_id"]], event_to_int.get(row["end_event_id"]),
                 start_event["ts"] if start_event else anchor["ts"], end_event["ts"] if end_event else None,
                 status, "be_confirmed_parent" if row["parent_execution_id"] else "be_root"))
        roots = {}
        for row in events:
            chain = _ancestors(executions, row["execution_id"])
            process = next((eid for eid in chain if executions[eid]["execution_type"] == "process"), None)
            step = next((eid for eid in chain if executions[eid]["execution_type"] == "step"), None)
            association = "be_execution" if process else "unassigned"
            if process is None:
                process = process_index.unique(row["ts"], row["pm"])
                if process:
                    association = "time_only"
            if step is None and process:
                candidates = {eid: ex for eid, ex in executions.items() if ex["parent_execution_id"] == process}
                step = _unique_interval(candidates, "step", row["ts"], row["pm"], boundaries)
            module = _module(row)
            db.execute("""INSERT INTO events(id,ts,pm,module,message,template,kind,source_file,source_line,
                process_id,step_id,execution_id,association) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (event_to_int[row["event_id"]], row["ts"], row["pm"], module, row["message"],
                 NUMBER.sub("<NUM>", row["message"]), classify(row["message"]),
                 row["source_file"], int(row["event_id"].rsplit(":", 1)[-1]),
                 execution_to_int.get(process), execution_to_int.get(step),
                 execution_to_int.get(row["execution_id"]), association))
            for metric, value, unit in extract_readings(row["message"]):
                db.execute("INSERT OR IGNORE INTO readings VALUES(?,?,?,?)",
                           (event_to_int[row["event_id"]], metric, value, unit))
            roots[event_to_int[row["event_id"]]] = row["source_root"]
        db.commit()
        incident_execution = executions.get(incident["execution_id"])
        if incident_execution and incident_execution["pairing_status"] == "missing_end":
            kind = "END_NOT_RECORDED"
        elif incident_execution and incident_execution["pairing_status"] == "range_cut":
            kind = "OPEN_AT_CAPTURE_END"
        elif incident_execution and incident_execution["end_event_id"] in boundaries and \
                boundaries[incident_execution["end_event_id"]]["status"] == "ABORTED":
            kind = "ABORTED_EXECUTION"
        else:
            kind = incident["candidate_type"].upper()
        return TobySnapshot(db, {"incident_id": incident_id, "kind": kind,
                            "anchor_event_id": event_to_int[anchor_id],
                            "process_id": execution_to_int.get(selected_process),
                            "execution_id": execution_to_int.get(incident["execution_id"])},
                            {value: key for key, value in event_to_int.items()},
                            {value: key for key, value in execution_to_int.items()}, roots)
    except BaseException:
        db.close()
        raise
