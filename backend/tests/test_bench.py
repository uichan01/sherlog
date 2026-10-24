import sys
from pathlib import Path

from parsing.bench import bench
from parsing.catalog import list_files, root_dir
from parsing.profile import ParsingProfile
from parsing.runner import FileJob
from parsing.validator import check_profile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "log_generator"))
from generate_day import generate_day  # noqa: E402

PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))


def test_day_lines_are_all_read_and_bench_counts_them(tmp_path):
    totals = generate_day(tmp_path, size_mb=1, submodules=3, process_gap_s=(3000, 3600))
    template = str(tmp_path / "{날짜}")
    files = list_files(template, "20261006", PROFILE, "Module1")
    assert len(files) == totals["files"] and all(f.log_type for f in files)
    # 측정이 실제 파싱 경로를 타도록 하루 생성기의 줄은 기본 프로파일로 모두 읽혀야 한다
    report = check_profile([FileJob(root_dir(template) / f.source_file, f, pm="Module1") for f in files], PROFILE)
    assert all(t.verdict == "all" for t in report.log_types if t.log_type != "alarm")

    result = bench(template, "20261006", PROFILE, workers=[2])
    assert (result["full_parse"][2]["lines"], result["full_parse"][2]["failed"]) == (totals["lines"], 0)
    assert result["process_files"] > 0 and result["process_events"] > 0
