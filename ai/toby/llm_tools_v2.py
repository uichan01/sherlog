"""Toby v2: generic observed-fact coverage for one selected incident.

The lists below are search evidence, not inferred hardware causes. An ABORT
sequence is an observation; a causal edge requires additional log evidence.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import re

from .llm_tools import InvestigationTools, event_dict

MAX_SIGNALS = 12
MAX_ABORTS = 12
MAX_TAILS = 8
MAX_PRECEDING_PER_SIGNAL = 3
TARGET_METRIC = re.compile(r"\b(setpoint|set point|target|desired|expected|requested|commanded)\b", re.I)


class InvestigationToolsV2(InvestigationTools):
    def initial(self) -> dict:
        context = super().initial()
        facts, protected = self.observed_facts()
        self.last_facts = facts
        self.last_protected_ids = [row["id"] for row in protected]
        context["observed_facts"] = facts
        context["protected_raw_events"] = [event_dict(row) for row in protected]
        self.visible.update(row["id"] for row in protected)
        return context

    def observed_facts(self) -> tuple[dict, list]:
        db, anchor = self.db, self.anchor
        process = (db.execute("SELECT * FROM executions WHERE id=?", (self.process_id,)).fetchone()
                   if self.process_id is not None else None)
        start_ts = process["start_ts"] if process else (
            datetime.fromisoformat(anchor["ts"]) - timedelta(seconds=60)).isoformat()
        end_ts = anchor["ts"] if anchor["ts"] >= start_ts else start_ts
        selected_tail = None
        selected_execution = None
        if self.incident.get('kind') in ('OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED',
                                        'DURATION_DEVIATION', 'PARAMETER_OUT_OF_RANGE'):
            selected_execution = db.execute('SELECT * FROM executions WHERE id=?',
                (self.incident.get('execution_id') or self.process_id,)).fetchone()
            if selected_execution:
                kind = selected_execution['kind']
                if kind in ('process', 'step'):
                    column = 'process_id' if kind == 'process' else 'step_id'
                    selected_tail = db.execute(f'SELECT * FROM events WHERE {column}=? ORDER BY ts DESC,id DESC LIMIT 1',
                        (selected_execution['id'],)).fetchone()
                else:
                    selected_tail = db.execute('''WITH RECURSIVE tree(id) AS
                        (SELECT ? UNION ALL SELECT e.id FROM executions e JOIN tree t ON e.parent_id=t.id)
                        SELECT * FROM events WHERE execution_id IN (SELECT id FROM tree)
                        ORDER BY ts DESC,id DESC LIMIT 1''', (selected_execution['id'],)).fetchone()
                if selected_tail:
                    end_ts = max(end_ts, selected_tail['ts'])

        if process:
            rows = db.execute("""SELECT * FROM events WHERE pm=? AND ts BETWEEN ? AND ?
                AND (process_id=? OR process_id IS NULL) AND kind IN ('error','alarm','warning')
                ORDER BY ts,id""", (anchor["pm"], start_ts, end_ts, self.process_id)).fetchall()
        else:
            rows = db.execute("""SELECT * FROM events WHERE pm=? AND ts BETWEEN ? AND ?
                AND kind IN ('error','alarm','warning') ORDER BY ts,id""",
                (anchor["pm"], start_ts, end_ts)).fetchall()
        # Preserve first and last signals when a long interval contains many.
        signal_rows = list({row["id"]: row for row in [*rows[:4], *rows[-8:]]}.values())
        signal_rows.sort(key=lambda row: (row["ts"], row["id"]))
        direct_rows = [row for row in signal_rows if row["kind"] in ("error", "alarm")]

        parallel_rows = []
        parallel_counts = []
        unassigned_rows = []
        overlapping_functions = []
        if process:
            parallel_rows = db.execute("""SELECT * FROM events WHERE pm=? AND ts BETWEEN ? AND ?
                AND process_id IS NOT NULL AND process_id<>?
                AND kind IN ('error','alarm','warning') ORDER BY ts,id LIMIT 8""",
                (anchor["pm"], start_ts, end_ts, self.process_id)).fetchall()
            parallel_counts = [dict(row) for row in db.execute("""SELECT module,process_id,
                 count(*) AS event_count FROM events WHERE pm=? AND ts BETWEEN ? AND ?
                 AND process_id IS NOT NULL AND process_id<>?
                 GROUP BY module,process_id ORDER BY event_count DESC LIMIT 20""",
                 (anchor["pm"], start_ts, end_ts, self.process_id))]
            unassigned_rows = db.execute("""SELECT * FROM events WHERE pm=? AND ts BETWEEN ? AND ?
                 AND process_id IS NULL AND kind IN ('error','alarm','warning')
                 ORDER BY ts,id LIMIT 8""", (anchor["pm"], start_ts, end_ts)).fetchall()
            # A process incident has no single function to compare against. Use the
            # first aborted function when one exists; otherwise keep the list empty.
            focus = None

        preceding = []
        for signal in direct_rows[:8]:
            if signal["execution_id"] is None:
                continue
            candidates = db.execute("""SELECT * FROM events WHERE execution_id=? AND module=?
                AND ts<=? AND id<>? ORDER BY ts DESC,id DESC LIMIT 8""",
                (signal["execution_id"], signal["module"], signal["ts"], signal["id"])).fetchall()
            selected = []
            for row in candidates:
                has_reading = db.execute("SELECT 1 FROM readings WHERE event_id=? LIMIT 1", (row["id"],)).fetchone()
                if has_reading or row["kind"] in ("detail", "warning"):
                    selected.append(row)
                if len(selected) >= MAX_PRECEDING_PER_SIGNAL:
                    break
            preceding.extend((row, signal["id"]) for row in reversed(selected))

        # A single raw event can state both an observed reading and a target.
        # Preserve the numeric difference as a comparison fact, without
        # treating any universal percentage as proof of a fault.
        paired_differences = []
        for row, signal_id in preceding:
            readings = db.execute("SELECT metric,value,unit FROM readings WHERE event_id=?",
                                  (row["id"],)).fetchall()
            targets = [x for x in readings if TARGET_METRIC.search(x["metric"])]
            measured = [x for x in readings if not TARGET_METRIC.search(x["metric"])]
            for actual in measured:
                same_unit = [target for target in targets if target["unit"] == actual["unit"]]
                if len(same_unit) != 1 or actual["value"] == same_unit[0]["value"]:
                    continue
                target = same_unit[0]
                paired_differences.append({
                    "event_id": row["id"], "before_signal_event_id": signal_id,
                    "measured_metric": actual["metric"], "measured_value": actual["value"],
                    "target_metric": target["metric"], "target_value": target["value"],
                    "unit": actual["unit"],
                    "relative_difference_pct": round(100 * abs(actual["value"] - target["value"])
                                                     / max(abs(target["value"]), 1e-9), 3),
                    "basis": "measured_and_target_values_in_same_raw_event_not_fault_proof",
                })

        if process:
            abort_rows = db.execute("""SELECT * FROM events WHERE process_id=? AND kind='end'
                AND upper(message) LIKE '%ABORTED%' ORDER BY ts,id""", (self.process_id,)).fetchall()
        else:
            abort_rows = db.execute("""SELECT * FROM events WHERE execution_id=? AND kind='end'
                AND upper(message) LIKE '%ABORTED%' ORDER BY ts,id""",
                (self.incident.get("execution_id"),)).fetchall()
        abort_rows = abort_rows[:MAX_ABORTS]

        if process:
            for aborted in abort_rows:
                if aborted["execution_id"] is not None:
                    focus = db.execute("SELECT * FROM executions WHERE id=? AND kind='function'",
                                       (aborted["execution_id"],)).fetchone()
                    if focus is not None:
                        break
            if focus is not None:
                overlapping_functions = [
                    {"execution_id": row["id"], "name": row["name"], "module": row["module"],
                     "start_ts": row["start_ts"], "end_ts": row["end_ts"], "status": row["status"],
                     "association": "same_process_time_overlap_only"}
                    for row in db.execute("""SELECT * FROM executions WHERE kind='function'
                        AND id<>? AND start_ts<=? AND COALESCE(end_ts,start_ts)>=?
                        AND id IN (SELECT execution_id FROM events WHERE process_id=?)
                        ORDER BY start_ts,id LIMIT 20""",
                        (focus["id"], focus["end_ts"] or end_ts, focus["start_ts"], self.process_id))]

        deviations = []
        if process:
            for reading in db.execute("""SELECT e.*,r.metric,r.value,r.unit FROM readings r
                 JOIN events e ON e.id=r.event_id WHERE e.process_id=? ORDER BY e.ts,e.id""",
                 (self.process_id,)):
                step = self._step_name(reading["step_id"])
                ref = self.metric_refs.get((process["recipe"], step, reading["module"],
                                            reading["metric"], reading["unit"]))
                if not ref or ref["sample_count"] < 5:
                    continue
                if ref["min"] <= reading["value"] <= ref["max"]:
                    continue
                gap = (ref["min"] - reading["value"] if reading["value"] < ref["min"]
                       else reading["value"] - ref["max"])
                scale = max(abs(ref["median"]), ref["max"] - ref["min"], 1e-9)
                deviations.append((gap / scale, reading, ref))
        deviations.sort(key=lambda item: (-item[0], item[1]["ts"], item[1]["id"]))
        deviations = deviations[:8]

        novel_templates = []
        if process and process["recipe"]:
            for row in db.execute("""SELECT * FROM events WHERE process_id=?
                 AND kind NOT IN ('run','end','step_start') ORDER BY ts,id""",
                 (self.process_id,)):
                step = self._step_name(row["step_id"])
                group = (process["recipe"], step, row["module"])
                if group not in self.template_groups or (*group, row["template"]) in self.template_refs:
                    continue
                novel_templates.append(row)
            # One raw example per newly observed module/template preserves variety.
            unique_templates = {}
            for row in novel_templates:
                unique_templates.setdefault((row["module"], row["template"]), row)
            novel_templates = list(unique_templates.values())[:12]

        tails = ([(selected_execution, selected_tail)] if selected_tail is not None and
                 self.incident.get('kind') in ('OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED') else [])
        if process:
            open_executions = db.execute("""WITH RECURSIVE tree(id) AS (
                 SELECT ? UNION ALL SELECT x.id FROM executions x JOIN tree t ON x.parent_id=t.id)
                 SELECT x.* FROM executions x JOIN tree t ON x.id=t.id
                 WHERE x.kind='function' AND x.status IN ('OPEN','END_NOT_RECORDED')
                 ORDER BY x.start_ts,x.id""", (self.process_id,)).fetchall()
            for execution in open_executions[-MAX_TAILS:]:
                last = db.execute("""SELECT * FROM events WHERE execution_id=?
                    ORDER BY ts DESC,id DESC LIMIT 1""", (execution["id"],)).fetchone()
                if last is None:
                    last = db.execute("SELECT * FROM events WHERE id=?", (execution["start_event_id"],)).fetchone()
                tails.append((execution, last))

        first_direct = direct_rows[0] if direct_rows else None
        first_preceding = next((row for row, sid in reversed(preceding) if first_direct and sid == first_direct["id"]
                                and db.execute("SELECT 1 FROM readings WHERE event_id=? LIMIT 1", (row["id"],)).fetchone()), None)
        last_open = max((row for _, row in tails), key=lambda row: (row["ts"], row["id"]), default=None)
        entry = first_preceding or first_direct or last_open or anchor
        self.suggested_entry_id = entry["id"]
        self.suggestion_basis = ("preceding_measurement" if first_preceding else
                                 "first_explicit_signal" if first_direct else
                                 "last_open_execution_event" if last_open else "incident_anchor")
        facts = {
            "scope": "selected_process_and_same_pm_unassigned_signals" if process else "same_pm_time_window",
            "coverage_start_ts": start_ts, "coverage_end_ts": end_ts,
            "explicit_signal_count": len(rows),
            "explicit_signals": [
                {"event_id": row["id"], "kind": row["kind"], "ts": row["ts"],
                 "association": row["association"], "process_id": row["process_id"]}
                for row in signal_rows],
            "same_pm_other_execution_activity": {
                "module_counts": parallel_counts,
                "signal_events": [
                    {"event_id": row["id"], "kind": row["kind"], "ts": row["ts"],
                     "process_id": row["process_id"], "association": "time_overlap_only"}
                    for row in parallel_rows],
                "causal_relation": "not_established_by_time_overlap"},
            "same_process_overlapping_functions": overlapping_functions,
            "same_pm_unassigned_signal_events": [
                {"event_id": row["id"], "kind": row["kind"], "ts": row["ts"],
                 "association": "process_unknown_time_overlap_only"} for row in unassigned_rows],
            "preceding_observations": [
                {"event_id": row["id"], "before_signal_event_id": sid,
                 "relation": "same_execution_and_module_before_signal"}
                for row, sid in preceding],
            "paired_measurement_target_differences": paired_differences[:12],
            "abort_observations": [
                {"event_id": row["id"], "ts": row["ts"], "execution_id": row["execution_id"],
                 "association": row["association"]} for row in abort_rows],
            "normal_range_deviations": [
                {"event_id": row["id"], "metric": row["metric"], "value": row["value"],
                 "unit": row["unit"], "normal_min": ref["min"], "normal_max": ref["max"],
                 "normal_sample_count": ref["sample_count"]}
                for _, row, ref in deviations],
            "normal_template_novelty": [
                {"event_id": row["id"], "module": row["module"],
                 "step": self._step_name(row["step_id"]),
                 "basis": "template_absent_from_selected_normal_corpus"}
                for row in novel_templates],
            "open_execution_tails": [
                {"execution_id": execution["id"], "execution_name": execution["name"],
                 "status": execution["status"], "last_event_id": row["id"], "last_ts": row["ts"]}
                for execution, row in tails],
            "caveat": "These are observed positions, not proven causal links or hardware failures.",
        }
        protected = []
        seen = set()
        for row in [anchor, entry, *(row for _, row in tails),
                    *(row for _, row, _ in deviations), *signal_rows,
                    *novel_templates,
                    *(row for row, _ in preceding), *parallel_rows,
                    *unassigned_rows, *abort_rows]:
            if row["id"] not in seen:
                protected.append(row)
                seen.add(row["id"])
        # The role summary keeps every selected ID even if the raw cap is hit.
        protected = protected[:32]
        return facts, protected
