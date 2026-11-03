"""합성 사이트 생성기(S15P31B107-170, -207, -171): PM별 로그·알람 루트, 시간 파일, CRLF, 재현성, 기본 프로파일로 모든 줄을
정답대로 읽는지, 시연 세트(설비 하나 알람 · 오류 시나리오 3건)의 사건 정답이 실제 줄을 가리키는지,
공정 정답(processes.jsonl)이 파서가 읽은 공정 시작과 같고 FOUP 배정·자정 넘김·고정 wafer id 규칙을 지키는지,
패치 전후 비교 세트(-211)의 B가 A와 차이 정답만큼만 다른지."""

import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from parsing.catalog import list_dates, list_files, root_dir
from parsing.engine import parse_file
from parsing.models import EventType
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "log_generator"))
from generate_site import (DEMO_SCENARIOS, PATCH_ALARM, PATCH_STEP, PATCH_WARNING, generate_ab, generate_site,  # noqa: E402
                           write_demo_readme)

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


@pytest.fixture(scope="module")
def ab(tmp_path_factory):
    out = tmp_path_factory.mktemp("ab")
    return out, generate_ab(out, pms=3, days=2, seed=42)  # 2일: 자정을 넘는 PROC와 날짜별 정답까지 본다


@pytest.fixture(scope="module")
def patched(ab):
    out, meta = ab
    return out / "B", meta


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


@pytest.mark.parametrize("name", ["site", "demo", "patched"])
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


@pytest.mark.parametrize("name", ["site", "demo", "patched"])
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


def rows_of(out):
    return [json.loads(line) for line in (out / "truth" / "processes.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("name", ["site", "demo", "patched"])
def test_process_truth_matches_the_process_starts_the_parser_reads(name, request):
    out, meta = request.getfixturevalue(name)
    by_type = {t.log_type: t for t in PROFILE.log_types}
    for item in meta["pms"]:
        template = str(out / item["path_template"])
        parsed = []
        for date in list_dates(template):
            for log_file in list_files(template, date, PROFILE, item["pm"]):
                if log_file.is_process_file:
                    events, _ = parse_file(root_dir(template) / log_file.source_file, source_root=item["pm"],
                                           source_file=log_file.source_file, log_profile=by_type[log_file.log_type],
                                           profile_version=PROFILE.version_id, pm=item["pm"])
                    parsed += [(date, e.process_type.value, f"{e.source_file}:{e.line_no}")
                               for e in events if e.event_type is EventType.PROCESS_RUN]
        rows = [r for r in rows_of(out) if r["pm"] == item["pm"]]
        assert parsed and sorted(parsed) == sorted((r["date"], r["process_type"], r["evidence"]) for r in rows)


@pytest.mark.parametrize("name", ["site", "demo", "patched"])
def test_wafers_follow_the_foup_rule_and_processes_never_overlap(name, request):
    out, meta = request.getfixturevalue(name)
    chambers, seen = len(meta["pms"]), set()
    for item in meta["pms"]:
        n = int(item["folder"].removeprefix("PM"))
        rows = [r for r in rows_of(out) if r["pm"] == item["pm"]]
        for r in rows:
            line = line_at(out, r["evidence"])
            if r["process_type"] == "PROC":  # LOT.<로드 포트><챔버>: PM n 로그의 접미사는 늘 n, 웨이퍼 k(슬롯 k-1)는 챔버 ((k-1) mod 3)+1
                assert re.fullmatch(rf"{r['lot']}\.[ABC]{n:02d}", r["wafer"]) and r["slot"] % chambers + 1 == n, r
                assert line.endswith(f".rcp {r['wafer']} {r['lot']} {r['slot']} mode.")
                assert (r["lot"], r["slot"]) not in seen  # 한 FOUP의 웨이퍼는 한 번만 공정한다
                seen.add((r["lot"], r["slot"]))
            else:
                assert (r["lot"], r["wafer"], r["slot"]) == (None, None, None) and line.endswith(".rcp mode.")
        assert all(a["end_ts"] < b["start_ts"] for a, b in zip(rows, rows[1:]))  # 한 PM 안에서 공정이 겹치지 않는다


def test_a_cut_process_stays_in_the_truth_without_an_end(tmp_path):
    out = tmp_path / "cut"
    generate_site(out, pms=1, days=1, scenarios={1: ("RS2", "10:00")})
    rows = rows_of(out)
    starts = [line for path in out.glob("*/PM1/FUNC_FNC_*.log")
              for line in path.read_text(encoding="utf-8").splitlines() if "===> Run PROCESS" in line]
    assert len(rows) == len(starts)  # 다음 공정이 이어져도 끊긴 공정을 말없이 빼지 않는다
    cut = [r for r in rows if r["scenario"] == "RS2"]
    assert len(cut) == 1 and (cut[0]["end_ts"], cut[0]["status"]) == (None, None)


def test_pm1_crosses_midnight_and_its_post_starts_the_next_day(site):
    out, _ = site
    rows = [r for r in rows_of(out) if r["pm"] == "Module1"]
    crossing = [i for i, r in enumerate(rows) if r["process_type"] == "PROC" and r["date"] == "20261006"
                and r["end_ts"] >= "2026-10-07"]
    assert crossing, "자정을 넘는 PROC가 없다"
    proc, post = rows[crossing[0]], rows[crossing[0] + 1]
    assert proc["start_ts"][11:15] == "23:5" and proc["evidence"].startswith("20261006/PM1/")
    assert post["process_type"] == "POST" and post["date"] == "20261007" and post["evidence"].startswith("20261007/PM1/")


def test_wafer_id_lines_stay_fixed_within_a_proc(site):
    out, meta = site
    for item in meta["pms"]:
        procs = [r for r in rows_of(out) if r["pm"] == item["pm"] and r["process_type"] == "PROC"]
        lines = [line for path in out.glob(f"*/{item['folder']}/Submodule*.log")
                 for line in path.read_text(encoding="utf-8").splitlines() if " ) wafer id : " in line]
        assert lines
        for line in lines:
            ts = datetime.strptime(line[1:24], "%Y/%m/%d %H:%M:%S.%f").isoformat(timespec="milliseconds")
            owner = [r for r in procs if r["start_ts"] <= ts <= r["end_ts"]]  # 공정 밖 함수에는 wafer id 줄이 없다
            assert len(owner) == 1 and line.endswith(f"wafer id : Wafer{owner[0]['slot'] + 1:02d}"), line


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


def measured(out):
    """BE가 A·B에서 셀 값. 시간: (PM, 공정 종류, 레시피, 시작 날짜, Step 번호 또는 "process") → ms 목록,
    줄 수: (PM, 날짜, Submodule, 종류, 수준), 알람: (알람 PM, 날짜, 알람 ID)의 ACT 수. 날짜는 차이 정답처럼 공정 시작·줄 시각 기준."""
    labels = labels_of(out)
    times, counts, alarms = {}, Counter(), Counter()
    for x in sorted((x for x in labels if x["log_type"] == "submodule"), key=lambda x: (x["pm"], x["submodule"], x["ts"])):
        date, ts = x["ts"][:10].replace("-", ""), datetime.fromisoformat(x["ts"])
        counts[x["pm"], date, x["submodule"], x["event_type"], x["level"]] += 1
        if x["event_type"] == "process_run":
            recipe = re.search(r"/(\w+)\.rcp", line_at(out, f"{x['source_file']}:{x['line_no']}")).group(1)
            key, start, prev, step = (x["pm"], x["process_type"], recipe, date), ts, ts, 0
        elif x["event_type"] in ("step_run", "process_end"):  # Step 끝은 다음 Step 시작, 마지막 Step은 End(BE 정상 기준과 같음)
            if step:
                times.setdefault((*key, step), []).append((ts - prev) // timedelta(milliseconds=1))
            prev, step = ts, step + 1
            if x["event_type"] == "process_end":
                times.setdefault((*key, "process"), []).append((ts - start) // timedelta(milliseconds=1))
    for x in labels:
        if x["event_type"] == "alarm_act":
            line = line_at(out, f"{x['source_root']}/{x['source_file']}:{x['line_no']}")
            alarm_id, alarm_pm = re.search(r"\[ACT\]\[(\d+)\]\[(\w+)\]", line).groups()
            alarms[alarm_pm, x["source_file"][:8], alarm_id] += 1
    return times, counts, alarms


def test_b_differs_from_a_only_by_the_patch_truth(ab):
    """정해진 차이 밖에서는 A·B의 분포가 같다(여기서는 값까지 같다): BE가 셀 시간·줄 수·알람 수의 차이가 patch_diff.json과 같다."""
    out, _ = ab
    (a_times, a_counts, a_alarms), (b_times, b_counts, b_alarms) = measured(out / "A"), measured(out / "B")
    truth = json.loads((out / "B" / "truth" / "patch_diff.json").read_text(encoding="utf-8"))["differences"]
    longer = {(d["pm"], d["process_type"], d["recipe"], d["date"], d.get("step_no", "process")): (d["runs"], d["delta_ms"])
              for d in truth if d["item"] in ("step_time", "process_time")}
    assert longer and longer.keys() <= a_times.keys() and a_times.keys() == b_times.keys()
    for key, before in a_times.items():
        runs, delta = longer.get(key, (len(before), 0))
        assert len(before) == len(b_times[key]) == runs and [y - x for x, y in zip(before, b_times[key])] == [delta] * runs, key
    for item, a, b, key in (("event_count", a_counts, b_counts, lambda d: (d["pm"], d["date"], d["submodule"], "info", d["level"])),
                            ("alarm_count", a_alarms, b_alarms, lambda d: (d["alarm_pm"], d["date"], d["alarm_id"]))):
        rows = [d for d in truth if d["item"] == item]
        assert rows and all(a[key(d)] == d["a"] for d in rows), item
        assert b - a == Counter({key(d): d["b"] - d["a"] for d in rows}) and not a - b, item


def test_b_keeps_every_a_line_and_only_moves_the_lines_after_the_longer_step(ab):
    out, _ = ab

    def by_id(root):
        return {(x["pm"], x["log_type"], x["generator_event_id"]): x for x in labels_of(root) if x["generator_event_id"]}

    def alarm_lines(root):
        return Counter(line for path in root.glob("*_alarm/*.log") for line in path.read_text(encoding="utf-8").splitlines())

    a, b = by_id(out / "A"), by_id(out / "B")
    added = [b[k] for k in b.keys() - a.keys()]
    assert a.keys() <= b.keys() and added
    assert all((x["submodule"], x["event_type"], x["level"]) == (PATCH_WARNING[0], "info", "WARN") for x in added)
    same, gaps = [f for f in (*FIELDS, "params") if f != "ts"], Counter()
    for k, x in a.items():
        assert {f: x[f] for f in same} == {f: b[k][f] for f in same}, k
        gaps[(datetime.fromisoformat(b[k]["ts"]) - datetime.fromisoformat(x["ts"])) // timedelta(milliseconds=1)] += 1
    assert gaps.keys() == {0, PATCH_STEP[2] * 1000}  # 늘린 Step 뒤 줄만 그만큼 늦다
    extra = alarm_lines(out / "B") - alarm_lines(out / "A")
    assert extra and not alarm_lines(out / "A") - alarm_lines(out / "B")
    assert all(f"[{PATCH_ALARM[0]}]" in line for line in extra)
