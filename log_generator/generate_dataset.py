"""SEMES synthetic dataset generator (S0-S5, RS0-RS2).

Uses the supplied generator's recipe topology, names and line formatting. All
timing and parameter distributions below are synthetic evaluation assumptions.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(__file__).resolve().parent / "log_gen.py"
SOURCE_NAME = str(SOURCE.relative_to(PROJECT_ROOT)).replace("\\", "/")  # metadata.json의 표시. 이 생성기가 만든 실행 폴더인지 본다
spec = importlib.util.spec_from_file_location("semes_supplied_log_gen", SOURCE)
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)

SCENARIOS = {
    "S0": ("normal_recovered", False),
    "S1": ("direct_error_abort", True),
    "S2": ("execution_delay", True),
    "S3": ("execution_structure_change", False),
    "S4": ("parameter_change", False),
    "S5": ("complex_error", True),
    "RS0": ("gas_flow_abort_chain", True),
    "RS1": ("vacuum_interlock_alarm_only", True),
    "RS2": ("pc_shutdown_incomplete_log", False),
}
DEFAULT_COUNTS = {"S0": 10, **{f"S{i}": 5 for i in range(1, 6)},
                  "RS0": 5, "RS1": 5, "RS2": 5}
BASE_TIME = datetime(2026, 10, 6, 8, 0, 0)
BACKGROUND_FUNCTIONS = 300
MIN_BACKGROUND_PROCESSES = 10
MIN_LOG_LINES = 6500
# Synthetic assumption: FUNC_FNC_POST (ISD, no wafer) runs its own recipe after
# every PROC that ends SUCCESS, with the same line structure minus LOT·wafer·slot
# (mentor, 10-29). Not confirmed against real POST logs yet.
POST_SUBMODULE = "FUNC_FNC_POST"
PROCESS_SUBMODULES = (legacy.PROC_SUBMODULE, POST_SUBMODULE)
POST_RECIPES = ["TEST_ISD_01", "TEST_ISD_02"]


def build_post_steps(recipe: str):
    """Steps of a POST recipe, fixed by its name like the PROC recipes; 3-5 steps."""
    rng = random.Random(legacy._recipe_seed(recipe))
    subs = legacy.SUBMODULES[legacy.PROC_MODULE]
    return [(rng.choice(legacy.PROCESS_STEPS),
             [(sub, *rng.choice(legacy.FUNCTIONS[legacy.PROC_MODULE][sub])) for sub in rng.sample(subs, rng.randint(1, 3))])
            for _ in range(rng.randint(3, 5))]


RECIPE_STEPS = {**legacy.RECIPE_STEPS, **{recipe: build_post_steps(recipe) for recipe in POST_RECIPES}}

# Per-line answer labels (labels.jsonl) use the parser's output field names
# (docs/architecture/DATA_ARCHITECTURE.md 6). Each call site states what it
# writes; level follows the design doc's level rules (6.3) unless given.
PROCESS_EVENTS = {"process_run", "process_end", "process_result", "process_note", "step_run"}
LEVELS = {"error": "ERROR", "alarm_act": "WARN", "subfunction_start": "DEBUG", "subfunction_end": "DEBUG",
          "runtime": "DEBUG", "param": "DEBUG"}
SCAMS_EVENTS = {"ACT": "alarm_act", "CLR": "alarm_clr", "RCV": "alarm_rcv"}

# Daily SCAMS alarm file (dummy_logs/Alarm log format.txt). Scenario alarms come
# from the module log's ALARM OCCURRED lines; background alarms imitate the
# format sample. The first background CLR line leaves out Severity on purpose.
SCENARIO_ALARM = re.compile(r"ALARM OCCURRED : \[(\d+)\] (.+)$")
SCAMS_BACKGROUND = [
    ("0160722", "submodule1 WARNING alarm occurred!", 1),
    ("0164034", "submodule2 Warning! Leak rate is over than warning limitation.", 1),
    ("0160697", "V_ITK Hardware Interlock with RF Generator", 2),
]


def dump(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _ours(run_dir: Path) -> bool:
    """이 생성기가 만든 실행 폴더인지. metadata.json에 생성기 표시가 있어야 한다."""
    marker = run_dir / "metadata.json"
    try:
        return not run_dir.is_symlink() and json.loads(marker.read_text(encoding="utf-8")).get("source_generator") == SOURCE_NAME
    except (OSError, ValueError, AttributeError):  # 없거나 깨졌거나 JSON 객체가 아니면 남의 폴더로 본다
        return False


@dataclass
class Event:
    id: str
    dt: datetime
    submodule: str
    loc: str
    message: str
    label: dict


class RunBuilder:
    def __init__(self, scenario: str, ordinal: int, seed: int, variation: float, noise: float, pm: str = "Module1"):
        self.scenario = scenario
        self.pm = pm
        self.ordinal = ordinal
        self.seed = seed
        self.rng = random.Random(seed)
        self.variation = variation
        self.noise = noise
        self.events: list[Event] = []
        self.recipe = "TEST_RCP_03" if scenario in ("RS0", "RS1") else self.rng.choice(legacy.RECIPE_NAMES)
        self.steps = legacy.RECIPE_STEPS[self.recipe]
        self.post_recipe = POST_RECIPES[legacy.RECIPE_NAMES.index(self.recipe) % len(POST_RECIPES)]
        self.start = BASE_TIME + timedelta(hours=13, minutes=ordinal * 2, milliseconds=self.rng.randrange(1000)) if scenario == "RS2" else BASE_TIME + timedelta(minutes=ordinal * 17, milliseconds=self.rng.randrange(1000))
        self.core_error_ids: list[str] = []
        self.propagation_ids: list[str] = []
        self.recovered_error_ids: list[str] = []
        self.first_anomaly_event_id: str | None = None
        self.evidence_ids: list[str] = []
        self.target: dict | None = None
        self.status = "SUCCESS"
        self.background_process_count = 0
        self.target_process_start_event_id: str | None = None
        self.anomaly_details: dict | None = None
        self.related_alarm_ids: list[str] = []
        self.omission_anchor_id: str | None = None
        self.parameter_readings: list[dict] = []
        self.wafer_id: str | None = None  # set by the site generator: a `wafer id :` line follows each Run in that PROC

    def add(self, dt: datetime, sub: str, message: str, source_file: str | None = None, **label) -> str:
        """label: event_type and, where the line has them, function, args, status, params [(name, value, unit)], level."""
        eid = f"EVT-{len(self.events) + 1:04d}"
        loc = legacy.fmt_loc(self.rng.randint(100, 899), source_file or legacy.PROC_FILE_NAME)
        self.events.append(Event(eid, dt, sub, loc, message, label))
        return eid

    def process(self, dt: datetime, message: str, name: str = legacy.PROC_SUBMODULE, **label) -> str:
        return self.add(dt, name, message, **label)

    def function(self, start: datetime, sub: str, func: str, args: list[str], mode: str):
        """Return (end, status); mode selects one controlled execution path."""
        dt = start
        suffix = " " + " ".join(args) if args else ""
        self.add(dt, sub, f"[{sub}] ===> Run {func}{suffix} mode.", event_type="function_run", function=func, args=args)
        if self.wafer_id:  # fixed for the whole PROC (mentor, 10-29); the dummy drew a new one per line
            self.add(dt, sub, f"wafer id : {self.wafer_id}", event_type="info")
        dt += timedelta(milliseconds=self.rng.randint(2, 12))
        count = 3 if mode == "parameter" else self.rng.randint(1, 3)
        for j in range(count):
            number = 2 if mode == "parameter" else self.rng.randint(1, 5)
            name = f"subfunction{number}"
            sub_start_id = self.add(dt, sub, f"{name} Start.", event_type="subfunction_start")
            base = legacy.SUBFUNC_BASE_MS[number]
            duration = max(2, round(base * (1 + self.rng.uniform(-self.variation, self.variation))))
            if mode == "delay" and j == count - 1:
                # Observable warning precedes the direct timeout; relation is a
                # generator rule, not a verified physical root cause.
                dt += timedelta(milliseconds=3000)
                anomaly = self.add(dt, sub, f"WARNING : {name} running longer than expected", event_type="info", level="WARN")
                self.first_anomaly_event_id = anomaly
                self.evidence_ids.append(anomaly)
                dt += timedelta(milliseconds=2000)
                err = self.add(dt, sub, "ERROR : WaitSeconds Error", event_type="error")
                self.core_error_ids.append(err)
                self.evidence_ids.append(err)
                dt += timedelta(milliseconds=self.rng.randint(1, 10))
                end = self.add(dt, sub, f"[{sub}] ===> End {func} mode [ABORTED]", event_type="function_end", function=func, status="ABORTED")
                self.propagation_ids.append(end)
                return dt, "ABORTED"
            dt += timedelta(milliseconds=duration)
            # Parameter baseline is conditional on recipe and subfunction.
            baseline = 25 + 3 * legacy.RECIPE_NAMES.index(self.recipe) + number
            value = baseline + self.rng.gauss(0, max(0.01, self.variation * 2))
            if mode == "parameter":
                pattern = ("shift", "gradual", "volatility")[(self.ordinal - 1) % 3]
                offset = {"shift": [5, 5, 5], "gradual": [2, 4, 6],
                          "volatility": [5, -5, 6]}[pattern][j]
                value += offset
            parameter_id = self.add(dt, sub, f"submodule{number} temp : {value:.1f}",
                                    event_type="param", params=[("temp", float(f"{value:.1f}"), None)])
            if mode == "parameter":
                self.parameter_readings.append({"event_id": parameter_id, "value": round(value, 1)})
                self.evidence_ids.append(parameter_id)
                if j == 0:
                    self.first_anomaly_event_id = parameter_id
            dt += timedelta(milliseconds=self.rng.randint(1, 3))
            if mode == "omit_end" and j == count - 1:
                self.omission_anchor_id = sub_start_id
                self.evidence_ids.append(sub_start_id)
            else:
                self.add(dt, sub, f"{name} End.", event_type="subfunction_end")
            dt += timedelta(milliseconds=self.rng.randint(1, 4))

        if mode == "recover":
            dt += timedelta(milliseconds=3000)
            err = self.add(dt, sub, "ERROR : Timeout Error", event_type="error")
            self.recovered_error_ids.append(err)
            dt += timedelta(milliseconds=self.rng.randint(10, 40))
            self.add(dt, sub, "WARNING : retry after Timeout Error", event_type="info", level="WARN")
            dt += timedelta(milliseconds=self.rng.randint(15, 40))
            self.add(dt, sub, "Retry SUCCESS.", event_type="info")
        elif mode == "abort":
            err = self.add(dt, sub, "ERROR : Sensor Read Error", event_type="error")
            self.core_error_ids.append(err)
            self.first_anomaly_event_id = err
            self.evidence_ids.append(err)
            dt += timedelta(milliseconds=self.rng.randint(1, 10))
            end = self.add(dt, sub, f"[{sub}] ===> End {func} mode [ABORTED]", event_type="function_end", function=func, status="ABORTED")
            self.propagation_ids.append(end)
            return dt, "ABORTED"
        elif self.rng.random() < self.noise:
            self.add(dt, sub, "WARNING : transient wait, recovered", event_type="info", level="WARN")

        runtime = (dt - start).total_seconds()
        self.add(dt, sub, f"Runtime is {runtime:.3f}(sec)", event_type="runtime",
                 params=[("runtime", float(f"{runtime:.3f}"), "sec")])
        dt += timedelta(milliseconds=self.rng.randint(1, 10))
        end_id = self.add(dt, sub, f"[{sub}] ===> End {func} mode [SUCCESS]", event_type="function_end", function=func, status="SUCCESS")
        if mode == "omit_end":
            self.first_anomaly_event_id = end_id
            self.evidence_ids.append(end_id)
        return dt, "SUCCESS"

    def gas_failure(self, start: datetime):
        """Nested call chain; only the physical gas module writes the direct error."""
        self.add(start, "AGN_GSP", "[AGN_GSP] ===> Run setflow mode.", event_type="function_run", function="setflow")
        dt = start + timedelta(milliseconds=8)
        self.add(dt, "PHY_GAS01", "[PHY_GAS01] ===> Run setflow mode.", event_type="function_run", function="setflow")
        dt += timedelta(milliseconds=5)
        command = self.add(dt, "PHY_GAS01", "Gas valve Open set signal sent to HW.", event_type="info")
        dt += timedelta(milliseconds=120)
        flow = self.add(dt, "PHY_GAS01", "Gas flow : 0.2 slm (setpoint : 10.0 slm)",
                        event_type="param", params=[("Gas flow", 0.2, "slm")])
        dt += timedelta(milliseconds=2)
        error = self.add(dt, "PHY_GAS01", "ERROR : Gas flow below setpoint after valve Open command", event_type="error")
        self.core_error_ids.append(error)
        self.first_anomaly_event_id = flow
        self.evidence_ids.extend([command, flow, error])
        dt += timedelta(milliseconds=5)
        self.propagation_ids.append(self.add(dt, "PHY_GAS01", "[PHY_GAS01] ===> End setflow mode [ABORTED]",
                                              event_type="function_end", function="setflow", status="ABORTED"))
        dt += timedelta(milliseconds=5)
        self.propagation_ids.append(self.add(dt, "AGN_GSP", "[AGN_GSP] ===> End setflow mode [ABORTED]",
                                              event_type="function_end", function="setflow", status="ABORTED"))
        self.target = {"step_number": 4, "submodule": "PHY_GAS01", "function": "setflow"}
        self.anomaly_details = {"type": "gas_flow_abort_chain", "caller": "AGN_GSP", "command_event_id": command, "flow_event_id": flow}
        return dt, "ABORTED"

    def interlock_failure(self, start: datetime, sub: str, func: str, args: list[str]):
        suffix = " " + " ".join(args) if args else ""
        self.add(start, sub, f"[{sub}] ===> Run {func}{suffix} mode.", event_type="function_run", function=func, args=args)
        dt = start + timedelta(milliseconds=100)
        alarm = self.add(dt, "VALUE_INTERLOCK", "ALARM OCCURRED : [5201] Value Interlock", event_type="alarm_act")
        self.related_alarm_ids.append(alarm)
        self.first_anomaly_event_id = alarm
        self.evidence_ids.append(alarm)
        dt += timedelta(milliseconds=5)
        self.propagation_ids.append(self.add(dt, sub, f"[{sub}] ===> End {func} mode [ABORTED]", event_type="function_end", function=func, status="ABORTED"))
        self.target = {"step_number": 4, "submodule": "VALUE_INTERLOCK", "function": "monitor"}
        self.anomaly_details = {"type": "alarm_only_interlock", "observed_step": "Etch", "sensor_fault_is_hypothesis": True}
        return dt, "ABORTED"

    def interrupted_function(self, start: datetime, sub: str, func: str, args: list[str]):
        suffix = " " + " ".join(args) if args else ""
        run = self.add(start, sub, f"[{sub}] ===> Run {func}{suffix} mode.", event_type="function_run", function=func, args=args)
        dt = start + timedelta(milliseconds=10)
        sub_run = self.add(dt, sub, "subfunction1 Start.", event_type="subfunction_start")
        self.first_anomaly_event_id = sub_run
        self.evidence_ids.extend([run, sub_run])
        self.target = {"step_number": 2, "submodule": sub, "function": func}
        self.anomaly_details = {"type": "abrupt_log_cutoff", "open_function_run_event_id": run,
                                "open_subfunction_start_event_id": sub_run, "cause_is_hypothesis": True}
        return dt, "INTERRUPTED"

    def build_process(self, start: datetime, primary: bool, name: str = legacy.PROC_SUBMODULE):
        """One PROC run, followed by a POST run when it ends SUCCESS. POST runs are never primary."""
        dt = start
        if name == legacy.PROC_SUBMODULE:
            recipe, steps = self.recipe, self.steps
            lot, wafer, slot = self.next_wafer()
            tail = f" {wafer} {lot} {slot}"
            job = f"{lot}_PJ1"
        else:  # POST has no wafer, so no LOT·wafer·slot (mentor, 10-29). Real job ID shape unknown.
            recipe, steps = self.post_recipe, RECIPE_STEPS[self.post_recipe]
            tail, job = "", "PJ1"
            self.wafer_id = None
        path = f"[(@RMS@)]{job}@{dt:%y%m%d%H%M%S}/{self.pm}/RUN/Process/{self.pm}/Process/TEST/{recipe}.rcp{tail}"
        process_start_id = self.process(dt, f"[{name}] ===> Run PROCESS  {path} mode.", name, event_type="process_run")
        if primary:
            self.target_process_start_event_id = process_start_id
        dt += timedelta(milliseconds=self.rng.randint(100, 500))
        self.process(dt, f"[{name}] TempChk => Disabled!", name, event_type="process_note")
        dt += timedelta(milliseconds=5)
        self.process(dt, f"===> [{name}] WaitEndALC is MODE_SUCCESS..", name, event_type="process_note")
        dt += timedelta(seconds=1)
        self.process(dt, f"===> [{name}] Run Prepare Process.", name, event_type="process_note")
        dt += timedelta(seconds=1)

        target_step = (4 if self.scenario in ("RS0", "RS1") else 2) if primary and self.scenario != "S0" else None
        # A recovered error in S0 and in the failing scenarios supplies bounded
        # unrelated noise, without changing the final process status.
        recovery_step = 1 if primary and self.scenario in ("S0", "S1", "S2") else None
        process_status = "SUCCESS"
        for step_no, (step_name, calls) in enumerate(steps, 1):
            self.process(dt, f"===> [{name}] Run {step_no} Step [{step_name}] Process.", name, event_type="step_run")
            step_start = dt + timedelta(milliseconds=30)
            results = []
            for i, (sub, func, args) in enumerate(calls):
                if primary and step_no == target_step and i == len(calls) - 1 and self.scenario in ("RS0", "RS1", "RS2"):
                    fstart = step_start + timedelta(milliseconds=i * 25)
                    if self.scenario == "RS2" and results:
                        fstart = max(x[0] for x in results) + timedelta(milliseconds=25)
                    if self.scenario == "RS0":
                        result = self.gas_failure(fstart)
                        results.append((*result, "AGN_GSP", "setflow"))
                    elif self.scenario == "RS1":
                        result = self.interlock_failure(fstart, sub, func, args)
                        results.append((*result, sub, func))
                    else:
                        result = self.interrupted_function(fstart, sub, func, args)
                        results.append((*result, sub, func))
                    continue
                mode = "normal"
                if step_no == recovery_step and i == 0:
                    mode = "recover"
                if step_no == target_step and i == len(calls) - 1:
                    mode = {
                        "S1": "abort", "S2": "delay", "S3": "omit_end" if self.ordinal % 2 == 0 else "normal",
                        "S4": "parameter", "S5": "abort",
                    }[self.scenario]
                    self.target = {"step_number": step_no, "submodule": sub, "function": func}
                fstart = step_start + timedelta(milliseconds=i * 25)
                first_run_id = f"EVT-{len(self.events) + 1:04d}"
                results.append((*self.function(fstart, sub, func, args, mode), sub, func))
                if primary and step_no == target_step and i == len(calls) - 1:
                    if self.scenario == "S3" and self.ordinal % 2:
                        repeat_start = results[-1][0] + timedelta(milliseconds=20)
                        repeat_id = f"EVT-{len(self.events) + 1:04d}"
                        results.append((*self.function(repeat_start, sub, func, args, "normal"), sub, func))
                        self.first_anomaly_event_id = repeat_id
                        self.evidence_ids.extend([first_run_id, repeat_id])
                        self.anomaly_details = {"type": "function_repeat", "first_run_event_id": first_run_id,
                                                "repeat_run_event_id": repeat_id}
                    elif self.scenario == "S3":
                        self.anomaly_details = {"type": "missing_subfunction_end",
                                                "omission_anchor_event_id": self.omission_anchor_id}
                    elif self.scenario == "S4":
                        pattern = ("shift", "gradual", "volatility")[(self.ordinal - 1) % 3]
                        self.anomaly_details = {"type": "parameter_change", "parameter": "submodule2 temp",
                                                "pattern": pattern, "readings": self.parameter_readings,
                                                "baseline": 27 + 3 * legacy.RECIPE_NAMES.index(self.recipe)}
                    elif self.scenario == "S5":
                        self.anomaly_details = {"type": "direct_error_with_propagation",
                                                "affected_scope": "target_process",
                                                "unrelated_recovery_scope": "standalone_functions"}
            dt = max(x[0] for x in results) + timedelta(milliseconds=30)
            if primary and self.scenario == "RS2" and step_no == target_step:
                self.status = "INTERRUPTED"
                break
            failures = [x for x in results if x[1] == "ABORTED"]
            if failures:
                _, _, sub, func = failures[0]
                if primary and self.scenario == "S5":
                    other_sub = "Submodule1" if sub != "Submodule1" else "Submodule2"
                    for alarm_no, alarm_sub in ((4101, sub), (4102, other_sub)):
                        alarm_id = self.add(dt, alarm_sub, f"ALARM OCCURRED : [{alarm_no}] Function abort reported",
                                            source_file="I-Alarm_code.cpp", event_type="alarm_act")
                        self.related_alarm_ids.append(alarm_id)
                        self.propagation_ids.append(alarm_id)
                        dt += timedelta(milliseconds=10)
                prop = self.process(dt, f"[{name}] ERROR : Function aborted (Step {step_no} [{step_name}], {sub} {func})", name,
                                    event_type="error")
                self.propagation_ids.append(prop)
                dt += timedelta(milliseconds=10)
                self.propagation_ids.append(self.process(dt, f"[{name}] ===> End  mode [ABORTED]", name,
                                                              event_type="process_end", status="ABORTED"))
                dt += timedelta(seconds=1)
                self.propagation_ids.append(self.process(dt, f"===> [{name}] Run ABORTED.", name,
                                                              event_type="process_result", status="ABORTED"))
                process_status = "ABORTED"
                if primary:
                    self.status = "ABORTED"
                break
            dt = max(dt, step_start + self.step_hold(recipe, step_no))  # a failed or cut step ends at once
        if process_status == "SUCCESS":
            if primary and self.scenario == "RS2":
                return dt
            self.process(dt, f"===> [{name}] Run Post Process", name, event_type="process_note")
            dt += timedelta(milliseconds=250)
            self.process(dt, f"[{name}] ===> End  mode [SUCCESS]", name, event_type="process_end", status="SUCCESS")
            dt += timedelta(seconds=1)
            self.process(dt, f"===> [{name}] Run SUCCESS.", name, event_type="process_result", status="SUCCESS")
            if name == legacy.PROC_SUBMODULE:
                dt = self.build_process(dt + timedelta(seconds=2), primary=False, name=POST_SUBMODULE)
        return dt

    def step_hold(self, recipe: str, step_no: int) -> timedelta:
        """How long a step stays open after it starts. Scenario runs keep steps back to back."""
        return timedelta(0)

    def next_wafer(self) -> tuple[str, str, int]:
        """(LOT, wafer, slot) of the next PROC. Scenario runs keep the dummy's single wafer."""
        lot = self.rng.choice(legacy.DUMMY_LOT_IDS)
        return lot, f"{lot}.A01", 0

    def build(self):
        self.build_process(self.start, primary=True)
        spans = [self.process_span(0)]
        # Match the source generator's day-wide file spread and process/function
        # mixture. Background runs are normal context, not scenario injections.
        for i in range(BACKGROUND_FUNCTIONS):
            sub = self.rng.choice(legacy.SUBMODULES[legacy.PROC_MODULE])
            func, args = self.rng.choice(legacy.FUNCTIONS[legacy.PROC_MODULE][sub])
            start = BASE_TIME + timedelta(hours=self.rng.randint(0, 11),
                                          minutes=self.rng.randint(0, 59),
                                          seconds=self.rng.randint(0, 59),
                                          milliseconds=self.rng.randint(0, 999))
            if i < 2 and self.scenario in ("S0", "S1", "S2", "S5"):
                mode = "recover"
                if self.scenario == "S5" and self.target and sub == self.target["submodule"]:
                    sub = next(s for s in legacy.SUBMODULES[legacy.PROC_MODULE] if s != sub)
                    func, args = self.rng.choice(legacy.FUNCTIONS[legacy.PROC_MODULE][sub])
            else:
                mode = "normal"
            self.function(start, sub, func, args, mode)
        attempts = 0
        while self.background_process_count < MIN_BACKGROUND_PROCESSES or self.estimated_log_lines() < MIN_LOG_LINES:
            i = self.background_process_count
            start = BASE_TIME + timedelta(hours=i % 12, minutes=self.rng.randint(0, 20),
                                          milliseconds=self.rng.randint(0, 999))
            mark = len(self.events)
            self.build_process(start, primary=False)
            span = self.process_span(mark)
            # One PM runs one process at a time; drop a run (PROC+POST) that overlaps another and draw again.
            if any(span[0] <= end and begin <= span[1] for begin, end in spans):
                del self.events[mark:]
                attempts += 1
                if attempts > 1000:
                    raise RuntimeError("no room for background processes")
                continue
            spans.append(span)
            self.background_process_count += 1
        return self

    def process_span(self, mark: int):
        """First and last process line time of the run(s) built from events[mark:]."""
        times = [e.dt for e in self.events[mark:] if e.submodule in PROCESS_SUBMODULES]
        return min(times), max(times)

    @property
    def post_process_count(self):
        return sum(e.submodule == POST_SUBMODULE and "===> Run PROCESS " in e.message for e in self.events)

    def estimated_log_lines(self):
        return sum(1 + (e.submodule in PROCESS_SUBMODULES or "===> Run " in e.message or "===> End " in e.message)
                   for e in self.events)

    def scams_alarms(self):
        """SCAMS alarm rows (time, body, scenario event ID or None, alarm ID), sorted by time.

        Drawn from a separate random stream so the module logs stay as they were.
        """
        rng = random.Random(f"{self.seed}:scams")
        rows = []
        for e in self.events:
            match = SCENARIO_ALARM.search(e.message)
            if match:
                alarm_id = f"{int(match.group(1)):07d}"
                response = e.dt + timedelta(seconds=rng.randint(2, 30), milliseconds=rng.randint(0, 999))
                rows += [
                    (e.dt, f"[ACT][{alarm_id}][Module1][{match.group(2)}][Severity:2]", e.id, alarm_id),
                    (response, f"[RCV][{alarm_id}][Module1][Severity:2][By:admin, RID:{rng.randint(1, 99):04d}->Clear]", None, alarm_id),
                    (response + timedelta(milliseconds=30), f"[CLR][{alarm_id}][Module1][Severity:2]", None, alarm_id),
                ]
        for i in range(rng.randint(4, 6)):
            alarm_id, message, severity = rng.choice(SCAMS_BACKGROUND)
            dt = BASE_TIME + timedelta(hours=rng.randint(0, 11), minutes=rng.randint(0, 59),
                                       seconds=rng.randint(0, 59), milliseconds=rng.randint(0, 999))
            level = f"[Severity:{severity}]"
            rows += [(dt, f"[ACT][{alarm_id}][Module1][{message}]{level}", None, alarm_id),
                     (dt + timedelta(milliseconds=1), f"[CLR][{alarm_id}][Module1]{'' if i == 0 else level}", None, alarm_id)]
            if rng.random() < 0.5:
                rows.append((dt + timedelta(milliseconds=rng.randint(300, 500)),
                             f"[RCV][{alarm_id}][Module1]{level}[By:, RID:0002->Clear]", None, alarm_id))
        return sorted(rows, key=lambda row: row[0])

    def log_lines(self, events: list[Event] | None = None) -> dict[str, list[tuple[str, str]]]:
        """Module log lines by file ("YYYYMMDD/<submodule|sequence>_HH.log"), as (event ID, line) in time order."""
        buckets: dict[str, list[tuple[str, str]]] = {}
        for e in sorted(self.events if events is None else events, key=lambda item: item.dt):
            day, hour = f"{e.dt:%Y%m%d}", f"{e.dt:%H}"
            buckets.setdefault(f"{day}/{e.submodule}_{hour}.log", []).append(
                (e.id, f"{legacy.fmt_ts(e.dt)}[{self.pm}] {e.loc} {e.message}"))
            if e.submodule in PROCESS_SUBMODULES or "===> Run " in e.message or "===> End " in e.message:
                buckets.setdefault(f"{day}/sequence_{hour}.log", []).append(
                    (e.id, f"{legacy.fmt_ts(e.dt)}[{self.pm}] {e.message}"))
        return buckets

    def label(self, e: Event, source_file: str, line_no: int, log_type: str) -> dict:
        """Answer record for one line in logs/, written by what the generator put there."""
        label = e.label
        event_type, status = label["event_type"], label.get("status")
        return {
            "source_root": self.pm, "source_file": source_file, "line_no": line_no, "generator_event_id": e.id,
            "log_type": log_type, "ts": e.dt.isoformat(timespec="milliseconds"), "pm": self.pm,
            "event_type": event_type,
            "level": label.get("level") or ("ERROR" if status == "ABORTED" else LEVELS.get(event_type, "INFO")),
            "process_type": ("PROC" if e.submodule == legacy.PROC_SUBMODULE else "POST") if event_type in PROCESS_EVENTS else None,
            "submodule": e.submodule, "function": label.get("function"), "args": label.get("args", []), "status": status,
            "params": [{"name": n, "value": v, "unit": u} for n, v, u in label.get("params", [])],
        }

    def write(self, root: Path):
        run_id = f"{self.scenario}_{self.ordinal:03d}"
        run_dir = root / run_id
        logs = run_dir / "logs"
        alarm = run_dir / "alarm"
        if run_dir.exists() and any(run_dir.iterdir()) and not _ours(run_dir):
            # 실제 로그 폴더를 잘못 가리켜도 지우거나 덮어쓰지 않는다(-258)
            raise ValueError(f"{run_dir}: 비어 있지 않고 이 생성기가 만든 실행 폴더도 아니어서 쓰지 않는다")
        for folder in (logs, alarm):
            if folder.exists():
                if not folder.resolve().is_relative_to(root.resolve()) or folder.is_symlink():
                    raise ValueError("Unsafe output path")
                shutil.rmtree(folder)
        logs.mkdir(parents=True, exist_ok=True)
        alarm.mkdir()
        mapping = {e.id: [] for e in self.events}
        by_id = {e.id: e for e in self.events}
        labels = []
        for filename, lines in sorted(self.log_lines().items()):
            dest = logs / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("\n".join(line for _, line in lines) + "\n", encoding="utf-8")
            log_type = "sequence" if "/sequence_" in filename else "submodule"
            for lineno, (eid, _) in enumerate(lines, 1):
                mapping[eid].append({"file": filename, "line": lineno})
                labels.append(self.label(by_id[eid], filename, lineno, log_type))
        scams: dict[str, list[str]] = {}
        scams_alarm_lines, missing_severity = [], []
        for dt, body, eid, alarm_id in self.scams_alarms():
            name = f"{dt:%Y%m%d}.log"
            scams.setdefault(name, []).append(f"{legacy.fmt_ts(dt)}[SCAMS] {body}")
            position = {"file": name, "line": len(scams[name])}
            if eid:
                scams_alarm_lines.append({"event_id": eid, "alarm_id": alarm_id, **position})
            if "[Severity:" not in body:
                missing_severity.append(position)
            kind = SCAMS_EVENTS[body[1:4]]
            labels.append({
                "source_root": "alarm", "source_file": name, "line_no": position["line"], "generator_event_id": eid,
                "log_type": "alarm", "ts": dt.isoformat(timespec="milliseconds"), "pm": "Module1", "event_type": kind,
                "level": LEVELS.get(kind, "INFO"), "process_type": None, "submodule": None, "function": None, "args": [],
                "status": None, "params": [],
            })
        for name, lines in scams.items():
            (alarm / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        truth = {
            "scenario_id": run_id,
            "scenario_type": SCENARIOS[self.scenario][0],
            "target_process_start_event_id": self.target_process_start_event_id,
            "has_core_error": bool(self.core_error_ids),
            "core_error_ids": self.core_error_ids,
            "first_anomaly_event_id": self.first_anomaly_event_id,
            "investigation_targets": [self.target] if self.target else [],
            "evidence_event_ids": self.evidence_ids,
            "propagation_event_ids": self.propagation_ids,
            "recovered_error_ids": self.recovered_error_ids,
            "related_alarm_event_ids": self.related_alarm_ids,
            "scams_alarm_lines": scams_alarm_lines,
            "anomaly_details": self.anomaly_details,
            "expected_process_status": self.status,
            "ground_truth_scope": "synthetic_scenario",
            "hardware_root_cause_verified": False,
            "synthetic_assumption": True,
        }
        metadata = {
            "scenario_id": run_id,
            "scenario": self.scenario,
            "seed": self.seed,
            "recipe": self.recipe,
            "normal_variation": self.variation,
            "noise_ratio": self.noise,
            "background_function_sessions": BACKGROUND_FUNCTIONS,
            "background_process_runs": self.background_process_count,
            "post_recipe": self.post_recipe,
            "post_process_runs": self.post_process_count,
            "scams_missing_severity_lines": missing_severity,
            "minimum_log_lines": MIN_LOG_LINES,
            "assumptions": "Synthetic conditional temperature and function timing distributions; POST runs after every SUCCESS PROC with the PROC line structure; no verified equipment behavior.",
            "source_generator": SOURCE_NAME,
        }
        dump(run_dir / "ground_truth.json", truth)
        dump(run_dir / "event_mapping.json", mapping)
        (run_dir / "labels.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in labels),
                                              encoding="utf-8")
        dump(run_dir / "metadata.json", metadata)
        return run_dir


def generate(scenario: str, count: int, seed: int, output: Path, variation: float, noise: float):
    if scenario not in SCENARIOS or count < 1 or not 0 <= variation <= 1 or not 0 <= noise <= 1:
        raise ValueError("Invalid scenario, count, variation, or noise")
    output.mkdir(parents=True, exist_ok=True)
    result = []
    for ordinal in range(1, count + 1):
        material = f"{seed}:{scenario}:{ordinal}".encode()
        run_seed = int.from_bytes(hashlib.sha256(material).digest()[:8], "big")
        result.append(RunBuilder(scenario, ordinal, run_seed, variation, noise).build().write(output))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--scenario", choices=SCENARIOS)
    group.add_argument("--all", action="store_true")
    parser.add_argument("--count", type=int)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--normal-variation", type=float, default=0.15)
    parser.add_argument("--noise-ratio", type=float, default=0.05)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "datasets" / "synthetic")
    args = parser.parse_args()
    selected = DEFAULT_COUNTS if args.all else {args.scenario: DEFAULT_COUNTS[args.scenario]}
    for scenario, default_count in selected.items():
        runs = generate(scenario, args.count or default_count, args.seed, args.output, args.normal_variation, args.noise_ratio)
        print(f"{scenario}: {len(runs)} runs -> {args.output}")


if __name__ == "__main__":
    main()
