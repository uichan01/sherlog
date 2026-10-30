"""합성 사이트 생성기(S15P31B107-170): PM별 로그·알람 루트, 시간 파일, CRLF, 재현성, 기본 프로파일로 모든 줄을 정답대로 읽는지."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from parsing.catalog import list_dates, list_files, root_dir
from parsing.engine import parse_file
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "log_generator"))
from generate_site import generate_site  # noqa: E402

PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))
FIELDS = ("log_type", "ts", "pm", "event_type", "level", "process_type", "submodule", "function", "args", "status")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "site-small"
    return out, generate_site(out, pms=3, days=2, seed=42)


def labels_of(out):
    return [json.loads(line) for line in (out / "truth" / "labels.jsonl").read_text(encoding="utf-8").splitlines()]


def tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def test_each_pm_has_its_own_log_and_alarm_root_for_every_day(site):
    out, meta = site
    pms = [f"Module{n}" for n in (1, 2, 3)]
    assert sorted(p.name for p in out.iterdir()) == sorted([*pms, *(f"{pm}_alarm" for pm in pms), "truth"])
    for pm in pms:
        assert sorted(p.name for p in (out / pm).iterdir()) == ["20261006", "20261007"]
        assert sorted(p.name for p in (out / f"{pm}_alarm").iterdir()) == ["20261006.log", "20261007.log"]
    assert meta["pm_aliases"] == {"PM1": "Module1", "PM2": "Module2", "PM3": "Module3"}
    for item in meta["pms"]:  # 하루 약 20장(생성기 계획 3장), PROC가 SUCCESS면 POST가 따른다
        assert 30 <= item["proc_runs"] == item["post_runs"] <= 60, item


def test_files_are_crlf_and_an_hour_file_holds_only_its_hour(site):
    out, _ = site
    for path in out.rglob("*.log"):
        data = path.read_bytes()
        assert data.endswith(b"\r\n") and data.count(b"\n") == data.count(b"\r\n"), path
    for path in out.glob("Module?/*/*.log"):  # 빈 시간 파일이 없고, 줄의 날짜·시는 파일 위치와 같다
        day, hour = path.parent.name, path.stem.rsplit("_", 1)[1]
        stamp = f"[{day[:4]}/{day[4:6]}/{day[6:]} {hour}:"
        lines = path.read_text(encoding="utf-8").splitlines()
        assert lines and all(line.startswith(stamp) for line in lines), path


def test_default_profile_reads_every_line_as_labelled(site):
    out, meta = site
    by_type = {t.log_type: t for t in PROFILE.log_types}
    events = {}
    for item in meta["pms"]:
        roots = [(str(out / item["log_root"] / "{날짜}"), item["log_root"], item["pm"]),
                 (str(out / item["alarm_root"] / "{날짜}.log"), item["alarm_root"], None)]
        for template, source_root, pm in roots:
            for date in list_dates(template):
                for log_file in list_files(template, date, PROFILE, source_root):
                    assert log_file.log_type, log_file.source_file
                    parsed, _ = parse_file(root_dir(template) / log_file.source_file, source_root=source_root,
                                           source_file=log_file.source_file, log_profile=by_type[log_file.log_type],
                                           profile_version=PROFILE.version_id, pm=pm, pm_aliases=meta["pm_aliases"])
                    events.update({(e.source_root, e.source_file, e.line_no): e for e in parsed})
    labels = labels_of(out)
    assert len(labels) == len(events)  # 모든 줄에 정답이 하나씩 있다
    wrong = []
    for label in labels:
        event = events[(label["source_root"], label["source_file"], label["line_no"])]
        got = {name: getattr(getattr(event, name), "value", getattr(event, name)) for name in FIELDS}
        got["params"] = [{"name": p.name, "value": p.value, "unit": p.unit} for p in event.params]
        want = {name: label[name] for name in (*FIELDS, "params")}
        if event.parse_status.value != "ok" or got != want:
            wrong.append((label["source_root"], label["source_file"], label["line_no"], event.parse_status.value))
    assert not wrong, f"{len(wrong)}줄 불일치, 예: {wrong[:3]}"


def test_the_same_function_never_overlaps_itself_on_one_pm(site):
    out, _ = site
    state = {}
    for label in sorted((x for x in labels_of(out) if x["log_type"] == "submodule"), key=lambda x: x["ts"]):
        key = (label["pm"], label["submodule"], label["function"])
        if label["event_type"] == "function_run":
            assert not state.get(key), key  # 앞 실행이 끝나기 전에 다시 Run
            state[key] = True
        elif label["event_type"] == "function_end":
            assert state.get(key), key
            state[key] = False


def test_same_seed_gives_same_bytes_and_overwrites_only_its_own_folder(tmp_path):
    first = tmp_path / "a"
    generate_site(first, pms=1, days=1, seed=7)
    before = tree(first)
    generate_site(first, pms=1, days=1, seed=7)  # 자기가 만든 폴더는 다시 쓴다
    assert tree(first) == before
    generate_site(tmp_path / "b", pms=1, days=1, seed=8)
    assert tree(tmp_path / "b") != before


def test_refuses_to_write_into_a_folder_it_did_not_make(tmp_path):
    real = tmp_path / "logs" / "Module1"
    real.mkdir(parents=True)
    (real / "keep.log").write_text("real", encoding="utf-8")
    with pytest.raises(ValueError):
        generate_site(tmp_path / "logs", pms=1, days=1)
    assert (real / "keep.log").read_text(encoding="utf-8") == "real"
