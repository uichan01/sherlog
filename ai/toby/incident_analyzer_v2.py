"""Toby v2 output: observed positions and LLM causal interpretation are separate."""
from __future__ import annotations

from .incident_analyzer import FINAL, SEARCH, analyze
from .llm_tools_v2 import InvestigationToolsV2

SEARCH_V2 = SEARCH + """
Approved normal statistics describe stored Function-run means or execution
durations. Native sample ranges describe individual raw readings. They are
different quantities: never apply an approved mean range as a per-reading
limit. When native samples are missing or partial, use approved statistics
and disclose which raw comparisons cannot be performed. retrieval_scope,
when present, limits the available corpus; never claim whole-day coverage.
input_quality contains source rows that lack a timestamp or PM. They are not
ordered or attributed to this incident. File neighbors show physical positions
only. Their string source IDs are not citable integer event IDs. Do not infer
timestamps, causality, recovery, or complete coverage from these rows.
ERROR_SIGNAL_CANDIDATE means a recorded marker requiring investigation, not a
confirmed failure; verify surrounding execution and recovery before explaining it.
When incident.selected_rule_observation is present, it is a backend-calculated
observation for the selected event, with original raw evidence and any normal
reference values. Use its recorded type and measurements without trying to
rediscover a statistical or pairing rule from the trigger line. The trigger
may be an ordinary Run or End, not the cause. A duration difference in an
interrupted execution can be a consequence of the interruption. If
native_pairing_disagreement is present, state the conflicting reconstruction
and do not treat either reconstructed status as proof of a physical cause.
Before finishing, inspect both the selected execution chain and relevant same-PM activity.
The observed_facts section lists direct signals, earlier same-execution observations,
normal-range deviations, open execution tails, and time-overlapping other executions.
These are generic search positions, not a supplied diagnosis. Do not follow only the
parent/child ABORT chain when other modules or concurrent executions have evidence.
Use get_events_around for time-overlapping evidence and get_execution_context for
execution relationships when needed. Time overlap alone does not prove causality.
For a selected ERROR or alarm, also inspect its own execution AFTER the event
for retry, recovery, recurrence and terminal status. A pre-incident search alone
cannot establish its outcome. Do not stop merely because the selected error
message was found again. Seek additional explanatory evidence; when none is
available, report that the cause remains unknown without inventing one.
For alarms without an execution ID, inspect lifecycle records of the same PM
and alarm code. CLR is an observed alarm clear; RCV is a received response or
operator action and alone does not establish clearance or hardware repair.
"""

FINAL_V2 = FINAL + """
The selected incident is the question, not an independently discovered cause.
Do not just paraphrase its ERROR/alarm as the diagnosis. Explain what additional
raw evidence establishes about the preceding sequence, possible cause, recovery,
or later outcome, and what remains unknown. Cite those additional raw IDs in
evidence_event_ids or counter_event_ids. If no additional explanatory evidence
was obtained, explicitly state that the occurrence is confirmed but its cause
is unknown; do not claim root-cause discovery or invent a separate candidate.
For the selected event, include relation_reason explaining what the additional
evidence contributes and why it relates to this incident. Listing surrounding
IDs without explaining their relationship is not a causal explanation.
Preserve recovery observations recognized during search in the final answer.
signal_lifecycles distinguishes recovery before a later incident from recovery
after the selected signal. A selected error that later recovered still occurred:
retain it as an observation with recovered status and cite its recovery record.
A successful execution End alone does not prove that every earlier warning
was resolved. Review subsequent recurrence and request/channel identity.
For recurrence or ambiguous recovery use uncertainty, not a claim of lasting
recovery. Recovery evidence is not evidence of a physical hardware cause.
For an alarm, same_pm_alarm_id_clear means ACT was followed by CLR for that
PM/code. Cite CLR as outcome/counter evidence and describe alarm clearance,
not hardware recovery. RCV alone does not prove clearance. Preserve uncertainty
when another ACT occurs before a unique CLR or activation recurs after CLR.
Use verified_input_conditions as authoritative metadata. A null
pairing_disagreement means NO reported reconstruction conflict; a null
restricted_retrieval_scope means NO automatic corpus restriction; zero
unpositioned_event_count means NO excluded unpositioned rows. Do not invent
these limitations, and do not treat a missing optional metadata field as a
data failure. Mention only actually observed limitations, in plain Korean.
Unavailable normal raw samples do not mean approved statistics are absent:
check approved_statistics_available separately.
Distinguish approved execution-mean statistics from descriptive raw-sample
ranges. Preserve limitations from normal_reference_status and retrieval_scope.
When input_quality is present, state the incomplete coverage. Its unpositioned
excerpts have no established chronological or execution relationship. Never use
their string IDs in roles or findings, invent times, or call them the first cause.
An ERROR_SIGNAL_CANDIDATE is a marker to review, not proof of a failed execution.
Treat selected_rule_observation as a calculation or pairing observation, not a
causal conclusion. Cite its visible raw start/end or measurement events when
describing it. Explicitly explain the selected observation and its supplied
measurements in a finding; do not replace a statistical or structural incident
with a different nearby ERROR. Separately identify what could explain the
observation and what remains unconfirmed. A normal-range difference alone does not establish why it
occurred. If it co-occurs with an ABORT or missing End, distinguish a possible
downstream effect from a preceding abnormal signal. Preserve any reported
native_pairing_disagreement as an analysis limitation.
In addition to the required keys, include a roles object with:
first_observed_signal_id (integer or null), abort_observation_event_ids (array of integers),
last_observed_event_id (integer or null), parallel_context_event_ids (array of integers),
and cause_status (direct_log_evidence|plausible|unknown).
first_observed_signal_id and primary_event_id have different purposes.
first_observed_signal_id is the earliest raw event that shows an abnormal observation
relevant to the selected incident. Compare the timestamp and execution association
of earlier measurements, stated targets, normal-reference deviations, direct error
messages, and recovery records before choosing it. A measurement may be the first
signal even when a later explicit error is clearer. Do not choose an ordinary Run,
command, or unrelated or recovered earlier event solely because it occurred first.
The paired_measurement_target_differences section reports values stated together
in one raw event. A difference alone does not establish a fault; check its size,
available tolerance, execution link, later error, and recovery. Before returning,
inspect the supporting raw IDs of each direct error. If an earlier supporting ID
already shows a relevant abnormal measurement, use that earlier ID for
first_observed_signal_id while retaining the clearer error as primary_event_id.
The signal_lifecycles section reports observed recovery and recurrence in the
same execution, with raw IDs. If a signal recovered before the incident and no
relevant recurrence or cross-execution link is observed, keep it as a historical
observation, not the first signal of this incident or a strong cause candidate.
Do not infer physical recovery or unrelatedness from a recovery word alone;
check the supplied execution, request/channel identifiers, and later events.
Use null if the available raw events do not establish a first abnormal observation.
For a non-null first_observed_signal_id, include a finding whose event_id is that
ID and describe both its abnormal observation and its incident link. Being cited
as supporting context, sharing an execution, or preceding an ERROR does not make
a command or ordinary waiting message abnormal. Use per-event normal comparisons
with the matching recipe/Step/unit. A possible incident relationship and an
unconfirmed physical cause can coexist. Review earlier retained observations;
do not substitute the first row of a later page for an earlier relevant signal.
primary_event_id is the single most informative raw event for an engineer to open
first. It may be later than first_observed_signal_id and may be a clearer direct
error message. Do not copy primary_event_id into first_observed_signal_id by default.
Keep both IDs tied to visible raw events; cite earlier supporting measurements in
findings when they explain a later direct error. Neither field proves physical cause.
ABORT observations record the execution sequence; they do not prove
which operation caused another to stop. The last observed event identifies the end of
the supplied capture for an open execution, not a proven PC shutdown. Cite only raw
event IDs shown in the context. If there are multiple independent signals, use findings
for each and do not invent one common root cause. Write descriptions in Korean.
Before selecting a representative event, review abnormal raw events from overlapping
functions as well as the aborted execution. Compare shared identifiers, explicit
cross-module messages, recovery or Ready records, and whether a later failure belongs
to the same request or channel. If a parallel warning recovered, mark its
recovery_status as recovered and do not treat time proximity alone as a causal link.
If a parallel event remains relevant or uncertain, list its raw ID in
parallel_context_event_ids and explain the relation in findings. If the log gives no
link between concurrent events, use not_established rather than assuming causality.
Keep an independent direct error or measurement in findings even when an earlier
parallel warning exists.
For each separately recorded ERROR in an execution that aborts within the
selected Process, report a separate finding. An ERROR in one child does not
need to cause another child's ERROR to be relevant to the interrupted
Process. If its own execution aborts before the Process abort, describe that
observed link; do not claim the two errors share a physical cause.
An isolated normal-range deviation in another Step or measurement channel
is not the first signal of this incident without an execution/request link,
an explicit cross-module log link, or direct-error evidence citing that row.
For an open execution with no abnormal event, keep first_observed_signal_id
null and report the last observed unfinished child in last_observed_event_id.
last_observed_event_id is applicable ONLY when incident.kind is
OPEN_AT_CAPTURE_END or END_NOT_RECORDED. For every other incident kind,
including an execution with a recorded ABORTED End, return
last_observed_event_id: null. Do not use this field for the latest event in
the Process, the source file, another execution, or the overall capture.
For an applicable open incident, choose only a raw event actually supplied
for that unfinished execution or its unfinished child. If that raw event
has not been supplied, retrieve it or return null. An ID in an execution
summary alone is not permission to cite the unseen event. Never extrapolate
an event ID from a numeric sequence.
"""


def analyze_v2(tools: InvestigationToolsV2, *, base_url: str | None, model: str | None,
               dry_run: bool = False, rounds: int = 10,
               final_system: str | None = None, search_system: str | None = None,
               search_ledger: bool = False) -> dict:
    result = analyze(tools, base_url=base_url, model=model, dry_run=dry_run,
                     rounds=rounds, final_system=final_system or FINAL_V2,
                     search_system=search_system or SEARCH_V2,
                     search_ledger=search_ledger)
    result["strategy"] = "Toby-v2"
    if dry_run:
        return result

    facts = tools.last_facts
    result["observed_roles"] = {
        "explicit_signal_event_ids": [item["event_id"] for item in facts["explicit_signals"]],
        "normal_deviation_event_ids": [item["event_id"] for item in facts["normal_range_deviations"]],
        "abort_observation_event_ids": [item["event_id"] for item in facts["abort_observations"]],
        "open_tail_event_ids": [item["last_event_id"] for item in facts["open_execution_tails"]],
        "same_pm_other_execution_signal_ids": [item["event_id"] for item in facts["same_pm_other_execution_activity"]["signal_events"]],
        "investigation_entry_event_id": tools.suggested_entry_id,
        "entry_selection_basis": tools.suggestion_basis,
        "causal_link_proven_by_backend": False,
    }
    visible = set(result["final_input_raw_event_ids"])
    visible.add(tools.anchor["id"])
    roles = result["answer"].get("roles")
    role_ids = []
    issues = []
    if not isinstance(roles, dict):
        issues.append("roles_missing_or_invalid")
    else:
        for key in ("first_observed_signal_id", "last_observed_event_id"):
            value = roles.get(key)
            if value is not None:
                if type(value) is not int:
                    issues.append(f"{key}_not_integer_or_null")
                else:
                    role_ids.append(value)
        for key in ("abort_observation_event_ids", "parallel_context_event_ids"):
            value = roles.get(key)
            if not isinstance(value, list) or any(type(x) is not int for x in value):
                issues.append(f"{key}_not_integer_array")
            else:
                role_ids.extend(value)
        if roles.get("cause_status") not in ("direct_log_evidence", "plausible", "unknown"):
            issues.append("cause_status_invalid")
        if (roles.get("last_observed_event_id") is not None
                and tools.incident.get("kind") not in ("OPEN_AT_CAPTURE_END", "END_NOT_RECORDED")):
            issues.append("last_observed_event_id_not_applicable_to_incident")
    invalid_role_ids = sorted({x for x in role_ids if x not in visible})
    if invalid_role_ids:
        issues.append("role_event_id_not_in_final_input")
    result["role_schema_issues"] = issues
    result["invalid_role_citation_ids"] = invalid_role_ids
    result["role_warnings"] = []
    abort_ids = set(result["observed_roles"]["abort_observation_event_ids"])
    if (result["answer"].get("primary_event_id") in abort_ids
            and tools.suggested_entry_id not in abort_ids):
        result["role_warnings"].append("legacy_primary_points_to_abort_after_earlier_observation")
    if tools.suggested_entry_id not in visible:
        result["role_warnings"].append("investigation_entry_missing_from_final_raw_input")

    known = {item["event_id"] for item in result["sources"]}
    for event_id in sorted((set(role_ids) | {tools.suggested_entry_id}) & visible):
        if event_id in known:
            continue
        row = tools.db.execute("SELECT source_file,source_line,module,ts FROM events WHERE id=?",
                               (event_id,)).fetchone()
        result["sources"].append({"event_id": event_id, "source_file": row[0],
                                  "source_line": row[1], "source_module": row[2], "ts": row[3]})
    result["sources"].sort(key=lambda item: item["event_id"])
    if issues and result["status"] == "VALID_CITATIONS":
        result["status"] = "INVALID_ROLE_OUTPUT"
    return result
