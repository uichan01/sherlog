"""하루 규모 로그로 DATA 단계별 시간과 메모리를 잰다(docs/architecture/DATA_ARCHITECTURE.md 9장).

python -m parsing.bench <모듈 로그 경로 틀> <날짜> [--workers 1 4 8] [--pm Module1] [--file-mb 2 4 8]
예: python -m parsing.bench "../datasets/site-day/{날짜}/PM1" 20261006  (데이터: log_generator/generate_site.py --day)

- ① 목록: 파일 이름·크기·수정 시각만 본다
- ② 실행 색인: 공정 파일만 읽는다(한 프로세스)
- ③ 전체 파싱: 모든 파일을 작업자 수별로 읽는다. 받은 결과는 바로 버린다(BE가 저장하고 버리는 것과 같다)
- 메모리: 운영체제가 본 프로세스의 최대 작업 집합(파이썬 기본 크기 포함, -239). 측정마다 새 프로세스를 띄워 앞 측정의
  최대치가 섞이지 않게 한다. 목표 PC(-89)의 메모리 예산과 바로 비교할 수 있는 값이다
  - 부모: 작업자 수별로 하루치 결과를 받는 쪽. 결과는 한 번에 하나씩 받으므로 가장 큰 파일 하나의 이벤트가 든다
  - 작업자: 가장 큰 파일 하나를 읽고 보낼 결과를 pickle로 만드는 데까지. 작업자는 한 번에 한 파일만 맡는다
  - --file-mb: 가장 큰 파일을 되풀이해 그 크기로 만든 파일의 작업자·부모 최대치. 파일 크기 상한(engine.MAX_FILE_BYTES)을 정할 때 쓴다.
    상한보다 큰 크기는 FileTooLarge로 나온다
"""

import argparse
import json
import os
import pickle
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Union

from parsing.catalog import index_processes, list_files, root_dir
from parsing.engine import parse_file
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, parse_files

DEFAULT_PROFILE = Path(__file__).parent / "profiles" / "dummy_etch.json"
BACKEND = Path(__file__).resolve().parents[1]
MB = 1024 * 1024


def bench(template: str, date: str, profile: ParsingProfile, *, pm: Optional[str] = "Module1",
          workers: List[int] = (1, 4, 8), file_mb: List[int] = ()) -> Dict:
    started = time.perf_counter()
    files = [f for f in list_files(template, date, profile, pm or "alarm") if f.log_type]
    catalog_s = time.perf_counter() - started

    started = time.perf_counter()
    index = index_processes(template, files, profile, pm=pm)
    index_s = time.perf_counter() - started

    jobs = [FileJob(root_dir(template) / f.source_file, f, pm=pm) for f in files]
    full = {}
    for count in workers:
        started, lines, failed = time.perf_counter(), 0, 0
        for result in parse_files(jobs, profile, workers=count):
            lines += result.read.stats.total if result.read else 0
            failed += result.error is not None
        full[count] = {"seconds": round(time.perf_counter() - started, 2), "lines": lines, "failed": failed}

    biggest = max(files, key=lambda f: f.size)
    path, kinds = root_dir(template) / biggest.source_file, profile.model_dump_json()
    memory = {"parent": {count: _peak_mb("_receive", template=template, date=date, profile=kinds, pm=pm, workers=count)
                         for count in workers},
              "worker_biggest": _peak_mb("_read", path=str(path), profile=kinds, log_type=biggest.log_type, pm=pm),
              "by_file_size": []}
    data = path.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:  # 같은 이름으로 두어 이름 규칙에 그대로 맞는다
        big = Path(tmp) / date / path.name
        big.parent.mkdir()
        for size in file_mb:
            big.write_bytes(data * max(1, size * MB // len(data)))  # 넘지 않게 내림: 상한과 같은 크기도 잴 수 있다
            memory["by_file_size"].append({
                "size_mb": round(big.stat().st_size / MB, 1), "lines": big.read_bytes().count(b"\n"),
                "worker": _peak_mb("_read", path=str(big), profile=kinds, log_type=biggest.log_type, pm=pm),
                "parent": _peak_mb("_receive", template=str(Path(tmp) / "{날짜}"), date=date, profile=kinds, pm=pm, workers=1)})

    return {
        "machine": f"{platform.system()} {platform.release()}, {os.cpu_count()} logical CPUs, Python {platform.python_version()}",
        "files": len(files),
        "process_files": sum(f.is_process_file for f in files),
        "size_mb": round(sum(f.size for f in files) / MB, 1),
        "catalog_s": round(catalog_s, 2),
        "index_s": round(index_s, 2),
        "process_events": sum(len(read.events) for read in index),
        "full_parse": full,
        "biggest_file": {"name": biggest.source_file, "lines": data.count(b"\n"), "size_mb": round(biggest.size / MB, 2)},
        "memory_mb": memory,
    }


def _peak_mb(fn: str, **kwargs) -> Union[float, str]:
    """새 프로세스에서 fn(**kwargs)를 돌린 뒤 그 프로세스의 최대 작업 집합(MB). 인자는 명령 줄 길이 제한을 피해 표준 입력으로 준다.

    실패하면 마지막 오류 줄을 돌려준다. 큰 파일은 메모리보다 먼저 파일당 시간 제한에 걸린다("AssertionError: timeout").
    """
    code = f"import json, sys\nfrom analysis.bench import rss_mb\nfrom parsing.bench import {fn}\n{fn}(**json.load(sys.stdin))\nprint(rss_mb()[1])"
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, input=json.dumps(kwargs), capture_output=True, text=True)
    return float(out.stdout.split()[-1]) if out.returncode == 0 else (out.stderr.strip().splitlines() or ["실패"])[-1]


def _receive(template: str, date: str, profile: str, pm: Optional[str], workers: int) -> None:
    """부모가 하는 일: 그날 파일을 작업자들에게 맡기고 결과를 하나씩 받아 버린다."""
    profile = ParsingProfile.model_validate_json(profile)
    files = [f for f in list_files(template, date, profile, pm or "alarm") if f.log_type]
    for result in parse_files([FileJob(root_dir(template) / f.source_file, f, pm=pm) for f in files], profile, workers=workers):
        assert result.error is None, result.error
        del result


def _read(path: str, profile: str, log_type: str, pm: Optional[str]) -> None:
    """작업자가 파일 하나에 하는 일: 읽고, 부모에게 보낼 결과를 pickle로 만든다."""
    profile = ParsingProfile.model_validate_json(profile)
    kind = next(t for t in profile.log_types if t.log_type == log_type)
    events = parse_file(Path(path), source_root="bench", source_file=Path(path).name, log_profile=kind,
                        profile_version=profile.version_id, pm=pm)
    pickle.dumps(events)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("template")
    parser.add_argument("date")
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 4, 8])
    parser.add_argument("--pm", default="Module1")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--file-mb", type=int, nargs="*", default=[])
    args = parser.parse_args()
    profile = ParsingProfile.model_validate_json(args.profile.read_text(encoding="utf-8"))
    print(json.dumps(bench(args.template, args.date, profile, pm=args.pm, workers=args.workers, file_mb=args.file_mb),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
