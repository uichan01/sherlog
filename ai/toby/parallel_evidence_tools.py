"""Generic cross-execution identifier and recovery observations for Toby.

Matching identifiers are search evidence only. They are not causal proof.
"""
from __future__ import annotations

import re

from .llm_tools import event_dict
from .llm_tools_v2 import InvestigationToolsV2
from .signal_lifecycle import classify_signal_ids


KEY_VALUE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9_.-]{0,36}?(?:_id|id|_key|_token))\s*[:=]\s*([A-Za-z0-9_-]+)\b",
    re.I,
)
NUMBERED_REQUEST = re.compile(
    r"\b(request|transaction|command|message|correlation)\s*(?:id\s*[:=#]?\s*|#\s*|\s+)"
    r"([A-Za-z0-9_-]+)\b",
    re.I,
)
RECOVERY = re.compile(r"\b(recovered|restored|cleared|ready|normalized|normalised)\b", re.I)
NEGATED_RECOVERY = re.compile(r"\b(?:not|never|no|un)\s*(?:fully\s*)?"
                              r"(?:recovered|restored|cleared|ready|normalized|normalised)\b", re.I)


def identifiers(message: str) -> set[tuple[str, str]]:
    found = {(key.lower(), value.lower()) for key, value in KEY_VALUE.findall(message)}
    found.update((f"{kind.lower()}_id", value.lower()) for kind, value in NUMBERED_REQUEST.findall(message))
    return found


def is_recovery(message: str) -> bool:
    return bool(RECOVERY.search(message) and not NEGATED_RECOVERY.search(message))


class InvestigationToolsV3(InvestigationToolsV2):
    def initial(self) -> dict:
        context = super().initial()
        selected = self.incident.get('selected_rule_observation')
        if selected:
            # A BE-computed candidate can be anchored on an ordinary Run or
            # End. Its comparison and boundary rows must remain visible raw
            # evidence rather than only numeric IDs in the rule summary.
            protected = context['protected_raw_events']
            chosen = []
            seen = set()
            selected_ids = [x['event_id'] for x in selected['evidence']]
            selected_ids.extend(eid for item in selected.get('items', [])
                                for eid in item.get('evidence_event_ids', []))
            for event_id in selected_ids:
                if event_id in seen:
                    continue
                row = self.db.execute('SELECT * FROM events WHERE id=?', (event_id,)).fetchone()
                if row is not None:
                    chosen.append(event_dict(row))
                    seen.add(event_id)
            context['protected_raw_events'] = [*chosen, *[row for row in protected if row['id'] not in seen][:32]]
            self.visible.update(row['id'] for row in context['protected_raw_events'])
        facts = context["observed_facts"]
        lifecycle = classify_signal_ids(self, [x["event_id"] for x in facts["explicit_signals"]])
        facts["signal_lifecycles"] = [dict(event_id=event_id, **state)
                                      for event_id, state in sorted(lifecycle.items())]
        raw_ids = {x["id"] for x in context["protected_raw_events"]}
        for state in lifecycle.values():
            recovery_id = state.get("recovery_event_id")
            if recovery_id is None or recovery_id in raw_ids or len(raw_ids) >= 32:
                continue
            row = self.db.execute("SELECT * FROM events WHERE id=?", (recovery_id,)).fetchone()
            if row is not None:
                context["protected_raw_events"].append(event_dict(row))
                raw_ids.add(recovery_id)
                self.visible.add(recovery_id)
        incident = context["incident"]
        process_id = incident.get("process_id")
        if process_id is None:
            facts["parallel_relation_evidence"] = []
            return context

        # Use an observed aborted function as the investigation focus. When a
        # selected incident is a process boundary, this is a location, not a
        # backend claim that this function caused the process to abort.
        focus = None
        for item in facts["abort_observations"]:
            eid = item.get("execution_id")
            if eid is None:
                continue
            row = self.db.execute("SELECT * FROM executions WHERE id=? AND kind='function'", (eid,)).fetchone()
            if row is not None:
                focus = row
                break
        if focus is None:
            facts["parallel_relation_evidence"] = []
            return context

        focus_rows = self.db.execute("""SELECT * FROM events WHERE execution_id=?
             AND process_id=? AND ts<=? ORDER BY ts,id""",
             (focus["id"], process_id, self.anchor["ts"])).fetchall()
        focus_by_identifier = {}
        focus_values = {}
        for row in focus_rows:
            for pair in identifiers(row["message"]):
                focus_by_identifier.setdefault(pair, []).append(row)
                focus_values.setdefault(pair[0], set()).add(pair[1])

        novelty_ids = {item["event_id"] for item in facts["normal_template_novelty"]}
        deviation_ids = {item["event_id"] for item in facts["normal_range_deviations"]}
        raw = context["protected_raw_events"]
        raw_ids = {item["id"] for item in raw}
        assessments = []
        for execution in facts["same_process_overlapping_functions"][:8]:
            rows = self.db.execute("""SELECT * FROM events WHERE execution_id=?
                 AND process_id=? AND ts<=? ORDER BY ts,id""",
                 (execution["execution_id"], process_id, self.anchor["ts"])).fetchall()
            candidates = [row for row in rows if row["kind"] in ("error", "alarm", "warning")
                          or row["id"] in novelty_ids or row["id"] in deviation_ids]
            candidates = [row for row in candidates if not is_recovery(row["message"])]
            if not candidates:
                continue
            candidates = candidates[:6]
            candidate_ids = {row["id"] for row in candidates}
            candidate_pairs = set().union(*(identifiers(row["message"]) for row in candidates))
            links = []
            for row in candidates:
                for pair in identifiers(row["message"]):
                    for focus_row in sorted(focus_by_identifier.get(pair, []),
                                            key=lambda r: (r["kind"] not in ("error", "alarm"),
                                                           -r["id"]))[:2]:
                        links.append({"key": pair[0], "value": pair[1],
                                      "parallel_event_id": row["id"],
                                      "focus_event_id": focus_row["id"],
                                      "basis": "same_identifier_in_two_log_messages_not_causal_proof"})
            links = links[:8]
            differences = []
            for key in sorted({key for key, _ in candidate_pairs} & set(focus_values)):
                left = sorted(value for name, value in candidate_pairs if name == key)
                right = sorted(focus_values[key])
                if not set(left) & set(right):
                    differences.append({"key": key, "parallel_values": left[:4],
                                        "focus_values": right[:4],
                                        "basis": "different_identifiers_do_not_link_requests"})
            recovered = []
            for row in rows:
                if row["id"] in candidate_ids or not is_recovery(row["message"]):
                    continue
                pairs = identifiers(row["message"])
                # A same-execution Ready event without an ID is retained as
                # weaker evidence, never as a verified recovery of a request.
                matching = bool(pairs & candidate_pairs)
                if matching or not pairs:
                    recovered.append({"event_id": row["id"],
                                      "basis": "same_identifier" if matching else "same_execution_only"})
            recovered = recovered[:6]
            item = {"execution_id": execution["execution_id"],
                    "module": execution["module"],
                    "focus_execution_id": focus["id"],
                    "signal_event_ids": [row["id"] for row in candidates],
                    "shared_identifier_links": links,
                    "different_identifiers": differences,
                    "recovery_observations": recovered,
                    "causal_relation": "not_determined_by_backend"}
            assessments.append(item)
            for row in [*candidates,
                        *(self.db.execute("SELECT * FROM events WHERE id=?", (r["event_id"],)).fetchone()
                          for r in recovered)]:
                if row["id"] not in raw_ids and len(raw) < 32:
                    raw.append(event_dict(row))
                    raw_ids.add(row["id"])
                    self.visible.add(row["id"])
        facts["parallel_relation_evidence"] = assessments
        self.last_facts = facts
        self.last_protected_ids = [item["id"] for item in raw]
        return context
