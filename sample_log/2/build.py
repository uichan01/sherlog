"""Reproducible team-format logs for many baseline deviations; no real equipment data."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECIPE = "MULTI_PARAM_CHECK"
CHANNELS = 20
STEPS = 12
NORMAL_DAY = "20261108"
TARGET_DAY = "20261109"
KINDS = (("Pressure", 10.0, "Pa"), ("Flow", 100.0, "sccm"),
         ("Temperature", 30.0, "C"), ("Voltage", 24.0, "V"), ("Latency", 10.0, "ms"))


def channel_spec(channel):
    name, base, unit = KINDS[(channel - 1) % len(KINDS)]
    return dict(channel=channel, submodule=f"Submodule{channel}", owner=f"submodule{channel}",
                function=f"FUNCTION{channel}", name=name, base=base, unit=unit,
                item_key=f"param:submodule{channel}:{name}")


def build():
    log_root = HERE / "logs"
    if log_root.exists():
        raise SystemExit("Logs already exist; refusing to overwrite this sample.")
    rows = defaultdict(list)
    truth = dict(synthetic=True, recipe=RECIPE, process_type="PROC", pm="Module1",
                 normal_day=NORMAL_DAY, target_day=TARGET_DAY,
                 channels=[channel_spec(c) for c in range(1, CHANNELS + 1)], runs=[])
    markers = {}

    def add(at, module, message, *, sequence=False, marker=None):
        day = at.strftime("%Y%m%d")
        rows[(day, module, at.hour)].append((at, module, message, marker))
        if sequence:
            rows[(day, "sequence", at.hour)].append((at, module, message, None))

    def make_run(start, case, normal_offset=0, number=1):
        run_key = f"{start:%Y%m%d_%H%M}"
        lot = f"BATCHLOT{number:03d}"
        wafer = f"{lot}.A01"
        start_message = (f"[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]{lot}_PJ1@{start:%y%m%d%H%M%S}"
                         f"/Module1/RUN/Process/Module1/Process/TEST/{RECIPE}.rcp {wafer} {lot} {number} mode.")
        add(start, "FUNC_FNC_PROC", start_message, sequence=True, marker=f"{run_key}:start")
        expected = []
        for step in range(1, STEPS + 1):
            step_start = start + timedelta(seconds=1 + (step - 1) * 12)
            add(step_start, "FUNC_FNC_PROC",
                f"===> [FUNC_FNC_PROC] Run {step} Step [Check{step:02d}] Process.", sequence=True)
            for channel in range(1, CHANNELS + 1):
                spec = channel_spec(channel)
                module = spec["submodule"]
                fn_start = step_start + timedelta(milliseconds=100 + channel * 10)
                add(fn_start, module, f"[{module}] ===> Run {spec['function']} mode.", sequence=True)
                index = (step - 1) * CHANNELS + channel
                is_recovery = case == "recovery_recurrence" and channel <= 2
                deviation = (case == "many_240" or (case == "moderate_30" and index <= 30) or is_recovery)
                # Normal references deliberately have a lower sampling cadence:
                # one reading in odd steps. This keeps stored baseline citations
                # below the current API's 1,000-source limit (see README).
                # Keep each incident's raw evidence below the current detail
                # API's 1,000-row limit; the large case still has 240 distinct
                # Function averages to test deviation batching and pagination.
                count = (1 if step % 2 else 0) if case == "normal" else (20 if is_recovery else 2)
                values = []
                for sample in range(count):
                    # All samples lie strictly inside this Function's Run--End interval.
                    at = fn_start + timedelta(seconds=0.2 + 9.0 * sample / max(1, count - 1))
                    factor = 1 + normal_offset * 0.001 + (0.0004 if sample % 2 else -0.0004)
                    phase = "normal"
                    if is_recovery:
                        if 2 <= sample < 8 or 11 <= sample < 17:
                            factor += .25
                            phase = "deviation"
                    elif deviation:
                        factor += -.2 if channel % 2 else .25
                        phase = "deviation"
                    value = round(spec["base"] * factor, 4)
                    values.append(value)
                    mark = (f"{run_key}:step{step}:channel{channel}:sample{sample}"
                            if sample in {0, count - 1} or is_recovery and sample in {1, 2, 7, 8, 10, 11, 16, 17}
                            else None)
                    add(at, module, f"{spec['owner']} {spec['name']} : {value:.4f} {spec['unit']}", marker=mark)
                    if mark:
                        markers[mark] = dict(value=value, phase=phase, step=step, channel=channel)
                add(fn_start + timedelta(seconds=10), module,
                    f"[{module}] ===> End {spec['function']} mode [SUCCESS]", sequence=True)
                if deviation:
                    expected.append(dict(item_key=spec["item_key"], occurrence=step, step=step,
                                         mean=sum(values) / len(values), baseline_mean=round(spec["base"] * .9996, 4),
                                         unit=spec["unit"], readings=count,
                                         numeric_recovery_at_end=is_recovery,
                                         repeated_deviation_intervals=2 if is_recovery else 1))
        finish = start + timedelta(seconds=146)
        add(start + timedelta(seconds=145), "FUNC_FNC_PROC",
            "===> [FUNC_FNC_PROC] Run Post Process", sequence=True)
        add(finish, "FUNC_FNC_PROC", "[FUNC_FNC_PROC] ===> End  mode [SUCCESS]",
            sequence=True, marker=f"{run_key}:end")
        truth["runs"].append(dict(key=run_key, case=case, start=start.isoformat(timespec="milliseconds"),
                                  end=finish.isoformat(timespec="milliseconds"), status="SUCCESS", lot=lot,
                                  expected_parameter_deviations=len(expected), expected_duration_deviations=0,
                                  items=expected))

    for n in range(5):
        make_run(datetime(2026, 11, 8, 8, n * 10), "normal", normal_offset=n - 2, number=n + 1)
    for number, (hour, case) in enumerate(((9, "moderate_30"), (10, "many_240"),
                                           (11, "recovery_recurrence"), (12, "normal_control")), 6):
        make_run(datetime(2026, 11, 9, hour), case, number=number)

    files = []
    for (day, stem, hour), records in sorted(rows.items()):
        path = log_root / day / "PM1" / f"{stem}_{hour:02d}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        records.sort(key=lambda r: r[0])
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for line_no, (at, module, message, marker) in enumerate(records, 1):
                prefix = f"[{at:%Y/%m/%d %H:%M:%S}.{at.microsecond // 1000:03d}][Module1] "
                if stem != "sequence":
                    prefix += "(  100-I-Func_code.cpp      ) "
                handle.write(prefix + message + "\n")
                if marker:
                    markers.setdefault(marker, {}).update(source_file=path.relative_to(log_root).as_posix(),
                                                         line_no=line_no, time=at.isoformat(timespec="milliseconds"))
        files.append(dict(file=path.relative_to(HERE).as_posix(), lines=len(records), bytes=path.stat().st_size))
    truth["evidence"] = markers
    truth["files"] = files
    truth["total_lines"] = sum(x["lines"] for x in files)
    (HERE / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(files=len(files), lines=truth["total_lines"], bytes=sum(x["bytes"] for x in files),
                          cases=[(r["case"], r["expected_parameter_deviations"]) for r in truth["runs"]])))


if __name__ == "__main__":
    build()
