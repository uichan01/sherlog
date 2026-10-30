"""여러 PM·여러 날짜의 합성 사이트를 만든다(S15P31B107-170). 모듈 → 날짜 → 하루 전체 분석 흐름을 시험하는 데이터다.

<output>/ModuleN/YYYYMMDD/{sequence|SubmoduleK|FUNC_FNC_PROC|FUNC_FNC_POST}_HH.log   PM마다 모듈 로그 루트
<output>/ModuleN_alarm/YYYYMMDD.log                                                PM마다 SCAMS 알람 루트(줄의 PM 이름은 PMN)
<output>/truth/labels.jsonl · metadata.json                                        줄별 정답과 생성 조건

줄 모양과 줄별 정답은 generate_dataset.RunBuilder를 그대로 쓴다. 여기서는 PM마다 날짜를 이어 가는 시간축을 짜고,
Step에 레시피별 길이(PROC 1~5분, POST 30초~2분)를 준다. 모든 파일은 CRLF·UTF-8이고, 기록이 없는 시간에는 파일이 없다.
지금은 정상 공정만 넣는다. 웨이퍼 배정(-171), 시나리오(-172), 노이즈(-173)는 뒤 작업이다.

python log_generator/generate_site.py --output datasets/site-small
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from generate_dataset import (LEVELS, POST_RECIPES, PROJECT_ROOT, RECIPE_STEPS, SCAMS_BACKGROUND, SCAMS_EVENTS,
                              RunBuilder, legacy)

GENERATOR = "log_generator/generate_site.py"
RULES_VERSION = 1
START = datetime(2026, 10, 6)
SUBMODULES = legacy.SUBMODULES[legacy.PROC_MODULE]
FUNCTIONS = legacy.FUNCTIONS[legacy.PROC_MODULE]
# 합성 가정(metadata.json의 assumptions에도 적는다)
GAP_MINUTES = (15, 45)        # 공정(PROC+POST) 사이 웨이퍼 교체·대기
LAST_START = timedelta(hours=1, minutes=30)  # 사이트 끝 전 이만큼 남았을 때까지만 공정을 시작한다(가장 긴 공정 약 70분)
BACKGROUND_PER_HOUR = 10      # 공정과 무관한 Submodule 함수 실행
ASSUMPTIONS = [
    "PM마다 알람 루트가 따로 있다(10-30 금준영). 알람 줄의 PM 이름(PMN)은 모듈 폴더 이름(ModuleN)과 달라 pm_aliases로 잇는다",
    "Step 길이는 레시피·Step마다 고정: PROC 60~300초, POST 30~120초(10-21 멘토: Step 5분 이하, 레시피 60분 이하)",
    f"공정 사이 대기 {GAP_MINUTES[0]}~{GAP_MINUTES[1]}분, 공정과 무관한 함수 실행 PM마다 시간당 {BACKGROUND_PER_HOUR}회",
    "같은 Submodule의 같은 함수는 겹쳐 돌지 않는다(겹침은 노이즈로 따로 넣는다, -173)",
    "레시피는 공정마다 무작위, PROC 줄의 웨이퍼 값은 LOT.A01·슬롯 0 고정(웨이퍼 배정은 -171)",
]


def step_seconds(recipe: str, step_no: int) -> int:
    """레시피·Step마다 고정된 Step 길이(초)."""
    low, high = (30, 120) if recipe in POST_RECIPES else (60, 300)
    return random.Random(f"{recipe}:{step_no}").randint(low, high)


class PmBuilder(RunBuilder):
    """PM 한 대의 사이트 기간 전체. 시나리오 없이 정상 공정과 공정 밖 함수만 만든다."""

    def __init__(self, pm: str, seed: int, variation: float):
        super().__init__(None, 0, seed, variation, 0.0, pm=pm)

    def step_hold(self, recipe: str, step_no: int) -> timedelta:
        return timedelta(seconds=step_seconds(recipe, step_no))

    def build_site(self, days: int):
        end = START + timedelta(days=days)
        t = START + timedelta(minutes=self.rng.randint(0, 30), milliseconds=self.rng.randrange(1000))
        while t + LAST_START < end:
            self.recipe = self.rng.choice(legacy.RECIPE_NAMES)
            self.steps = RECIPE_STEPS[self.recipe]
            self.post_recipe = POST_RECIPES[legacy.RECIPE_NAMES.index(self.recipe) % len(POST_RECIPES)]
            t = self.build_process(t, primary=False)
            t += timedelta(minutes=self.rng.randint(*GAP_MINUTES), milliseconds=self.rng.randrange(1000))
        busy = self.function_spans()
        for hour in range(days * 24):
            placed = 0
            while placed < BACKGROUND_PER_HOUR:
                sub = self.rng.choice(SUBMODULES)
                func, args = self.rng.choice(FUNCTIONS[sub])
                mark = len(self.events)
                self.function(START + timedelta(hours=hour, milliseconds=self.rng.randrange(3_599_000)), sub, func, args, "normal")
                span = (self.events[mark].dt, self.events[-1].dt)
                spans = busy.setdefault((sub, func), [])
                if any(span[0] <= e and s <= span[1] for s, e in spans):
                    del self.events[mark:]  # 같은 함수가 겹치면 버리고 다시 뽑는다
                    continue
                spans.append(span)
                placed += 1
        return self

    def function_spans(self) -> dict[tuple[str, str], list[tuple[datetime, datetime]]]:
        """(Submodule, 함수)마다 이미 만든 실행의 Run~End 구간. 공정 안의 같은 함수는 겹치지 않는다."""
        spans, open_runs = {}, {}
        for e in self.events:
            key = (e.submodule, e.label.get("function"))
            if e.label["event_type"] == "function_run":
                open_runs[key] = e.dt
            elif e.label["event_type"] == "function_end":
                spans.setdefault(key, []).append((open_runs.pop(key), e.dt))
        return spans

    def alarm_rows(self, days: int, alarm_pm: str) -> list[tuple[datetime, str]]:
        """공정과 무관한 SCAMS 알람(날마다 4~6건). 모듈 로그와 따로 뽑아 모듈 로그가 바뀌지 않게 한다."""
        rng = random.Random(f"{self.seed}:{self.pm}:scams")
        rows = []
        for day in range(days):
            for _ in range(rng.randint(4, 6)):
                alarm_id, message, severity = rng.choice(SCAMS_BACKGROUND)
                dt = START + timedelta(days=day, milliseconds=rng.randrange(86_399_000))
                level = f"[Severity:{severity}]"
                rows += [(dt, f"[ACT][{alarm_id}][{alarm_pm}][{message}]{level}"),
                         (dt + timedelta(milliseconds=1), f"[CLR][{alarm_id}][{alarm_pm}]{level}")]
                if rng.random() < 0.5:
                    rows.append((dt + timedelta(milliseconds=rng.randint(300, 500)),
                                 f"[RCV][{alarm_id}][{alarm_pm}]{level}[By:, RID:0002->Clear]"))
        return sorted(rows, key=lambda row: row[0])


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\r\n")


def prepare(output: Path) -> None:
    """비어 있거나 이 생성기가 만든 폴더만 쓴다. 실제 로그 루트를 잘못 가리켜도 지우지 않는다."""
    if output.exists() and any(output.iterdir()):
        marker = output / "truth" / "metadata.json"
        if output.is_symlink() or not marker.is_file() or json.loads(marker.read_text(encoding="utf-8")).get("generator") != GENERATOR:
            raise ValueError(f"{output}: 비어 있지 않고 사이트 생성기가 만든 폴더도 아니어서 쓰지 않는다")
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)


def generate_site(output: Path, *, pms: int = 3, days: int = 2, seed: int = 42, variation: float = 0.15) -> dict:
    if pms < 1 or days < 1 or not 0 <= variation <= 1:
        raise ValueError("pms·days는 1 이상, variation은 0~1")
    prepare(output)
    labels, summary = [], []
    for n in range(1, pms + 1):
        pm, alarm_pm, alarm_root = f"Module{n}", f"PM{n}", f"Module{n}_alarm"
        builder = PmBuilder(pm, random.Random(f"{seed}:{pm}").getrandbits(64), variation).build_site(days)
        by_id = {e.id: e for e in builder.events}
        for name, lines in sorted(builder.log_lines().items()):
            write_lines(output / pm / name, [line for _, line in lines])
            log_type = "sequence" if "/sequence_" in name else "submodule"
            labels += [builder.label(by_id[eid], name, no, log_type) for no, (eid, _) in enumerate(lines, 1)]
        alarm_files: dict[str, list[tuple[datetime, str]]] = {}
        for dt, body in builder.alarm_rows(days, alarm_pm):
            alarm_files.setdefault(f"{dt:%Y%m%d}.log", []).append((dt, body))
        for name, rows in sorted(alarm_files.items()):
            write_lines(output / alarm_root / name, [f"{legacy.fmt_ts(dt)}[SCAMS] {body}" for dt, body in rows])
            for no, (dt, body) in enumerate(rows, 1):
                kind = SCAMS_EVENTS[body[1:4]]
                labels.append({
                    "source_root": alarm_root, "source_file": name, "line_no": no, "generator_event_id": None,
                    "log_type": "alarm", "ts": dt.isoformat(timespec="milliseconds"), "pm": pm, "event_type": kind,
                    "level": LEVELS.get(kind, "INFO"), "process_type": None, "submodule": None, "function": None,
                    "args": [], "status": None, "params": [],
                })
        runs = [e for e in builder.events if e.label["event_type"] == "process_run"]
        summary.append({"pm": pm, "log_root": pm, "alarm_root": alarm_root, "alarm_pm": alarm_pm,
                        "proc_runs": sum(e.submodule == legacy.PROC_SUBMODULE for e in runs),
                        "post_runs": sum(e.submodule != legacy.PROC_SUBMODULE for e in runs)})
    metadata = {
        "generator": GENERATOR, "rules_version": RULES_VERSION, "seed": seed, "normal_variation": variation,
        "start_date": f"{START:%Y-%m-%d}", "days": days, "pms": summary,
        "pm_aliases": {item["alarm_pm"]: item["pm"] for item in summary},
        "assumptions": ASSUMPTIONS, "synthetic_assumption": True, "hardware_root_cause_verified": False,
    }
    (output / "truth").mkdir()
    (output / "truth" / "labels.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in labels),
                                                   encoding="utf-8")
    (output / "truth" / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                                                    encoding="utf-8")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "datasets" / "site-small")
    parser.add_argument("--pms", type=int, default=3)
    parser.add_argument("--days", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--normal-variation", type=float, default=0.15)
    args = parser.parse_args()
    meta = generate_site(args.output, pms=args.pms, days=args.days, seed=args.seed, variation=args.normal_variation)
    for item in meta["pms"]:
        print(f"{item['pm']}: PROC {item['proc_runs']}, POST {item['post_runs']}")
    print(f"-> {args.output}")


if __name__ == "__main__":
    main()
