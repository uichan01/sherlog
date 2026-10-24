"""생성기 데이터셋 회귀 테스트: 기본 프로파일로 읽은 결과가 생성기의 줄별 정답(labels.jsonl)과 같다."""

import json
import sys
from pathlib import Path

import pytest

from parsing.catalog import list_dates, list_files, root_dir
from parsing.engine import parse_file
from parsing.profile import ParsingProfile
from parsing.runner import FileJob
from parsing.validator import check_profile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "log_generator"))
from generate_dataset import SCENARIOS, generate  # noqa: E402

PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))
FIELDS = ("log_type", "ts", "pm", "event_type", "level", "process_type", "submodule", "function", "args", "status")


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    return {scenario: generate(scenario, 1, 42, out, 0.15, 0.05)[0] for scenario in SCENARIOS}


def run_files(run):
    """Run 하나의 모듈 로그와 알람 파일. 경로 틀은 프로그램 설정과 같은 모양이다."""
    roots = [(str(run / "logs" / "{날짜}"), "Module1", "Module1"), (str(run / "alarm" / "{날짜}.log"), "alarm", None)]
    for template, source_root, pm in roots:
        for date in list_dates(template):
            for log_file in list_files(template, date, PROFILE, source_root):
                yield root_dir(template) / log_file.source_file, log_file, pm


def value(field):
    return field.value if hasattr(field, "value") else field


def test_default_profile_matches_every_generator_label(runs):
    by_type = {t.log_type: t for t in PROFILE.log_types}
    for scenario, run in runs.items():
        events = {}
        for path, log_file, pm in run_files(run):
            assert log_file.log_type, f"{scenario}: {log_file.source_file}의 종류를 모른다"
            parsed, _ = parse_file(path, source_root=log_file.source_root, source_file=log_file.source_file,
                                   log_profile=by_type[log_file.log_type], profile_version=PROFILE.version_id, pm=pm)
            events.update({(e.source_root, e.source_file, e.line_no): e for e in parsed})
        labels = [json.loads(line) for line in (run / "labels.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(labels) == len(events), scenario  # 모든 줄에 정답이 하나씩 있다
        wrong = []
        for label in labels:
            event = events[(label["source_root"], label["source_file"], label["line_no"])]
            got = {name: value(getattr(event, name)) for name in FIELDS}
            got["params"] = [{"name": p.name, "value": p.value, "unit": p.unit} for p in event.params]
            want = {name: label[name] for name in (*FIELDS, "params")}
            if event.parse_status.value != "ok" or got != want:
                wrong.append((label["source_file"], label["line_no"], event.parse_status.value,
                              {k: (got[k], want[k]) for k in want if got[k] != want[k]}))
        assert not wrong, f"{scenario}: {len(wrong)}줄 불일치, 예: {wrong[:3]}"


def test_validator_reads_every_generated_line(runs):
    jobs = [FileJob(path, log_file, pm=pm) for scenario in ("S0", "S2", "S5", "RS0", "RS1") for path, log_file, pm in run_files(runs[scenario])]
    report = check_profile(jobs, PROFILE)
    assert report.can_proceed
    for t in report.log_types:
        assert (t.verdict, t.unmatched, [r.rule_id for r in t.rules if r.review]) == ("all", {}, []), t.log_type
