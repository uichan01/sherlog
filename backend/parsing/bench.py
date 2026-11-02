"""하루 규모 로그로 DATA 단계별 시간과 메모리를 잰다(docs/architecture/DATA_ARCHITECTURE.md 9장).

python -m parsing.bench <모듈 로그 경로 틀> <날짜> [--workers 1 4 8] [--pm Module1]
예: python -m parsing.bench "../datasets/site-day/{날짜}/PM1" 20261006  (데이터: log_generator/generate_site.py --day)

- ① 목록: 파일 이름·크기·수정 시각만 본다
- ② 실행 색인: 공정 파일만 읽는다(한 프로세스)
- ③ 전체 파싱: 모든 파일을 작업자 수별로 읽는다. 받은 결과는 바로 버린다(BE가 저장하고 버리는 것과 같다)
- 메모리: 가장 큰 파일 하나를 읽을 때(작업자 하나가 한 번에 드는 양)와, 결과를 받는 부모 쪽의 최대치.
  파이썬이 잡은 메모리(tracemalloc)라 프로세스 기본 크기는 들어가지 않는다
"""

import argparse
import json
import os
import platform
import time
import tracemalloc
from pathlib import Path
from typing import Dict, List, Optional

from parsing.catalog import index_processes, list_files, root_dir
from parsing.engine import parse_file
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, parse_files

DEFAULT_PROFILE = Path(__file__).parent / "profiles" / "dummy_etch.json"


def bench(template: str, date: str, profile: ParsingProfile, *, pm: Optional[str] = "Module1",
          workers: List[int] = (1, 4, 8)) -> Dict:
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

    tracemalloc.start()
    for result in parse_files(jobs, profile, workers=max(workers)):
        del result
    parent_peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    biggest = max(files, key=lambda f: f.size)
    by_type = {t.log_type: t for t in profile.log_types}
    tracemalloc.start()
    events, _ = parse_file(root_dir(template) / biggest.source_file, source_root=biggest.source_root,
                           source_file=biggest.source_file, log_profile=by_type[biggest.log_type],
                           profile_version=profile.version_id, pm=pm)
    file_peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    mb = 1024 * 1024
    return {
        "machine": f"{platform.system()} {platform.release()}, {os.cpu_count()} logical CPUs, Python {platform.python_version()}",
        "files": len(files),
        "process_files": sum(f.is_process_file for f in files),
        "size_mb": round(sum(f.size for f in files) / mb, 1),
        "catalog_s": round(catalog_s, 2),
        "index_s": round(index_s, 2),
        "process_events": sum(len(read.events) for read in index),
        "full_parse": full,
        "parent_peak_mb": round(parent_peak / mb, 1),
        "biggest_file": {"name": biggest.source_file, "lines": len(events), "size_mb": round(biggest.size / mb, 2),
                         "peak_mb": round(file_peak / mb, 1)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("template")
    parser.add_argument("date")
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 4, 8])
    parser.add_argument("--pm", default="Module1")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    args = parser.parse_args()
    profile = ParsingProfile.model_validate_json(args.profile.read_text(encoding="utf-8"))
    print(json.dumps(bench(args.template, args.date, profile, pm=args.pm, workers=args.workers), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
