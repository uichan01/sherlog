"""합성 사이트 생성기(S15P31B107-170, -207): PM별 로그·알람 루트, 시간 파일, CRLF, 재현성, 기본 프로파일로 모든 줄을
정답대로 읽는지, 시연 세트(설비 하나 알람 · 오류 시나리오 3건)의 사건 정답이 실제 줄을 가리키는지."""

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
from generate_site import DEMO_SCENARIOS, generate_site, write_demo_readme  # noqa: E402

PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))
FIELDS = ("log_type", "ts", "pm", "event_type", "level", "process_type", "submodule", "function", "args", "status")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "site-small"
    return out, generate_site(out, pms=3, days=2, seed=42)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("demo") / "demo"
    meta = generate_site(out, pms=3, days=1, seed=42, alarm_layout="equipment", scenarios=DEMO_SCENARIOS)
    write_demo_readme(out, meta)
    return out, meta


def line_at(out, ref):
    """`루트/상대경로:행` 근거가 가리키는 원문 줄."""
    path, no = ref.rsplit(":", 1)
    return (out / path).read_text(encoding="utf-8").splitlines()[int(no) - 1]


def labels_of(out):
    return [json.loads(line) for line in (out / "truth" / "labels.jsonl").read_text(encoding="utf-8").splitlines()]


def tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def test_logs_follow_base_date_module_and_each_pm_has_an_alarm_root(site):
    out, meta = site
    pms, folders = [f"Module{n}" for n in (1, 2, 3)], [f"PM{n}" for n in (1, 2, 3)]  # Base\YYYYMMDD\모듈 폴더\ (1차 멘토링 기록)
    assert sorted(p.name for p in out.iterdir()) == ["20261006", "20261007", *(f"{pm}_alarm" for pm in pms), "truth"]
    for day in ("20261006", "20261007"):
        assert sorted(p.name for p in (out / day).iterdir()) == folders  # 폴더 이름은 로그 속 이름과 다르다
    for pm in pms:
        assert sorted(p.name for p in (out / f"{pm}_alarm").iterdir()) == ["20261006.log", "20261007.log"]
    assert [(item["folder"], item["pm"], item["path_template"]) for item in meta["pms"]] == [
        (folder, pm, f"{{날짜}}/{folder}") for folder, pm in zip(folders, pms)]
    assert all(line.split("]")[1] == "[Module1" for line in (out / "20261006" / "PM1" / "sequence_10.log").read_text(encoding="utf-8").splitlines())
    assert meta["pm_aliases"] == {"PM1": "Module1", "PM2": "Module2", "PM3": "Module3"}
    for item in meta["pms"]:  # 하루 약 20장(생성기 계획 3장), PROC가 SUCCESS면 POST가 따른다
        assert 30 <= item["proc_runs"] == item["post_runs"] <= 60, item


def test_files_are_crlf_and_an_hour_file_holds_only_its_hour(site):
    out, _ = site
    for path in out.rglob("*.log"):
        data = path.read_bytes()
        assert data.endswith(b"\r\n") and data.count(b"\n") == data.count(b"\r\n"), path
    for path in out.glob("*/PM?/*.log"):  # 빈 시간 파일이 없고, 줄의 날짜·시는 파일 위치와 같다
        day, hour = path.parent.parent.name, path.stem.rsplit("_", 1)[1]
        stamp = f"[{day[:4]}/{day[4:6]}/{day[6:]} {hour}:"
        lines = path.read_text(encoding="utf-8").splitlines()
        assert lines and all(line.startswith(stamp) for line in lines), path


@pytest.mark.parametrize("name", ["site", "demo"])
def test_default_profile_reads_every_line_as_labelled(name, request):
    out, meta = request.getfixturevalue(name)
    by_type = {t.log_type: t for t in PROFILE.log_types}
    roots = [(str(out / item["path_template"]), item["pm"], item["pm"]) for item in meta["pms"]]
    roots += [(str(out / root / "{날짜}.log"), root, None) for root in meta["alarm_roots"].values()]  # 알람 줄은 줄의 PM 이름으로
    events = {}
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


@pytest.mark.parametrize("name", ["site", "demo"])
def test_the_same_function_never_overlaps_itself_on_one_pm(name, request):
    out, _ = request.getfixturevalue(name)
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


def test_demo_has_one_equipment_alarm_file_and_one_incident_per_pm(demo):
    out, meta = demo
    assert sorted(p.name for p in out.iterdir()) == ["20261006", "README.md", "alarm", "truth"]
    assert sorted(p.name for p in (out / "20261006").iterdir()) == ["PM1", "PM2", "PM3"]
    assert meta["alarm_roots"] == {"EQ1": "alarm"} and {item["equipment_id"] for item in meta["pms"]} == {"EQ1"}
    alarm = (out / "alarm" / "20261006.log").read_text(encoding="utf-8")
    assert all(f"[{pm}]" in alarm for pm in ("PM1", "PM2", "PM3"))  # 세 PM의 알람이 한 파일에 시각순으로
    incidents = json.loads((out / "truth" / "incidents.json").read_text(encoding="utf-8"))
    assert [(x["pm"], x["scenario"], x["expected_process_status"]) for x in incidents] == [
        ("Module1", "S1", "ABORTED"), ("Module2", "RS0", "ABORTED"), ("Module3", "RS1", "ABORTED")]
    for inc in incidents:
        assert inc["process_start"]["ts"][11:13] >= DEMO_SCENARIOS[int(inc["pm"][-1])][1][:2]  # 정한 시각 뒤 첫 공정
        assert f"/{inc['recipe']}.rcp " in inc["process_start"]["message"]  # 정답의 레시피가 그 공정 줄의 레시피다
        assert inc["cause_is_hypothesis"] and not inc["hardware_root_cause_verified"]
    assert {x["scenario"]: x["recipe"] for x in incidents}["RS0"] == "TEST_RCP_03"


def test_demo_evidence_points_at_the_lines_and_the_readme_names_them(demo):
    out, _ = demo
    readme = (out / "README.md").read_text(encoding="utf-8")
    incidents = json.loads((out / "truth" / "incidents.json").read_text(encoding="utf-8"))
    for inc in incidents:
        refs = [inc["process_start"], *inc["core_errors"], *inc["propagation"], *inc["recovered_errors"], *inc["related_alarms"]]
        assert inc["core_errors"] or inc["related_alarms"], inc["scenario"]  # RS1은 직접 오류 없이 알람만
        for ref in refs:
            module_refs = [r for r in ref["evidence"] if not r.startswith("alarm/")]
            assert module_refs and all(line_at(out, r).endswith(ref["message"]) for r in module_refs), ref
        for ref in inc["core_errors"] + inc["related_alarms"]:
            assert all(f"`{r}`" in readme for r in ref["evidence"]), ref  # 메모에 근거 위치가 빠짐없이
    interlock = next(x for x in incidents if x["scenario"] == "RS1")["related_alarms"][0]["evidence"]
    assert any(r.startswith("alarm/") and "[ACT][0005201][PM3]" in line_at(out, r) for r in interlock)


@pytest.mark.parametrize("scenarios", [{4: ("S1", "10:00")}, {1: ("S9", "10:00")}, {1: ("S1", "23:30")}])
def test_rejects_a_scenario_it_cannot_place(tmp_path, scenarios):
    with pytest.raises(ValueError):  # 없는 PM·없는 시나리오·자리가 없는 시각은 말없이 빼지 않는다
        generate_site(tmp_path / "x", pms=3, days=1, scenarios=scenarios)


def test_refuses_to_write_into_a_folder_it_did_not_make(tmp_path):
    real = tmp_path / "logs" / "Module1"
    real.mkdir(parents=True)
    (real / "keep.log").write_text("real", encoding="utf-8")
    with pytest.raises(ValueError):
        generate_site(tmp_path / "logs", pms=1, days=1)
    assert (real / "keep.log").read_text(encoding="utf-8") == "real"
