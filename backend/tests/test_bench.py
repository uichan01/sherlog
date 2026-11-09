import json
import sys
from pathlib import Path

from parsing.bench import bench
from parsing.catalog import list_files, root_dir
from parsing.engine import parse_file
from parsing.models import EventType
from parsing.profile import ParsingProfile
from parsing.runner import FileJob
from parsing.validator import check_profile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "log_generator"))
from generate_site import generate_site_day  # noqa: E402

PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))


def test_day_lines_are_all_read_and_bench_counts_them(tmp_path):
    meta = generate_site_day(tmp_path, pms=1, size_mb=1, submodules=3)
    pm = meta["pms"][0]
    assert 0.95 < pm["bytes"] / 2**20 < 1.1  # 목표 크기에 맞춰 채운다
    template = str(tmp_path / pm["path_template"])
    files = list_files(template, "20261006", PROFILE, pm["pm"])
    assert len(files) == pm["files"] and all(f.log_type for f in files)
    # 측정이 실제 파싱 경로를 타도록 하루 생성기의 줄은 기본 프로파일로 모두 읽혀야 한다
    report = check_profile([FileJob(root_dir(template) / f.source_file, f, pm=pm["pm"]) for f in files], PROFILE)
    assert all(t.verdict == "all" for t in report.log_types if t.log_type != "alarm")

    result = bench(template, "20261006", PROFILE, pm=pm["pm"], workers=[2], file_mb=[1])
    assert (result["full_parse"][2]["lines"], result["full_parse"][2]["failed"]) == (pm["lines"], 0)
    # 메모리는 새 프로세스의 작업 집합이다(-239). 늘린 파일은 요청한 크기를 넘지 않는다
    memory = result["memory_mb"]
    (grown,) = memory["by_file_size"]
    assert memory["parent"][2] > 0 and memory["worker_biggest"] > 0 and grown["worker"] > 0 and grown["parent"] > 0
    assert 0 < grown["size_mb"] <= 1 and grown["lines"] > result["biggest_file"]["lines"]
    assert result["process_files"] > 0 and result["process_events"] > 0

    # 공정 정답의 근거는 그 공정의 Run PROCESS 줄을 가리킨다
    rows = [json.loads(line) for line in (tmp_path / "truth" / "processes.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == pm["proc_runs"] + pm["post_runs"] and pm["proc_runs"] > 0
    for row in rows:
        path, no = row["evidence"].rsplit(":", 1)
        line = (tmp_path / path).read_text(encoding="utf-8").splitlines()[int(no) - 1]
        assert "===> Run PROCESS" in line and f"/{row['recipe']}.rcp" in line and row["start_ts"][11:] in line

    # 채운 함수 실행은 공정 안의 실행·다른 채운 실행과 같은 Submodule 안에서 겹치지 않고(-173, 다른 함수끼리도), 모두 끝난다
    by_type = {t.log_type: t for t in PROFILE.log_types}
    events = []
    for f in files:
        if f.log_type == "submodule":
            events += parse_file(root_dir(template) / f.source_file, source_root=pm["pm"], source_file=f.source_file,
                                 log_profile=by_type["submodule"], profile_version=PROFILE.version_id, pm=pm["pm"])[0]
    state, runs = {}, 0
    for e in sorted(events, key=lambda e: e.ts):  # 정렬이 안정적이라 같은 시각이면 파일 안 순서를 지킨다
        key = e.submodule
        if e.event_type == EventType.FUNCTION_RUN:
            assert not state.get(key), key  # 앞 실행이 끝나기 전에 다시 Run
            state[key], runs = True, runs + 1
        elif e.event_type == EventType.FUNCTION_END:
            assert state.get(key), key
            state[key] = False
    assert runs > 500 and not any(state.values())
