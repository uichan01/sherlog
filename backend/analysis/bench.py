"""하루치 로그로 BE 2 단계별 시간과 메모리를 잰다(S15P31B107-188, NFR-03).

실행기(-84)가 탈 경로 그대로다: DATA 파싱 → -252 저장(SQLite) → event_batches → 경량 이벤트 → 계층 → 사건.
임시 폴더에 앱을 띄우고 모듈 하나·승인 프로파일·작업 하나를 등록한다. 카탈로그 단계(FilePipeline)는 뺀다.

    python log_generator/generate_site.py --day --output datasets/site-day --pms 1 --size-mb 176 --submodules 90
    cd backend && python -m analysis.bench "../datasets/site-day/{날짜}/PM1" 20261006

단계마다 벽시계 초와 끝난 때의 메모리(부모 프로세스 작업 집합 MB)를 적는다. 파싱 작업자 프로세스는 들어가지 않는다.
- store: 파싱 + 저장. 세부 초는 EventIngest 지표
- read: 저장 행 → 흐름 구간별 경량 이벤트(analysis.pipeline.read_segments)
- hierarchy · incidents: analysis.pipeline.analyze의 두 단계
read·hierarchy·incidents는 analyze처럼 순환 GC를 멈추고 잰다(gc_paused). --keep-gc는 멈추지 않는다(비교용).
"""

import argparse
import asyncio
import ctypes
import json
import os
import platform
import secrets
import sys
import tempfile
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Dict, Tuple

from analysis.hierarchy import build_hierarchy
from analysis.incidents import build_incidents
from analysis.ordering import stream_file
from analysis.pipeline import FIELDS, gc_paused, read_segments
from parsing.catalog import list_files, root_dir
from parsing.profile import ParsingProfile
from parsing.runner import FileJob

DEFAULT_PROFILE = Path(__file__).parent.parent / "parsing" / "profiles" / "dummy_etch.json"
MB = 1024 * 1024


def rss_mb() -> Tuple[float, float]:
    """(지금, 최대) 작업 집합 MB."""
    if sys.platform == "win32":
        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [
                (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                               "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                               "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
        if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            raise ctypes.WinError()
        return round(c.WorkingSetSize / MB, 1), round(c.PeakWorkingSetSize / MB, 1)
    import resource  # Linux: ru_maxrss는 KB이고 지금 값은 /proc에서 읽는다
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    pages = int(Path("/proc/self/statm").read_text().split()[1])
    return round(pages * os.sysconf("SC_PAGE_SIZE") / MB, 1), round(peak, 1)


@contextmanager
def job_context(template: str, date: str, profile: ParsingProfile, pm: str):
    """임시 결과 폴더의 앱에 작업 하나를 parsing 상태로 연다. (호출 함수, JobContext)를 준다."""
    from fastapi.testclient import TestClient

    from api import LocalConfig, create_app
    from api.job_service import JobContext
    from api.settings_models import Settings

    with tempfile.TemporaryDirectory() as tmp:
        config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=Path(tmp))
        app = create_app(config)
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-Sherlog-Session": config.session_token}) as client:
            runtime = app.state.runtime
            settings, _ = runtime.settings.get()
            body = settings.model_dump(mode="json")
            body.update(modules=[{"module_id": "bench", "equipment_id": "BENCH", "pm": pm, "aliases": [],
                                  "root": {"path_template": template, "source_type": "SYNTHETIC",
                                           "masking_scope": "synthetic"},
                                  "default_profile_version": None, "default_baselines": []}],
                        default_module_id="bench")
            runtime.settings.store.save(Settings.model_validate(body))
            runtime.database.write(lambda unit: runtime.profiles.repository.insert(unit, profile))
            r = client.post("/api/jobs", json={"module_id": "bench", "target_date": date,
                                                "profile_version": profile.version_id, "mode": "full"})
            if r.status_code != 202:
                raise RuntimeError(f"작업 등록 실패 {r.status_code}: {r.text}")
            job_id = r.json()["job_id"]
            call = lambda fn, *a, **k: client.portal.call(lambda: fn(*a, **k))
            call(runtime.jobs.repository.start, job_id)
            yield call, JobContext(runtime.jobs, job_id, asyncio.Event()), Path(tmp)


def bench(template: str, date: str, profile: ParsingProfile, *, pm: str = "Module1", workers: int = 4,
          pause_gc: bool = True) -> Dict:
    template = os.path.abspath(template)  # 모듈 설정은 `..` 없는 절대 경로만 받는다
    profile = profile.model_copy(update={"status": "approved"})
    files = [f for f in list_files(template, date, profile, pm) if f.log_type]
    stages = {}

    @contextmanager
    def stage(name):
        extra = {}
        started = time.perf_counter()
        yield extra
        stages[name] = {"seconds": round(time.perf_counter() - started, 1), "rss_mb": rss_mb()[0], **extra}

    with job_context(template, date, profile, pm) as (call, ctx, tmp):
        ids, streams = {}, []
        for n, f in enumerate(files, 1):
            call(ctx.put_file, {"file_id": f"f{n}", "source_root": f.source_root, "source_file": f.source_file,
                                "log_type": f.log_type, "size_bytes": f.size, "mtime": f.mtime, "read_offset": 0,
                                "line_count": 0, "state": "pending", "stats": None, "error": None})
            file_id = f"{f.source_root}/{f.source_file}"
            ids[file_id] = f"f{n}"
            streams.append(stream_file(file_id, f, profile))

        with stage("store") as out:
            jobs = [FileJob(root_dir(template) / f.source_file, f, pm=pm) for f in files]
            m = call(ctx.persist_parsed_files, jobs, profile, workers=workers)
            out.update(events=m["events"], failed_files=m["failed_files"],
                       db_mb=round(sum(p.stat().st_size for p in tmp.rglob("*") if p.is_file()) / MB, 1),
                       **{k: round(m[k + "_seconds"], 1) for k in ("input_wait", "serialization", "sql", "write_wait")})

        with gc_paused() if pause_gc else nullcontext():  # analyze()와 같게
            with stage("read") as out:
                segs = list(read_segments(streams, lambda file_id: ctx.event_batches(ids[file_id], fields=FIELDS),
                                          complete=lambda group: True))
                out.update(segments=len(segs), largest_events=max(len(s.events) for s in segs))

            with stage("hierarchy") as out:
                hierarchy = build_hierarchy(segs)
                out.update(executions=len(hierarchy.executions), links=len(hierarchy.links))

            with stage("incidents") as out:
                out.update(incidents=len(build_incidents(segs, hierarchy, rules_version="bench",
                                                         alarm_observed=False)))

    return {
        "machine": f"{platform.system()} {platform.release()}, {os.cpu_count()} logical CPUs, "
                   f"Python {platform.python_version()}",
        "workers": workers,
        "pause_gc": pause_gc,
        "files": len(files),
        "size_mb": round(sum(f.size for f in files) / MB, 1),
        "stages": stages,
        "be2_seconds": round(sum(stages[s]["seconds"] for s in ("read", "hierarchy", "incidents")), 1),
        "peak_rss_mb": rss_mb()[1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("template", help="모듈 로그 경로 틀. 예: ../datasets/site-day/{날짜}/PM1")
    parser.add_argument("date", help="YYYYMMDD")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pm", default="Module1")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--keep-gc", action="store_true", help="순환 GC를 멈추지 않고 잰다(비교용)")
    args = parser.parse_args()
    profile = ParsingProfile.model_validate_json(args.profile.read_text(encoding="utf-8"))
    print(json.dumps(bench(args.template, args.date, profile, pm=args.pm, workers=args.workers,
                           pause_gc=not args.keep_gc),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
