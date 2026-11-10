"""Build a one-day, team-format fixture for Toby's parameter-history search."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import json
import math

HERE = Path(__file__).resolve().parent
DAY = datetime(2026, 11, 6)
LOG_ROOT = HERE / "logs" / "20261106" / "PM1"
ROWS: dict[tuple[str, int], list[tuple[datetime, str, str | None]]] = defaultdict(list)


def add(module: str, when: datetime, message: str, marker: str | None = None) -> None:
    ROWS[(module, when.hour)].append((when, module, message, marker))
    if module == "FUNC_FNC_PROC":
        ROWS[("sequence", when.hour)].append((when, module, message, None))


def build_run(number: int, start: datetime, abnormal: bool) -> None:
    lot = f"TOBYLOT{number:03d}"
    wafer = f"{lot}.A01"
    job_time = start.strftime("%y%m%d%H%M%S")
    add("FUNC_FNC_PROC", start,
        f"[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]{lot}_PJ1@{job_time}/Module1/RUN/Process/Module1/Process/TEST/VAC_STABILITY.rcp {wafer} {lot} 1 mode.")
    for step, second, name in ((1, 1, "PumpDown"), (2, 300, "Hold"), (3, 900, "Etch")):
        add("FUNC_FNC_PROC", start + timedelta(seconds=second),
            f"===> [FUNC_FNC_PROC] Run {step} Step [{name}] Process.")

    add("Submodule1", start + timedelta(seconds=2), "[Submodule1] ===> Run monitor mode.")
    for index, second in enumerate(range(5, 1189, 5)):
        reference = 10.0 if second < 300 else 1.0 if second < 900 else 0.1
        value = reference * (1 + ((index % 5) - 2) * 0.002)
        if abnormal and second >= 160:
            value += 0.6 if second < 300 else 0.2 if second < 900 else 0.25
        marker = ("first_pressure_deviation" if abnormal and second == 160 else
                  "preceding_normal_pressure" if abnormal and second == 155 else
                  "last_pressure" if abnormal and second == 1185 else None)
        add("Submodule1", start + timedelta(seconds=second),
            f"submodule1 PV_A_Pressure : {value:.4f} Pa", marker)
    add("Submodule1", start + timedelta(seconds=1190), "[Submodule1] ===> End monitor mode [SUCCESS]")

    add("Submodule2", start + timedelta(seconds=1160), "[Submodule2] ===> Run wait_ready mode.")
    if abnormal:
        add("Submodule2", start + timedelta(seconds=1188),
            "ERROR : PV-A vacuum_ready wait exceeded request_id=VAC42", "direct_error")
    add("Submodule2", start + timedelta(seconds=1189),
        f"[Submodule2] ===> End wait_ready mode [{'ABORTED' if abnormal else 'SUCCESS'}]")

    add("Submodule3", start + timedelta(seconds=1170), "[Submodule3] ===> Run exchange mode.")
    if abnormal:
        add("Submodule3", start + timedelta(seconds=1178),
            "WARNING : response delayed request_id=COM9 channel_id=AUX-B", "communication_warning")
        add("Submodule3", start + timedelta(seconds=1179), "Retry SUCCESS.", "communication_recovery")
    add("Submodule3", start + timedelta(seconds=1181), "[Submodule3] ===> End exchange mode [SUCCESS]")

    tick = 0.25 if abnormal else 5
    for module_number in range(4, 17):
        module = f"Submodule{module_number}"
        add(module, start + timedelta(seconds=4), f"[{module}] ===> Run sample mode.")
        for index in range(int(1180 / tick)):
            second = 5 + index * tick
            value = 25 + math.sin(index % 20) * .01
            add(module, start + timedelta(seconds=second),
                f"submodule{module_number} Temperature : {value:.3f} C")
        add(module, start + timedelta(seconds=1190), f"[{module}] ===> End sample mode [SUCCESS]")

    add("FUNC_FNC_PROC", start + timedelta(seconds=1191),
        f"[FUNC_FNC_PROC] ===> End  mode [{'ABORTED' if abnormal else 'SUCCESS'}]",
        "process_end" if abnormal else None)


def main() -> None:
    if LOG_ROOT.exists():
        raise SystemExit(f"Refusing to overwrite existing logs: {LOG_ROOT}")
    for number in range(1, 6):
        build_run(number, DAY + timedelta(hours=8, minutes=(number - 1) * 30), False)
    build_run(6, DAY + timedelta(hours=11), True)
    evidence: dict[str, dict[str, object]] = {}
    for (stem, hour), rows in sorted(ROWS.items()):
        rows.sort(key=lambda row: row[0])
        filename = f"{stem}_{hour:02d}.log"
        path = LOG_ROOT / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for line_number, (when, module, message, marker) in enumerate(rows, 1):
                header = f"[{when:%Y/%m/%d %H:%M:%S}.{when.microsecond // 1000:03d}][Module1]"
                prefix = f"{header} " if stem == "sequence" else f"{header} (  100-I-Func_code.cpp      ) "
                handle.write(f"{prefix}{message}\n")
                if marker:
                    evidence[marker] = {"source_file": f"20261106/PM1/{filename}", "line_no": line_number,
                                        "time": when.isoformat(timespec="milliseconds")}
    (HERE / "truth.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"date": "20261106", "files": len(ROWS), "lines": sum(map(len, ROWS.values())),
                      "evidence": evidence}, ensure_ascii=False))


if __name__ == "__main__":
    main()
