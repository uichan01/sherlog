"""PM 1대의 하루 규모 로그를 만든다. 파싱 속도 측정용이다(S15P31B107-48).

공급 생성기(log_gen.py)의 함수 세션·PROC 세션을 그대로 써서 더미와 같은 줄 모양을 낸다. 한 시간씩 만들어
바로 파일에 쓰므로 하루치를 메모리에 쌓지 않는다. 규모는 설계 문서 3장의 실제 환경 수치(하루 176MB,
파일 2,231개)에 맞춘다. Submodule 이름을 늘려 시간당 파일 수를 맞추고, 목표 크기가 될 때까지 세션을 만든다.
정답 라벨과 시나리오 주입은 없다. 평가용 데이터는 generate_dataset.py를 쓴다.

python log_generator/generate_day.py --output datasets/day --size-mb 176
"""
from __future__ import annotations

import argparse
import importlib.util
import random
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(__file__).resolve().parent / "log_gen.py"


def load_legacy():
    """공급 생성기를 따로 불러온다. Submodule을 늘려도 다른 생성기의 상태를 건드리지 않는다."""
    spec = importlib.util.spec_from_file_location("semes_day_log_gen", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def line_bytes(entry) -> int:
    """이 항목이 파일에 차지할 바이트 수. 시각·모듈 머리는 36바이트, Run/End와 PROC 줄은 sequence에도 한 번 더 쓴다."""
    _, _, sub, loc, message = entry
    copy = sub == "FUNC_FNC_PROC" or "===> Run " in message or "===> End " in message
    return 37 + len(loc) + len(message) + (36 + len(message) if copy else 0)


def generate_day(output: Path, *, size_mb: float = 176, submodules: int = 90, seed: int = 42,
                 date: datetime = datetime(2026, 10, 6), process_gap_s: tuple[int, int] = (30, 300)) -> dict:
    """output/{YYYYMMDD}/에 하루치 시간별 파일을 쓴다. 쓴 파일 수·줄 수·바이트 수를 돌려준다."""
    legacy = load_legacy()
    module = legacy.MODULES[0]
    names = legacy.SUBMODULES[module]
    functions = legacy.FUNCTIONS[module]
    for i in range(len(names) + 1, submodules + 1):  # 공급 생성기의 15개 Submodule 함수 목록을 돌려 쓴다
        functions[f"Submodule{i}"] = functions[names[(i - 1) % len(names)]]
    subs = [f"Submodule{i}" for i in range(1, submodules + 1)]
    random.seed(seed)  # 공급 생성기는 전역 random을 쓴다

    day_dir = output / f"{date:%Y%m%d}"
    day_dir.mkdir(parents=True, exist_ok=True)
    hour_bytes = size_mb * 1024 * 1024 / 24
    carry, next_process = [], date
    totals = {"files": 0, "lines": 0, "bytes": 0}
    for hour in range(24):
        start, end = date + timedelta(hours=hour), date + timedelta(hours=hour + 1)
        entries = carry
        while next_process < end:  # 공정은 하루 내내 몇 분 간격으로 이어서 돈다
            scenario = "error" if random.random() < 0.05 else "success"
            finished, _ = legacy.generate_process_session(next_process, entries, scenario=scenario,
                                                          recipe=random.choice(legacy.RECIPE_NAMES))
            next_process = finished + timedelta(seconds=random.randint(*process_gap_s))
        written = sum(map(line_bytes, entries))
        while written < hour_bytes:
            first = len(entries)
            legacy.generate_function_session(module, random.choice(subs), start + timedelta(
                seconds=random.uniform(0, 3599)), entries)
            written += sum(map(line_bytes, entries[first:]))
        entries.sort(key=lambda e: e[0])
        carry = [e for e in entries if e[0] >= end]
        files: dict[str, list[str]] = {}
        for dt, mod, sub, loc, message in (e for e in entries if e[0] < end):
            files.setdefault(f"{sub}_{dt:%H}.log", []).append(f"{legacy.fmt_ts(dt)}[{mod}] {loc} {message}")
            if sub == legacy.PROC_SUBMODULE or "===> Run " in message or "===> End " in message:
                files.setdefault(f"sequence_{dt:%H}.log", []).append(f"{legacy.fmt_ts(dt)}[{mod}] {message}")
        for name, lines in files.items():
            text = "\n".join(lines) + "\n"
            (day_dir / name).write_text(text, encoding="utf-8")
            totals["files"] += 1
            totals["lines"] += len(lines)
            totals["bytes"] += len(text.encode("utf-8"))
    return totals  # 자정을 넘긴 마지막 몇 줄(carry)은 버린다


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "datasets" / "day")
    parser.add_argument("--size-mb", type=float, default=176)
    parser.add_argument("--submodules", type=int, default=90)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    totals = generate_day(args.output, size_mb=args.size_mb, submodules=args.submodules, seed=args.seed)
    print(f"{totals['files']} files, {totals['lines']:,} lines, {totals['bytes'] / 1024 / 1024:.1f} MB -> {args.output}")


if __name__ == "__main__":
    main()
