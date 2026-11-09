"""합성 사이트 생성기(S15P31B107-170, -207, -171): PM별 로그·알람 루트, 시간 파일, CRLF, 재현성, 기본 프로파일로 모든 줄을
정답대로 읽는지, 시연 세트(설비 하나 알람 · 오류 시나리오 3건)의 사건 정답이 실제 줄을 가리키는지,
공정 정답(processes.jsonl)이 파서가 읽은 공정 시작과 같고 FOUP 배정·자정 넘김·고정 wafer id 규칙을 지키는지,
패치 전후 비교 세트(-211)의 B가 A와 차이 정답만큼만 다른지, 정상 기준 세트(-240)의 정답 평균·σ가 로그에서 잰 값과 맞는지,
노이즈(-173)가 정답 위치에 있고 같은 Submodule 안의 함수 실행이 겹치지 않는지."""

import hashlib
import json
import math
import re
import statistics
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
import generate_site as site_module  # noqa: E402
from generate_site import (DEMO_SCENARIOS, IDLE_HOURS, PATCH_ALARM, PATCH_STEP, PATCH_WARNING, PM_OFFSET_MS,  # noqa: E402
                           STEP_JITTER_MS, generate_ab, generate_baseline, generate_site, generate_team, step_seconds,
                           write_demo_readme)

PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))
FIELDS = ("log_type", "ts", "pm", "event_type", "level", "process_type", "submodule", "function", "args", "status")

# 생성 세트(fixture)를 만드는 데 대부분의 시간이 든다 → 일부만 빼면 남은 테스트가 생성 비용을 떠안으므로 파일째 slow (-350, slow_tests.txt)
pytestmark = pytest.mark.slow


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


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    out = tmp_path_factory.mktemp("baseline") / "baseline-set"
    return out, generate_baseline(out, pms=3, days=3, seed=42)


@pytest.fixture(scope="module")
def team(tmp_path_factory):
    out = tmp_path_factory.mktemp("team") / "team"
    return out, generate_team(out, seed=42)


@pytest.fixture(scope="module")
def noisy(tmp_path_factory):
    """N1을 기본 비율보다 훨씬 많이 넣은 작은 사이트. 기본 비율이면 작은 세트에 쪼개진 줄이 없을 수 있어 파서 동작을 따로 본다."""
    out = tmp_path_factory.mktemp("noisy") / "noisy"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(site_module, "BLANK_PER_LINES", 50)
        mp.setattr(site_module, "SPLIT_SHARE", 1)
        return out, generate_site(out, pms=1, days=1, seed=42)


def noise_of(out):
    return json.loads((out / "truth" / "noise.json").read_text(encoding="utf-8"))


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


@pytest.mark.parametrize("name", ["site", "noisy"])
def test_files_are_crlf_and_an_hour_file_holds_only_its_hour(name, request):
    """줄 머리가 없는 줄은 정답에 적은 N1(빈 줄·쪼개진 메시지의 둘째 줄)뿐이다."""
    out, _ = request.getfixturevalue(name)
    noise = noise_of(out)
    blank, split = set(noise["blank_lines"]), set(noise["split_lines"])
    for path in out.rglob("*.log"):
        data = path.read_bytes()
        assert data.endswith(b"\r\n") and data.count(b"\n") == data.count(b"\r\n"), path
    for path in out.glob("*/PM?/*.log"):  # 빈 시간 파일이 없고, 줄의 날짜·시는 파일 위치와 같다
        day, hour = path.parent.parent.name, path.stem.rsplit("_", 1)[1]
        stamp = f"[{day[:4]}/{day[4:6]}/{day[6:]} {hour}:"
        rel = path.relative_to(out).as_posix()
        lines = path.read_text(encoding="utf-8").splitlines()
        assert lines and lines[0].startswith(stamp), path
        for no, line in enumerate(lines, 1):
            ref = f"{rel}:{no}"
            assert (line == "") == (ref in blank) and (ref in split) == (line != "" and not line.startswith("[")), ref
            assert line.startswith(stamp) or ref in blank | split, ref
    if name == "noisy":
        assert blank and split


@pytest.mark.parametrize("name", ["site", "demo", "patched", "baseline", "team", "noisy"])
def test_default_profile_reads_every_line_as_labelled(name, request):
    """빈 줄(N1)은 이벤트가 없고 정답에도 없다. 쪼개진 메시지의 둘째 줄(N1)은 줄 머리가 없어 못 읽은 줄로 남는다."""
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
        if label["noise"] == "N1":
            if (event.parse_status.value, event.unparsed_reason) != ("unparsed", "header_mismatch"):
                wrong.append((label["source_root"], label["source_file"], label["line_no"], event.parse_status.value))
            continue
        got = {name: getattr(getattr(event, name), "value", getattr(event, name)) for name in FIELDS}
        got["params"] = [{"name": p.name, "value": p.value, "unit": p.unit} for p in event.params]
        want = {name: label[name] for name in (*FIELDS, "params")}
        if event.parse_status.value != "ok" or got != want:
            wrong.append((label["source_root"], label["source_file"], label["line_no"], event.parse_status.value))
    assert not wrong, f"{len(wrong)}줄 불일치, 예: {wrong[:3]}"


@pytest.mark.parametrize("name", ["site", "demo", "patched", "baseline", "team"])
def test_function_runs_never_overlap_within_one_submodule(name, request):
    """-173: 같은 Submodule 안에서는 다른 함수끼리도 겹치지 않는다(Subfunction 줄에는 함수 이름이 없어 겹치면 귀속을
    가릴 수 없다). 하위 함수는 그 함수의 Run~End 안에서 차례로 돈다."""
    out, _ = request.getfixturevalue(name)
    state, sub_open = {}, {}
    for label in sorted((x for x in labels_of(out) if x["log_type"] == "submodule" and x["ts"]), key=lambda x: x["ts"]):
        key = (label["pm"], label["submodule"])
        kind = label["event_type"]
        if kind == "function_run":
            assert not state.get(key), (key, label["ts"])  # 앞 실행이 끝나기 전에 같은 Submodule에서 또 Run
            state[key] = label["function"]
        elif kind == "function_end":
            assert state.get(key) == label["function"], (key, label["ts"])
            state[key] = None
        elif kind in ("subfunction_start", "subfunction_end") and key[1] not in ("FUNC_FNC_PROC", "FUNC_FNC_POST"):
            assert state.get(key) and sub_open.get(key, False) == (kind == "subfunction_end"), (key, label["ts"])
            sub_open[key] = kind == "subfunction_start"


def rows_of(out):
    return [json.loads(line) for line in (out / "truth" / "processes.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("name", ["site", "demo", "patched", "baseline", "team"])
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


@pytest.mark.parametrize("name", ["site", "demo", "patched", "baseline", "team"])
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
    # 노이즈 줄(N5 복구 오류는 공정 시간 밖, N1 둘째 줄은 시각 없음)은 패치·기준 비교가 세는 공정 안 줄이 아니다
    for x in sorted((x for x in labels if x["log_type"] == "submodule" and not x["noise"]),
                    key=lambda x: (x["pm"], x["submodule"], x["ts"])):
        date, ts = x["ts"][:10].replace("-", ""), datetime.fromisoformat(x["ts"])
        counts[x["pm"], date, x["submodule"], x["event_type"], x["level"]] += 1
        if x["event_type"] == "process_run":
            recipe = re.search(r"/(\w+)\.rcp", line_at(out, f"{x['source_file']}:{x['line_no']}")).group(1)
            key, start, prev, step, open_step = (x["pm"], x["process_type"], recipe, date), ts, ts, 0, False
        elif x["event_type"] in ("step_run", "process_note", "process_end"):
            if open_step:  # Step 끝은 그 뒤 첫 공정 줄(다음 Step·Post Process 줄·End). BE 정상 기준(-80)과 같다
                times.setdefault((*key, step), []).append((ts - prev) // timedelta(milliseconds=1))
                open_step = False
            if x["event_type"] == "step_run":
                prev, step, open_step = ts, step + 1, True
            elif x["event_type"] == "process_end":
                times.setdefault((*key, "process"), []).append((ts - start) // timedelta(milliseconds=1))
    for x in labels:
        if x["event_type"] == "alarm_act" and x["log_type"] == "alarm":  # 모듈 로그의 ALARM OCCURRED(시나리오)는 세지 않는다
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


def test_patch_lines_and_alarms_are_inside_the_patched_processes(ab):
    """-307: 패치 비교는 고른 공정의 Run~End 안만 본다. B에 더한 WARNING 줄과 알람 ACT는 모두 패치한 레시피 PROC 공정 안이다."""
    out, _ = ab
    b = out / "B"
    windows, run = {}, {}
    for x in sorted((x for x in labels_of(b) if x["log_type"] == "submodule" and x["process_type"] == "PROC"
                     and x["event_type"] in ("process_run", "process_end")), key=lambda x: (x["pm"], x["ts"])):
        ts = datetime.fromisoformat(x["ts"])
        if x["event_type"] == "process_run":
            run[x["pm"]] = ts if f"/{PATCH_STEP[0]}.rcp " in line_at(b, f"{x['source_file']}:{x['line_no']}") else None
        elif run.get(x["pm"]):
            windows.setdefault(x["pm"], []).append((run.pop(x["pm"]), ts))
    inside = lambda x: any(s <= datetime.fromisoformat(x["ts"]) <= e for s, e in windows[x["pm"]])

    def key(x):
        return x["pm"], x["log_type"], x["generator_event_id"] or (x["source_file"], x["ts"], x["event_type"])
    a = {key(x) for x in labels_of(out / "A")}
    added = [x for x in labels_of(b) if key(x) not in a]
    lines = [x for x in added if x["log_type"] == "submodule"]
    acts = [x for x in added if x["event_type"] == "alarm_act"]
    assert lines and all(x["submodule"] == PATCH_WARNING[0] and inside(x) for x in lines)
    assert len(acts) == PATCH_ALARM[1] * len({(x["pm"], x["ts"][:10]) for x in acts}) and all(inside(x) for x in acts)


def baseline_truth_of(out):
    return json.loads((out / "truth" / "baseline_truth.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["baseline", "team"])
def test_baseline_truth_matches_the_times_in_the_logs(name, request):
    """정답의 기간별 수·평균·σ가 로그 줄에서 BE 정의로 잰 값과 같다(정답이 실제 줄과 어긋나면 BE 검증이 경고 없이 틀린다).
    팀 세트는 기준·비교 날 밖(사건 날·패치 날)의 공정을 세지 않는다."""
    out, _ = request.getfixturevalue(name)
    truth = baseline_truth_of(out)
    found = {}
    for (pm, ptype, recipe, date, key), values in measured(out)[0].items():
        period = "compare" if date in truth["compare_dates"] else "baseline" if date in truth["baseline_dates"] else None
        if period:
            found.setdefault((pm, ptype, recipe, key), {"baseline": [], "compare": []})[period] += values
    for item in truth["items"]:
        key = "process" if item["key"] == "process" else int(item["key"].split(":")[1])
        for period, values in found.pop((item["pm"], item["process_type"], item["recipe"], key)).items():
            want = item[period]
            assert (want and (want["count"], want["mean_ms"], want["sigma_ms"])) == (
                values and (len(values), round(statistics.fmean(values), 3), round(statistics.pstdev(values), 3))), (item, period)
    assert not found and truth["items"]


@pytest.mark.parametrize("name", ["baseline", "team"])
def test_baseline_set_draws_the_set_mean_and_sigma_and_shifts_one_step(name, request):
    """허용 오차: 평균은 항목·기간마다 표준오차의 4배 안, σ는 모든 Step 실행을 합친 비율이 1 ± 0.1. 비교 기간에는
    정한 한 Step만 평균이 shift만큼 길고, 그 차이는 잡음보다 충분히 크다."""
    out, _ = request.getfixturevalue(name)
    truth = baseline_truth_of(out)
    steps = [item for item in truth["items"] if "set" in item]
    spread = runs = 0
    for item in steps:
        mean, sigma = item["set"]["mean_ms"], item["set"]["sigma_ms"]
        assert sigma == pytest.approx(mean * truth["cv"])
        for period, shift in (("baseline", 0), ("compare", item["expected_shift_ms"])):
            got = item[period]
            if got:
                assert abs(got["mean_ms"] - mean - shift) <= 4 * sigma / math.sqrt(got["count"]), (item, period)
                spread += got["count"] * (got["sigma_ms"] ** 2 + (got["mean_ms"] - mean - shift) ** 2) / sigma ** 2
                runs += got["count"]
    assert math.sqrt(spread / runs) == pytest.approx(1, abs=0.1)
    (shifted,) = [item for item in steps if item["expected_shift_ms"]]
    shift = truth["shift"]
    assert (shifted["pm"], shifted["recipe"], shifted["key"].split(":")[1]) == (shift["pm"], shift["recipe"], str(shift["step_no"]))
    assert shifted["expected_shift_ms"] == pytest.approx(shifted["set"]["mean_ms"] * shift["share"])
    delta = shifted["compare"]["mean_ms"] - shifted["baseline"]["mean_ms"]
    noise = shifted["set"]["sigma_ms"] * math.sqrt(1 / shifted["baseline"]["count"] + 1 / shifted["compare"]["count"])
    assert abs(delta - shifted["expected_shift_ms"]) <= 4 * noise and delta > 3 * noise


def test_baseline_set_rejects_what_it_cannot_make(tmp_path):
    for kwargs in (dict(days=1), dict(pms=1), dict(cv=0.0), dict(cv=0.6)):  # 비교 기간이 없거나, 늘릴 PM이 없거나, σ가 이상하다
        with pytest.raises(ValueError):
            generate_baseline(tmp_path / "x", **kwargs)


def test_team_set_puts_each_role_on_its_own_day(team):
    """팀 세트(-306): 사건은 첫날, 정상 기준은 둘째·셋째 날, 비교는 넷째 날, 패치는 다섯째 날에만 있고 README가 그 값을 옮긴다."""
    out, meta = team
    assert list_dates(str(out / "{날짜}" / "PM1")) == [f"202610{d:02d}" for d in range(6, 11)]
    incidents = json.loads((out / "truth" / "incidents.json").read_text(encoding="utf-8"))
    assert sorted(x["scenario"] for x in incidents) == sorted(s for s, _ in DEMO_SCENARIOS.values())
    assert all(x["process_start"]["ts"].startswith("2026-10-06") for x in incidents)
    truth = baseline_truth_of(out)
    assert (truth["baseline_dates"], truth["compare_dates"]) == (["20261007", "20261008"], ["20261009"])
    patch = json.loads((out / "truth" / "patch_diff.json").read_text(encoding="utf-8"))["differences"]
    assert patch and {d["date"] for d in patch} == {"20261010"}
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert all(text in readme for text in ("2026-10-09", "2026-10-10", PATCH_STEP[0], PATCH_ALARM[0], "Module1_alarm"))


def test_team_patch_day_differs_from_the_days_before_only_by_the_patch_truth(team):
    """패치 날의 WARNING 줄·알람 수가 patch_diff와 같고 그 앞날에는 없다. 늘린 Step은 그날만 정해 둔 평균 + 60초 근처다."""
    out, _ = team
    times, counts, alarms = measured(out)
    patch = json.loads((out / "truth" / "patch_diff.json").read_text(encoding="utf-8"))["differences"]
    sub, _ = PATCH_WARNING
    warn = Counter({(pm, date): n for (pm, date, s, kind, level), n in counts.items() if (s, kind, level) == (sub, "info", "WARN")})
    assert warn == Counter({(d["pm"], d["date"]): d["b"] for d in patch if d["item"] == "event_count"})
    for d in (d for d in patch if d["item"] == "alarm_count"):
        assert alarms[d["alarm_pm"], d["date"], d["alarm_id"]] == d["b"] and d["b"] - d["a"] == PATCH_ALARM[1]
    recipe, step_no, seconds = PATCH_STEP
    offsets = noise_of(out)["step_offset_ms"]  # N6 PM별 고정 차이
    cv = json.loads((out / "truth" / "baseline_truth.json").read_text(encoding="utf-8"))["cv"]
    for d in (d for d in patch if d["item"] == "step_time"):
        mean = step_seconds(recipe, step_no) * 1000 + offsets[d["pm"]]
        sigma = mean * cv
        for date, shift in (("20261009", 0), (d["date"], seconds * 1000)):
            values = times[d["pm"], "PROC", recipe, date, step_no]
            assert abs(statistics.fmean(values) - mean - shift) <= 4 * sigma / math.sqrt(len(values)), (d["pm"], date)
        assert len(times[d["pm"], "PROC", recipe, d["date"], step_no]) == d["runs"]


def test_rejects_roles_that_would_share_a_day(tmp_path):
    """시나리오·정상 기준·패치가 같은 날에 겹치면 정답이 서로를 망가뜨리므로 만들지 않는다."""
    base = dict(pms=3, days=5, seed=42, scenarios=DEMO_SCENARIOS)
    for kwargs in (dict(patched=True), dict(step_cv=0.05), dict(step_cv=0.05, baseline_days=(1, 3), patched=True, patch_from=3)):
        with pytest.raises(ValueError):
            generate_site(tmp_path / "x", **base, **kwargs)


@pytest.mark.parametrize("name", ["site", "team"])
def test_noise_is_where_the_truth_says_and_is_not_an_incident(name, request):
    """-173: N2 쉬는 구간에는 그 PM의 파일이 없고, N4 알람·N5 복구 오류는 정답에 노이즈로 표시되며 사건 정답의 근거에 들지
    않는다. N5 복구 오류는 공정 시간 밖이고 바로 뒤에 Retry SUCCESS가 온다."""
    out, meta = request.getfixturevalue(name)
    noise, labels = noise_of(out), labels_of(out)
    by_ref = {f"{x['source_file']}:{x['line_no']}": x for x in labels if x["log_type"] == "submodule"}
    assert meta["noise"]["N1"]["blank_per_lines"] and noise["idle"] and noise["recovered_errors"] and noise["background_alarms"]
    folders = {item["pm"]: item["folder"] for item in meta["pms"]}
    for w in noise["idle"]:
        start, end = datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"])
        assert start.minute == 0 and IDLE_HOURS[0] <= (end - start) / timedelta(hours=1) <= IDLE_HOURS[1]
        while start < end:  # 정시부터 쉬어 그 시간 파일이 하나도 없다
            assert not list(out.glob(f"{start:%Y%m%d}/{folders[w['pm']]}/*_{start:%H}.log")), (w, start)
            start += timedelta(hours=1)
    rows = rows_of(out)
    for ref in noise["recovered_errors"]:
        x = by_ref[ref]
        assert (x["noise"], x["event_type"], x["level"], x["process_type"]) == ("N5", "error", "ERROR", None)
        assert not any(r["pm"] == x["pm"] and r["start_ts"] <= x["ts"] <= (r["end_ts"] or "9") for r in rows), ref
        path, no = ref.rsplit(":", 1)
        after = (out / path).read_text(encoding="utf-8").splitlines()[int(no):]
        assert any(line.endswith("Retry SUCCESS.") for line in after[:4]), ref
    acts = [f"{x['source_root']}/{x['source_file']}:{x['line_no']}" for x in labels if x["noise"] == "N4" and x["event_type"] == "alarm_act"]
    assert acts == noise["background_alarms"]
    assert {x["noise"] for x in labels} <= {None, "N1", "N4", "N5"}
    incidents = out / "truth" / "incidents.json"
    if incidents.exists():  # 사건 정답의 어떤 근거도 노이즈 줄을 가리키지 않는다
        refs = {e for inc in json.loads(incidents.read_text(encoding="utf-8"))
                for part in ("core_errors", "propagation", "recovered_errors", "related_alarms") for r in inc[part] for e in r["evidence"]}
        assert refs and not refs & (set(noise["recovered_errors"]) | set(noise["background_alarms"]))


def test_step_noise_is_far_smaller_than_a_one_second_step_difference(site):
    """-173 N6: PM별 고정 차이와 흔들림은 M1(같은 레시피에서 PM 하나의 Step이 1~3초 김, 멘토: 1초 차이도 특이사항)보다
    충분히 작다. 로그에서 잰 Step 길이가 기준 + PM 차이 근처에 있고, 그 차이는 1초의 1/2 안이다."""
    out, _ = site
    noise = noise_of(out)
    assert PM_OFFSET_MS + 3 * STEP_JITTER_MS < 1000 / 2 and noise["step_jitter_ms"] == STEP_JITTER_MS
    assert all(abs(ms) <= PM_OFFSET_MS for ms in noise["step_offset_ms"].values())
    spread = []
    for (pm, ptype, recipe, date, key), values in measured(out)[0].items():
        if key != "process":
            want = step_seconds(recipe, key) * 1000 + noise["step_offset_ms"][pm]
            spread += [ms - want for ms in values]
    # Step 끝은 다음 공정 줄이라 기준보다 30ms 남짓(첫 함수 시작 전 대기) 길게 잡힌다
    assert abs(statistics.fmean(spread) - 30) < 10 and statistics.pstdev(spread) == pytest.approx(STEP_JITTER_MS, rel=0.1)
    assert max(abs(x - 30) for x in spread) < 1000 / 2


def test_committed_team_logs_match_the_generator(team):
    """저장소의 synthetic_logs/team(팀이 같이 쓰는 로그)이 생성기 출력과 바이트까지 같다. 최신 dev를 받으면 로그도 최신이어야
    하므로, 생성기를 바꾸고 다시 만들지 않으면 실패한다. 줄별 정답(labels.jsonl)은 크고 개발에 안 쓰여 올리지 않는다."""
    out, _ = team
    fix = "python log_generator/generate_site.py --team 으로 다시 만들어 같은 MR에 올린다"

    def files(root):
        return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file() and p.name != "labels.jsonl"}

    want, have = files(out), files(REPO / "synthetic_logs" / "team")
    assert want.keys() == have.keys(), f"파일 목록이 다르다 ({sorted(want.keys() ^ have.keys())[:5]}). {fix}"
    changed = sorted(k for k in want if want[k].read_bytes() != have[k].read_bytes())
    assert not changed, f"내용이 다르다 ({changed[:5]}, 모두 {len(changed)}개). {fix}"
