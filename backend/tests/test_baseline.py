import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from analysis.baseline import (ItemRequest, Observation, allowed_range, build_items, compare, deviation, observe,
                               sample_policy, sample_reasons, scope_mismatch)
from analysis.hierarchy import Segment, build_hierarchy
from test_hierarchy import WAFER, dummy_hierarchy, ev, process

REPO = Path(__file__).resolve().parents[2]
CASES = json.loads((REPO / "docs/requirements/DOMAIN_REVIEW_CASES.json").read_text(encoding="utf-8"))
CASES = CASES.get("cases", CASES)
SCOPE = {"pm": "PM1", "recipe": "R1", "process_type": "PROC", "profile_version": "v1"}


@pytest.mark.parametrize("case", [c for c in CASES if c["kind"] == "deviation"], ids=lambda c: c["id"])
def test_deviation_matches_the_domain_reference(case):
    data, want = case["input"], case["expected"]
    got = deviation(data["value"], data["reference"], data["unit"], data["reference_unit"], data["threshold_percent"])
    assert got["null_reason"] == want["null_reason"] and got["candidate"] == want["candidate"]
    assert got["percent"] == (None if want["percent"] is None else Decimal(want["percent"]))


@pytest.mark.parametrize("case", [c for c in CASES if c["kind"] == "sample_policy"], ids=lambda c: c["id"])
def test_sample_policy_matches_the_domain_reference(case):
    assert sample_policy(case["input"]["values"]) == case["expected"]


def full(x, *, status=None, profile="v1"):
    for e in x:
        e.status, e.profile_version = None, profile
    if status and x[-1].event_type == "process_result":
        x[-2].status = status
    return x


def hier(*segs):
    segs = [Segment(s, True) for s in segs]
    h = build_hierarchy(segs)
    return h, {e.event_id: e for s in segs for e in s.events}


def named(n, ms, no, name):
    return ev(n, "step_run", ms, attrs={"step_no": str(no), "step_name": name})


def test_observe_times_the_process_and_each_step_with_repeated_steps_as_next_occurrence():
    # Step 번호는 원문 그대로(1, 1, 3): 같은 Step이 다시 나오면 occurrence 2, ordinal(1,2,3)과 다르다
    events = full([ev(1, "process_run", 0, attrs=WAFER), named(2, 100, 1, "Etch"), named(3, 250, 1, "Etch"),
                   named(4, 600.25, 3, "Dechuck"), ev(5, "process_end", 1000), ev(6, "process_result", 1010)])
    h, by_id = hier(events)
    got = observe(h, by_id)["process:submodule:1"]
    assert [(o.key, o.occurrence, o.value, o.event_ids) for o in got] == [
        ("process", 1, Decimal(1000), ("submodule:1", "submodule:5")),
        ("step:1:Etch", 1, Decimal(150), ("submodule:2", "submodule:3")),
        ("step:1:Etch", 2, Decimal("350.25"), ("submodule:3", "submodule:4")),  # 마이크로초까지 그대로
        ("step:3:Dechuck", 1, Decimal("399.75"), ("submodule:4", "submodule:5"))]
    assert {o.unit for o in got} == {"ms"} and {o.kind for o in got} == {"duration"}
    open_end = observe(*hier(full(process(1, 0, steps=(1,), end=False))))["process:submodule:1"]
    assert [(o.key, o.value, o.null_reason) for o in open_end] == [
        ("process", None, "end_not_recorded"), ("step:1:S1", None, "end_not_recorded")]


def test_samples_must_be_successful_and_in_the_same_scope():
    def reasons(status="SUCCESS", **kw):
        h, by_id = hier(full(process(1, 0, **kw), status=status))
        return sample_reasons(next(e for e in h.executions if e.execution_type == "process"), by_id, SCOPE)

    assert reasons() == []
    assert reasons(status="ABORTED") == ["incomplete_or_unsuccessful"]
    assert reasons(end=False) == ["incomplete_or_unsuccessful"]
    assert reasons(pm="PM2") == ["pm_mismatch"]
    assert reasons(kind="POST") == ["process_type_mismatch"]
    assert reasons(attrs={**WAFER, "recipe": "R2"}) == ["recipe_mismatch"]
    h, by_id = hier(full(process(1, 0), status="SUCCESS", profile="v2"))
    assert scope_mismatch(next(e for e in h.executions if e.execution_type == "process"), by_id, SCOPE) == ["profile_version"]
    # recipe가 두 값으로 찍혀 -72가 conflict로 둔 공정은 같은 레시피로 보지 않는다
    conflict = full(process(1, 0, steps=(1,)), status="SUCCESS")
    conflict.insert(2, ev(9, "info", 150, attrs={"recipe": "R9"}))
    h, by_id = hier(conflict)
    assert "recipe_mismatch" in sample_reasons(next(e for e in h.executions if e.execution_type == "process"), by_id, SCOPE)


def obs(key, value, *, unit="ms", occurrence=1, reason=None, kind="duration"):
    return Observation(key, occurrence, kind, unit, None if value is None else Decimal(str(value)), reason, (f"e:{key}:{value}",))


def test_items_exclude_bad_samples_per_item_and_compute_from_raw_values():
    samples = [("J1", "p1", [obs("process", 90), obs("step:1:A", 10)]),
               ("J1", "p2", [obs("process", 110), obs("step:1:A", 1, unit="s")]),  # 단위가 다르면 이 항목에서만 뺀다
               ("J2", "p3", [obs("process", None, reason="end_not_recorded")])]
    req = [ItemRequest("process", 1, "duration", "ms", {"mode": "mean_3sigma"}),
           ItemRequest("step:1:A", 1, "duration", "ms", {"mode": "min_max"}),
           ItemRequest("step:9:Z", 1, "duration", "ms", {"mode": "min_max"})]
    got = build_items(samples, req)
    process, step = got.items
    assert (process["sample_count"], process["mean"], process["stddev"]) == (2, 100.0, 10.0)  # 모집단 σ
    assert (process["lower"], process["upper"]) == (70.0, 130.0)
    assert process["sample_refs"] == [("J1", "e:process:90"), ("J1", "e:process:110")]
    assert (step["sample_count"], step["stddev"], step["lower"], step["upper"]) == (1, 0.0, 10.0, 10.0)
    assert got.excluded == [
        {"key": "process", "occurrence": 1, "job_id": "J2", "execution_id": "p3", "reason": "end_not_recorded"},
        {"key": "step:1:A", "occurrence": 1, "job_id": "J1", "execution_id": "p2", "reason": "unit_mismatch"},
        {"key": "step:1:A", "occurrence": 1, "job_id": "J2", "execution_id": "p3", "reason": "missing_item"},
        *[{"key": "step:9:Z", "occurrence": 1, "job_id": j, "execution_id": p, "reason": "missing_item"}
          for j, p in (("J1", "p1"), ("J1", "p2"), ("J2", "p3"))]]
    assert got.errors == [{"key": "step:9:Z", "occurrence": 1, "reason": "no_valid_samples"}]
    assert got.warnings == ["low_sample_count:process#1", "low_sample_count:step:1:A#1", "zero_stddev:step:1:A#1"]


def test_range_modes_and_their_rejections():
    m, s, lo, hi = Decimal(100), Decimal(50), Decimal(60), Decimal(140)
    assert allowed_range({"mode": "min_max"}, m, s, lo, hi, duration=True) == (60, 140)
    assert allowed_range({"mode": "mean_3sigma"}, m, s, lo, hi, duration=True) == (0, 250)  # 수행 시간 하한 0
    assert allowed_range({"mode": "mean_3sigma"}, m, s, lo, hi, duration=False) == (-50, 250)
    assert allowed_range({"mode": "percent", "percent": 10}, Decimal(-200), s, lo, hi, duration=False) == (-220, -180)
    assert allowed_range({"mode": "percent", "percent": 50}, m, s, lo, hi, duration=True) == (50, 150)
    for bad in (0, 50.0001):
        assert allowed_range({"mode": "percent", "percent": bad}, m, s, lo, hi, duration=True) == "invalid_percent"
    assert allowed_range({"mode": "percent", "percent": 5}, Decimal(0), s, lo, hi, duration=False) == "zero_mean"
    for lower, upper in ((5, 5), (6, 5)):
        assert allowed_range({"mode": "manual", "lower": lower, "upper": upper}, m, s, lo, hi, duration=False) == "invalid_manual_range"
    assert allowed_range({"mode": "manual", "lower": -10, "upper": -5}, m, s, lo, hi, duration=True) == "invalid_manual_range"
    assert allowed_range({"mode": "manual", "lower": 1.5, "upper": 2}, m, s, lo, hi, duration=False) == (Decimal("1.5"), 2)


def test_compare_flags_duration_over_percent_and_parameter_out_of_range():
    item = {"key": "process", "occurrence": 1, "kind": "duration", "unit": "ms", "mean": 100.0, "stddev": 2.0,
            "lower": 90.0, "upper": 110.0}
    flat = {**item, "key": "step:1:A", "stddev": 0.0}
    param = {**item, "key": "temp", "kind": "parameter", "unit": "C", "lower": 98.0, "upper": 102.0}
    rows = {r["key"]: r for r in compare([obs("process", 105), obs("step:1:A", "105.001"), obs("temp", 103, unit="C", kind="parameter")],
                                         [item, flat, param], deviation_percent=5)}
    assert (rows["process"]["candidate"], rows["process"]["percent"], rows["process"]["sigma"]) == (False, 5.0, 2.5)
    assert (rows["step:1:A"]["candidate"], rows["step:1:A"]["sigma"], rows["step:1:A"]["sigma_reason"]) == (True, None, "zero_stddev")
    assert (rows["temp"]["candidate"], rows["temp"]["out_of_range"], rows["temp"]["percent"]) == (True, True, 3.0)  # 파라미터는 5% 아래여도 범위 이탈이 기준
    gone = compare([obs("process", None, reason="end_not_recorded")], [item, flat], deviation_percent=5)
    assert [(r["value"], r["reason"], r["candidate"], r["sigma"]) for r in gone] == [
        (None, "end_not_recorded", False, None), (None, "missing_item", False, None)]
    assert compare([obs("process", 1, unit="s")], [item], deviation_percent=5)[0]["reason"] == "unit_mismatch"


def test_dummy_logs_build_a_per_recipe_baseline_and_compare_deterministically():
    segs, h = dummy_hierarchy("success")
    by_id = {e.event_id: e for s in segs for e in s.events}
    observed = observe(h, by_id)
    procs = [x for x in h.executions if x.execution_type == "process"]
    run = by_id[procs[0].start_event_id]
    scope = {"pm": run.pm, "recipe": run.attrs["recipe"], "process_type": "PROC", "profile_version": run.profile_version}
    same = [x for x in procs if not sample_reasons(x, by_id, scope)]
    assert len(same) == 10  # 더미 성공 세트의 TEST_RCP_03 공정 10개, 나머지 4개는 다른 레시피
    requests = [ItemRequest(o.key, o.occurrence, o.kind, o.unit, {"mode": "mean_3sigma"}) for o in observed[procs[0].execution_id]]
    got = build_items([("J", x.execution_id, observed[x.execution_id]) for x in same], requests)
    assert not got.errors and not got.excluded and len(got.items) == len(requests)
    assert got == build_items([("J", x.execution_id, observed[x.execution_id]) for x in same], requests)
    assert all(i["lower"] >= 0 and i["min"] <= i["mean"] <= i["max"] and len(i["sample_refs"]) == 20 for i in got.items)
    rows = compare(observed[same[0].execution_id], got.items, deviation_percent=5)
    assert all(r["reason"] is None and r["sigma"] is not None for r in rows)


def test_parameter_items_pool_function_runs_in_the_process_window():
    """-186: 공정 Run~End 안·같은 PM의 값만, Function 실행마다 평균 하나. 기준은 모든 실행을 모으고 비교는 실행마다."""
    from analysis.baseline import Reading, parameter_observations, readings

    def r(ts, fn, value, pm="PM1", key="param:submodule2:temp"):
        return Reading(ts, pm, fn, key, "unknown", Decimal(str(value)), f"e{ts}")

    found = sorted([r(10, "f1", 33), r(11, "f1", 35), r(20, "f2", 34), r(25, "f3", 30, pm="PM2"), r(99, "f4", 50)])
    obs = parameter_observations(found, "PM1", 0, 30)  # f3 다른 PM, f4 창 밖
    assert [(o.occurrence, o.value, o.event_ids) for o in obs] == [(1, Decimal(34), ("e10", "e11")), (2, Decimal(34), ("e20",))]

    samples = [("j", "p1", obs), ("j", "p2", parameter_observations([r(5, "g1", 32), r(6, "g2", 36)], "PM1", 0, 30))]
    req = ItemRequest("param:submodule2:temp", 1, "parameter", "unknown", {"mode": "min_max"})
    (item,) = build_items(samples, [req]).items
    assert (item["sample_count"], item["min"], item["max"], item["mean"]) == (2, 32.0, 36.0, 34.0)  # 표본 2개, 값 4개

    now = parameter_observations([r(1, "h1", 34), r(2, "h2", 38)], "PM1", 0, 30)
    rows = compare(now, [item], deviation_percent=5)
    assert [(x["occurrence"], x["value"], x["candidate"]) for x in rows] == [(1, 34.0, False), (2, 38.0, True)]
    assert compare([], [item], deviation_percent=5)[0]["reason"] == "missing_item"

    # Subfunction 줄은 부모 Function, 숫자 아닌 값·시각 없는 줄·Function 밖 줄은 버림, 단위 없으면 unknown
    from analysis.pipeline import Event
    def ev_(n, ts, params, owner="submodule2"):
        return Event(f"x:{n}", "submodule", "PM1", ts, "Submodule5", None, None, "param", None, None, "", {"owner": owner}, params)
    got = readings([ev_(1, "2026-10-06T10:00:00.000", (("temp", 33.5, None),)),
                    ev_(2, "2026-10-06T10:00:01.000", (("temp", "n/a", None),)),
                    ev_(3, None, (("temp", 1.0, None),)),
                    ev_(4, "2026-10-06T10:00:02.000", (("temp", 2.0, "C"),))],
                   {"x:1": "sub:1", "x:2": "sub:1", "x:3": "sub:1", "x:4": "proc:1"},
                   {"sub:1": ("subfunction", "fn:1"), "fn:1": ("function", None), "proc:1": ("process", None)})
    assert [(g.function_id, g.key, g.unit, g.value) for g in got] == [("fn:1", "param:submodule2:temp", "unknown", Decimal("33.5"))]


def test_module_comparison_reference_bands_missing_and_top_items():
    """-83: 그룹 평균을 (key, occurrence)로 맞춤. 중앙값(홀수·짝수)·첫 그룹 기준, 5/10% 경계, 결측·기준 0, top4 동률."""
    from analysis.baseline import module_comparison

    def runs(**values):  # 공정 하나: key=ms
        return [Observation(k.replace("_", ":"), 1, "duration", "ms", None if v is None else Decimal(str(v)), None, ())
                for k, v in values.items()]
    g = [[runs(process=100, step_1_A=10)], [runs(process=105, step_1_A=11)], [runs(process=110), runs(process=110)]]
    cells, top = module_comparison(g, "median")
    by = {(c["group_index"], c["key"]): c for c in cells}
    assert (by[0, "process"]["reference_ms"], by[2, "process"]["sample_count"]) == (105.0, 2)  # 홀수 중앙값
    assert [by[i, "process"]["band"] for i in range(3)] == ["none", "none", "none"]  # ±4.76%
    assert by[2, "step:1:A"] == {"group_index": 2, "key": "step:1:A", "occurrence": 1, "sample_count": 0, "mean_ms": None,
                                 "reference_ms": 10.5, "delta_ms": None, "delta_percent": None, "band": "unavailable",
                                 "reason": "missing_item"}  # 없는 Step을 0으로 채우지 않음, 중앙값은 있는 그룹 둘의 평균(짝수)
    assert by[1, "step:1:A"]["band"] == "none" and abs(by[1, "step:1:A"]["delta_percent"] - 4.7619) < 1e-3

    cells, top = module_comparison([[runs(process=100)], [runs(process=105)], [runs(process=110)], [runs(process=89.9)]], "first")
    assert [c["band"] for c in cells] == ["none", "orange", "red", "red"]  # 0, 5(경계 포함), 10, -10.1
    assert top == [{"key": "process", "occurrence": 1}]

    cells, _ = module_comparison([[runs(process=0)], [runs(process=5)]], "first")
    assert [(c["delta_ms"], c["delta_percent"], c["reason"]) for c in cells] == [(0.0, None, "zero_reference"), (5.0, None, "zero_reference")]
    cells, _ = module_comparison([[runs(step_1_A=1)], [runs(process=5)]], "first")
    assert {c["reason"] for c in cells if c["key"] == "process"} == {"reference_unavailable", "missing_item"}

    many = {f"step_{n}_S": 100 for n in range(1, 7)}
    other = {f"step_{n}_S": v for n, v in zip(range(1, 7), (120, 120, 90, 130, 101, 120))}
    _, top = module_comparison([[runs(**many)], [runs(**other)]], "first")
    assert [t["key"] for t in top] == ["step:4:S", "step:1:S", "step:2:S", "step:6:S"]  # 30, 20, 20, 20 — 동률은 key 순
