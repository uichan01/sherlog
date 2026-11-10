"""Validate staged SEMES synthetic runs and their private annotations."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

LINE = re.compile(r"^\[(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\.\d{3})\]\[Module1\] (?:\(\s*\d+-[^)]+\) )?.+$")
RUN = re.compile(r"\[([^]]+)\] ===> Run (FUNCTION\d+|setflow)\b")
END = re.compile(r"\[([^]]+)\] ===> End (FUNCTION\d+|setflow) mode \[(SUCCESS|ABORTED)\]")
STEP = re.compile(r"Run (\d+) Step \[([^]]+)\] Process")
PROCESS_END = re.compile(r"\[FUNC_FNC_(PROC|POST)\] ===> End  mode \[(SUCCESS|ABORTED)\]")
SCAMS = re.compile(r"^\[(\d{4})/(\d\d)/(\d\d) \d\d:\d\d:\d\d\.\d{3}\]\[SCAMS\] \[(ACT|CLR|RCV)\]\[\d{7}\]\[Module1\]"
                   r"(?:\[[^\]]*\])?(?:\[Severity:\d\])?(?:\[By:[^\]]*\])?$")
PROCESS_FINAL = re.compile(r"===> \[FUNC_FNC_(PROC|POST)\] Run (SUCCESS|ABORTED)\.")


def validate_run(run_dir: Path) -> list[str]:
    errors = []
    truth = json.loads((run_dir / "ground_truth.json").read_text(encoding="utf-8"))
    metadata = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    mapping = json.loads((run_dir / "event_mapping.json").read_text(encoding="utf-8"))
    logs = run_dir / "logs"
    content = {}
    for file in logs.rglob("*.log"):
        rel = file.relative_to(logs).as_posix()
        content[rel] = file.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(content[rel], 1):
            match = LINE.fullmatch(line)
            if not match:
                errors.append(f"{rel}:{i}: invalid log format")
            else:
                try:
                    datetime.strptime(match.group(1), "%Y/%m/%d %H:%M:%S.%f")
                except ValueError:
                    errors.append(f"{rel}:{i}: invalid timestamp")
    referenced = Counter()
    for eid, positions in mapping.items():
        if not re.fullmatch(r"EVT-\d{4}", eid) or not positions:
            errors.append(f"{eid}: invalid event ID or empty mapping")
        normalized = []
        for pos in positions:
            file, line = pos["file"], pos["line"]
            if file not in content or not 1 <= line <= len(content[file]):
                errors.append(f"{eid}: missing source location")
                continue
            referenced[(file, line)] += 1
            raw = content[file][line - 1]
            normalized.append(re.sub(r"^(\[[^]]+\]\[Module1\]) \([^)]*\) ", r"\1 ", raw))
        if len(set(normalized)) > 1:
            errors.append(f"{eid}: duplicated event differs across files")
    for file, lines in content.items():
        for line in range(1, len(lines) + 1):
            if referenced[(file, line)] != 1:
                errors.append(f"{file}:{line}: mapping count {referenced[(file, line)]}")
    if any("missing source location" in error for error in errors):
        return errors

    def line_for(eid):
        positions = mapping[eid]
        pos = next((p for p in positions if "sequence_" not in p["file"]), positions[0])
        return content[pos["file"]][pos["line"] - 1]

    all_ids = (truth["core_error_ids"] + truth["evidence_event_ids"] + truth["propagation_event_ids"]
               + truth["recovered_error_ids"] + truth.get("related_alarm_event_ids", []))
    if truth["first_anomaly_event_id"]:
        all_ids.append(truth["first_anomaly_event_id"])
    all_ids.append(truth["target_process_start_event_id"])
    details = truth.get("anomaly_details") or {}
    for key in ("first_run_event_id", "repeat_run_event_id", "omission_anchor_event_id",
                "command_event_id", "flow_event_id", "open_function_run_event_id",
                "open_subfunction_start_event_id"):
        if details.get(key):
            all_ids.append(details[key])
    for reading in details.get("readings", []):
        all_ids.append(reading["event_id"])
    if any(eid not in mapping for eid in all_ids):
        errors.append("ground truth references unknown event")
        return errors
    if any("ERROR :" not in line_for(eid) for eid in truth["core_error_ids"]):
        errors.append("core error is not a direct ERROR line")
    if any("ERROR :" not in line_for(eid) for eid in truth["recovered_error_ids"]):
        errors.append("recovered error has no ERROR line")
    if "===> Run PROCESS " not in line_for(truth["target_process_start_event_id"]):
        errors.append("target process event is not a Process Run")
    # Daily SCAMS alarm files: format, file date, and one ACT line at the same time for every scenario alarm.
    scams = {f.name: f.read_text(encoding="utf-8").splitlines() for f in (run_dir / "alarm").glob("*.log")}
    for name, lines in scams.items():
        for i, line in enumerate(lines, 1):
            match = SCAMS.fullmatch(line)
            if not match or "".join(match.groups()[:3]) + ".log" != name:
                errors.append(f"alarm/{name}:{i}: invalid SCAMS line")
    linked = truth.get("scams_alarm_lines", [])
    for item in linked:
        lines = scams.get(item["file"], [])
        line = lines[item["line"] - 1] if 1 <= item["line"] <= len(lines) else ""
        log_line = line_for(item["event_id"])
        if (f"[ACT][{item['alarm_id']}]" not in line or line[:25] != log_line[:25]
                or f"[{int(item['alarm_id'])}]" not in log_line):
            errors.append("SCAMS alarm does not match scenario alarm")
    if sorted(item["event_id"] for item in linked) != sorted(truth.get("related_alarm_event_ids", [])):
        errors.append("scenario alarm missing from SCAMS file")
    # labels.jsonl: one answer per line of logs/ and alarm/, at that line's time, linked to event_mapping.
    labels = [json.loads(line) for line in (run_dir / "labels.jsonl").read_text(encoding="utf-8").splitlines()]
    files = {**{("Module1", name): lines for name, lines in content.items()},
             **{("alarm", name): lines for name, lines in scams.items()}}
    keys = Counter((label["source_root"], label["source_file"], label["line_no"]) for label in labels)
    if keys != Counter((root, name, i) for (root, name), lines in files.items() for i in range(1, len(lines) + 1)):
        errors.append("labels do not cover every line once")
    for label in labels:
        lines = files.get((label["source_root"], label["source_file"]), [])
        if not 1 <= label["line_no"] <= len(lines):
            continue
        eid = label["generator_event_id"]
        if lines[label["line_no"] - 1][1:24] != label["ts"].replace("-", "/").replace("T", " "):
            errors.append("label time differs from its line")
            break
        if label["source_root"] == "Module1" and {"file": label["source_file"], "line": label["line_no"]} not in mapping.get(eid, []):
            errors.append("label event ID does not match event_mapping")
            break

    own_lines = [(eid, line_for(eid)) for eid in mapping]
    starts, ends = Counter(), Counter()
    sub_starts, sub_ends = Counter(), Counter()
    processes = []
    current_process = None
    pending_process = None
    active_calls = None
    for eid, line in own_lines:
        if "===> Run PROCESS " in line:
            active_calls = None
            current_process = {"id": eid, "steps": [], "calls": [], "status": None,
                               "ended": False, "final_status": None,
                               "kind": "POST" if "[FUNC_FNC_POST]" in line else "PROC",
                               "recipe": re.search(r"/([^/\s]+)\.rcp ", line).group(1),
                               "start": line[1:24], "end": None}
            processes.append(current_process)
        match = RUN.search(line)
        if match:
            starts[match.groups()] += 1
            if active_calls is not None:
                active_calls.append(match.groups())
        match = END.search(line)
        if match:
            ends[match.group(1), match.group(2)] += 1
        match = re.search(r"\b(subfunction\d+) Start\.", line)
        if match:
            sub_starts[match.group(1)] += 1
        match = re.search(r"\b(subfunction\d+) End\.", line)
        if match:
            sub_ends[match.group(1)] += 1
        match = STEP.search(line)
        if match:
            if current_process is None:
                errors.append("step outside process")
                continue
            current_process["steps"].append((int(match.group(1)), match.group(2)))
            active_calls = []
            current_process["calls"].append(active_calls)
        match = PROCESS_END.search(line)
        if match:
            if current_process is None:
                errors.append("process End without Run")
            else:
                current_process["ended"] = True
                current_process["status"] = match.group(2)
                pending_process = current_process
                current_process = None
                active_calls = None
        match = PROCESS_FINAL.search(line)
        if match:
            if pending_process is None:
                errors.append("process final Run without End")
            else:
                pending_process["final_status"] = match.group(2)
                pending_process["end"] = line[1:24]
                pending_process = None
        if metadata["scenario"] == "RS2" and eid == details.get("open_subfunction_start_event_id"):
            active_calls = None
    scenario = metadata["scenario"]
    expected_open_calls = Counter()
    if scenario == "RS2":
        target = truth["investigation_targets"][0]
        expected_open_calls[(target["submodule"], target["function"])] = 1
    if starts - ends != expected_open_calls or ends - starts:
        errors.append("function Run/End mismatch")
    expected_missing_sub_ends = 1 if scenario in ("S2", "RS2") or (
        metadata["scenario"] == "S3" and (truth.get("anomaly_details") or {}).get("type") == "missing_subfunction_end") else 0
    if sum(sub_starts.values()) - sum(sub_ends.values()) != expected_missing_sub_ends:
        errors.append("subfunction Start/End mismatch")
    expected_process_count = 1 + metadata.get("background_process_runs", 0) + metadata.get("post_process_runs", 0)
    if len(processes) != expected_process_count or any(
        (not p["ended"] and not (scenario == "RS2" and i == 0)) or
        (p["ended"] and p["status"] != p["final_status"])
        for i, p in enumerate(processes)):
        errors.append("process Run/End mismatch")
    if processes and processes[0]["id"] != truth["target_process_start_event_id"]:
        errors.append("target process ID mismatch")
    # One PM runs one process at a time. An interrupted run has no end and is checked by its start only.
    spans = sorted((p["start"], p["end"] or p["start"]) for p in processes)
    if any(later[0] <= earlier[1] for earlier, later in zip(spans, spans[1:])):
        errors.append("processes overlap in time")
    from generate_dataset import RECIPE_STEPS
    expected_steps = RECIPE_STEPS[metadata["recipe"]]
    # PROC and POST run as a set: a POST follows every PROC that ends SUCCESS, and nothing else does.
    for previous, process in zip([None] + processes, processes + [None]):
        after_success = previous is not None and previous["kind"] == "PROC" and previous["final_status"] == "SUCCESS"
        if after_success != (process is not None and process["kind"] == "POST"):
            errors.append("PROC/POST set mismatch")
    for process_index, process in enumerate(processes):
        steps = process["steps"]
        recipe_steps = RECIPE_STEPS[process["recipe"]]
        if steps != [(i, name) for i, (name, _) in enumerate(recipe_steps[:len(steps)], 1)]:
            errors.append(f"process {process_index + 1} recipe step order mismatch")
        for index, calls in enumerate(process["calls"]):
            expected = [(sub, func) for sub, func, _ in recipe_steps[index][1]]
            if process_index == 0 and scenario == "RS0" and index == 3:
                expected[-1:] = [("AGN_GSP", "setflow"), ("PHY_GAS01", "setflow")]
            if (process_index == 0 and metadata["scenario"] == "S3" and index == 1
                    and (truth.get("anomaly_details") or {}).get("type") == "function_repeat"):
                expected.append(expected[-1])
            if calls != expected:
                errors.append(f"process {process_index + 1} step {index + 1} function structure mismatch")
        if process_index > 0 and (len(steps) != len(recipe_steps) or process["status"] != "SUCCESS"):
            errors.append(f"background process {process_index} incomplete")
    target_steps = processes[0]["steps"] if processes else []
    if metadata["scenario"] in ("S0", "S3", "S4") and len(target_steps) != len(expected_steps):
        errors.append("successful scenario did not complete recipe")
    if scenario in ("S1", "S2", "S5", "RS2") and len(target_steps) != 2:
        errors.append("abort did not stop at target step")
    if scenario in ("RS0", "RS1") and len(target_steps) != 4:
        errors.append("interlock/gas scenario did not stop at Etch step")
    status = truth["expected_process_status"]
    actual_status = "INTERRUPTED" if processes and not processes[0]["ended"] else processes[0]["status"] if processes else None
    if actual_status != status:
        errors.append("process final status mismatch")
    if truth["has_core_error"] != bool(truth["core_error_ids"]):
        errors.append("core error flag mismatch")
    if scenario == "S0":
        if status != "SUCCESS" or truth["core_error_ids"] or truth["first_anomaly_event_id"]:
            errors.append("S0 injection mismatch")
        if not truth["recovered_error_ids"]:
            errors.append("S0 missing recovered error")
    elif scenario in ("S1", "S2", "S5"):
        if status != "ABORTED" or len(truth["core_error_ids"]) != 1 or not truth["investigation_targets"]:
            errors.append(f"{scenario} injection mismatch")
        if len(truth["propagation_event_ids"]) != (6 if scenario == "S5" else 4):
            errors.append("abort propagation mismatch")
        if scenario == "S1" and truth["first_anomaly_event_id"] != truth["core_error_ids"][0]:
            errors.append("S1 first anomaly mismatch")
        if scenario == "S2":
            first = truth["first_anomaly_event_id"]
            if first == truth["core_error_ids"][0] or "WARNING :" not in line_for(first):
                errors.append("S2 delay warning mismatch")
            if first >= truth["core_error_ids"][0]:
                errors.append("S2 first anomaly is not before error")
        if scenario == "S5":
            alarm_ids = truth.get("related_alarm_event_ids", [])
            if details.get("type") != "direct_error_with_propagation" or len(alarm_ids) != 2 or any("ALARM OCCURRED" not in line_for(eid) for eid in alarm_ids):
                errors.append("S5 related alarm mismatch")
            alarm_files = {next(p["file"] for p in mapping[eid] if "sequence_" not in p["file"]) for eid in alarm_ids}
            target_sub = truth["investigation_targets"][0]["submodule"]
            unrelated_files = [next(p["file"] for p in mapping[eid] if "sequence_" not in p["file"])
                               for eid in truth["recovered_error_ids"]]
            if (len(alarm_files) != 2 or len(unrelated_files) < 2
                    or any(f"/{target_sub}_" in file for file in unrelated_files)):
                errors.append("S5 unrelated events not distributed")
            if alarm_ids and not (truth["core_error_ids"][0] < alarm_ids[0] < alarm_ids[1]):
                errors.append("S5 alarm order mismatch")
    elif scenario in ("S3", "S4"):
        if status != "SUCCESS" or truth["core_error_ids"] or not truth["investigation_targets"] or not truth["first_anomaly_event_id"]:
            errors.append(f"{scenario} injection mismatch")
        if any("ERROR :" in line for _, line in own_lines):
            errors.append(f"{scenario} has unintended ERROR")
        if scenario == "S3":
            if details.get("type") == "function_repeat":
                if details.get("repeat_run_event_id") != truth["first_anomaly_event_id"] or "===> Run " not in line_for(details["repeat_run_event_id"]):
                    errors.append("S3 repeat evidence mismatch")
            elif details.get("type") == "missing_subfunction_end":
                anchor = details["omission_anchor_event_id"]
                end_id = truth["first_anomaly_event_id"]
                sub_name_match = re.search(r"(subfunction\d+) Start\.", line_for(anchor))
                between = [line_for(eid) for eid in mapping if anchor < eid < end_id]
                if (not sub_name_match or "===> End " not in line_for(end_id)
                        or any(f"{sub_name_match.group(1)} End." in line for line in between)):
                    errors.append("S3 missing End evidence mismatch")
            else:
                errors.append("S3 unknown structural variant")
        if scenario == "S4":
            readings = details.get("readings", [])
            if details.get("type") != "parameter_change" or len(readings) != 3 or len(truth["evidence_event_ids"]) != 3:
                errors.append("S4 parameter evidence count mismatch")
            else:
                values = [reading["value"] for reading in readings]
                if any(f"temp : {value:.1f}" not in line_for(reading["event_id"]) for reading, value in zip(readings, values)):
                    errors.append("S4 parameter value mismatch")
                baseline = details["baseline"]
                pattern = details.get("pattern")
                if pattern == "shift" and not all(value > baseline + 4 for value in values):
                    errors.append("S4 shift condition mismatch")
                elif pattern == "gradual" and not all(a < b for a, b in zip(values, values[1:])):
                    errors.append("S4 gradual condition mismatch")
                elif pattern == "volatility" and not (all(abs(value - baseline) > 4 for value in values)
                                                       and values[0] > baseline > values[1]
                                                       and values[2] > baseline):
                    errors.append("S4 volatility condition mismatch")
    elif scenario == "RS0":
        chain = [line_for(eid) for eid in truth["propagation_event_ids"]]
        if (status != "ABORTED" or len(truth["core_error_ids"]) != 1
                or "Gas flow below setpoint" not in line_for(truth["core_error_ids"][0])
                or len(chain) != 5 or "PHY_GAS01] ===> End setflow" not in chain[0]
                or "AGN_GSP] ===> End setflow" not in chain[1]
                or not (details.get("command_event_id") < details.get("flow_event_id") < truth["core_error_ids"][0])):
            errors.append("RS0 gas chain mismatch")
    elif scenario == "RS1":
        if (status != "ABORTED" or truth["core_error_ids"] or len(truth["related_alarm_event_ids"]) != 1
                or len(truth["propagation_event_ids"]) != 4 or details.get("type") != "alarm_only_interlock"
                or any("Sensor Read Error" in line or "ATM" in line for _, line in own_lines)):
            errors.append("RS1 alarm-only interlock mismatch")
    elif scenario == "RS2":
        cutoff = line_for(details["open_subfunction_start_event_id"])[:25]
        if (status != "INTERRUPTED" or truth["core_error_ids"] or truth["propagation_event_ids"]
                or details.get("type") != "abrupt_log_cutoff" or not expected_open_calls
                or any(line[:25] > cutoff for lines in [*content.values(), *scams.values()] for line in lines)
                or any("ABORTED" in line for _, line in own_lines if _ in truth["evidence_event_ids"])):
            errors.append("RS2 interrupted execution mismatch")
    return errors


def validate_dataset(root: Path) -> list[str]:
    errors = []
    for run in sorted(p for p in root.iterdir() if p.is_dir()):
        errors.extend(f"{run.name}: {item}" for item in validate_run(run))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[1] / "datasets" / "synthetic")
    args = parser.parse_args()
    errors = validate_dataset(args.dataset)
    if errors:
        print("\n".join(errors))
        raise SystemExit(1)
    print(f"Validated {sum(p.is_dir() for p in args.dataset.iterdir())} runs")


if __name__ == "__main__":
    main()
