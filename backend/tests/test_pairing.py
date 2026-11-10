import json
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import chain
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis.ordering import segments, stream_file
from analysis.pairing import Pair, duration_us, pair_runs
from parsing.catalog import list_files, root_dir
from parsing.engine import parse_file
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json(
    (REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8")
)
CASES = json.loads((REPO / "docs" / "requirements" / "DOMAIN_REVIEW_CASES.json").read_text(encoding="utf-8"))["cases"]
T0 = datetime(2026, 10, 27, 10)


def ev(n, event_type, ms=None, *, function=None, sub=None, attrs=None, scope=None):
    """ms: T0 기준 밀리초. None이면 시각 미상."""
    return SimpleNamespace(
        event_id=f"e{n}", event_type=event_type, pm="PM1", submodule="Submodule10", function=function,
        attrs={**(attrs or {}), **({"subfunction": sub} if sub else {})}, scope=scope,
        ts=None if ms is None else (T0 + timedelta(milliseconds=ms)).isoformat(timespec="microseconds"),
    )


def outcome(pairs):
    return sorted((((p.run and p.run.event_id), (p.end and p.end.event_id), p.status) for p in pairs), key=str)


def cases(kind):
    return [pytest.param(c, id=c["id"]) for c in CASES if c["kind"] == kind]


@pytest.mark.parametrize("case", cases("duplicate"))
def test_reference_duplicate_cases(case):
    types = {("function", "run"): "function_run", ("function", "end"): "function_end",
             ("subfunction", "run"): "subfunction_start", ("subfunction", "end"): "subfunction_end"}
    scope = ("job_id", "source_stream", "parent_execution_id", "module", "level", "name")
    events = []
    for e in case["input"]["events"]:
        events.append(ev(e["id"], types[(e["level"], e["type"])],
                         scope=tuple(e[k] for k in scope) + (e.get("call_id"),)))
    pairs = pair_runs(events, complete=True, key=lambda e: e.scope)
    expected = [(x["run"] and f"e{x['run']}", x["end"] and f"e{x['end']}", x["status"]) for x in case["expected"]]
    assert outcome(pairs) == sorted(expected, key=str)


@pytest.mark.parametrize("case", cases("duration"))
def test_reference_duration_cases(case):
    data = case["input"]
    at = lambda key: data[key] and SimpleNamespace(ts=data[key].replace(" ", "T"))
    us, method, reason = duration_us(Pair(at("start"), at("end"), data["pairing_status"], boundary=at("boundary")))
    value = None if us is None else str(Decimal(us) / 1000)
    assert {"duration_ms": value, "method": method, "null_reason": reason} == case["expected"]


@pytest.mark.parametrize("case", cases("timeout"))
def test_reference_timeout_cases(case):
    data = case["input"]
    # 대상은 Function 안의 Subfunction. 실제 End, 부모 End(상위 경계), 다른 기록 중 하나가 elapsed_ms 시점에 온다
    if data["actual_end"]:
        last = ev(3, "subfunction_end", data["elapsed_ms"], sub="S")
    elif data["boundary_available"]:
        last = ev(3, "function_end", data["elapsed_ms"], function="F")
    else:
        last = ev(3, "info", data["elapsed_ms"])
    events = [ev(1, "function_run", 0, function="F"), ev(2, "subfunction_start", 0, sub="S"), last]
    complete = data["coverage"] == "observed" and data["ingestion_complete"]
    pairs = pair_runs(events, complete=complete, missing_end_minutes=data["threshold_minutes"])
    target = next(p for p in pairs if p.run is not None and p.run.event_id == "e2")
    expected = case["expected"]
    assert (target.status, target.candidate) == (expected["pairing_status"], expected["candidate"])
    if expected.get("null_reason") == "invalid_observation_time":
        assert target.candidate is None


def test_end_closes_latest_open_run_and_leftovers_are_duplicates():
    events = [ev(1, "function_run", 0, function="F"), ev(2, "function_run", 1, function="F"),
              ev(3, "function_end", 2, function="F"), ev(4, "function_run", 3, function="F")]
    assert outcome(pair_runs(events, complete=True)) == [
        ("e1", None, "duplicate_run"), ("e2", "e3", "paired"), ("e4", None, "missing_end")]
    assert outcome(pair_runs(events, complete=False))[-1] == ("e4", None, "range_cut")


def test_subfunction_pairs_inside_the_function_that_opened_it():
    # 겹친 F 두 번에 같은 이름 S가 하나씩. 안쪽 F가 닫히면 안쪽 S만 닫히고 바깥 S는 나중 End와 짝이 된다
    events = [ev(1, "function_run", 0, function="F"), ev(2, "subfunction_start", 1, sub="S"),
              ev(3, "function_run", 2, function="F"), ev(4, "subfunction_start", 3, sub="S"),
              ev(5, "function_end", 5, function="F"), ev(6, "subfunction_end", 6, sub="S"),
              ev(7, "function_end", 7, function="F")]
    pairs = pair_runs(events, complete=True)
    assert outcome(pairs) == [("e1", "e7", "paired"), ("e2", "e6", "paired"), ("e3", "e5", "paired"),
                              ("e4", None, "boundary_only")]
    closed = next(p for p in pairs if p.status == "boundary_only")
    assert closed.boundary.event_id == "e5" and closed.end is None
    assert duration_us(closed) == (2000, "boundary_only", None)
    # 바깥 F에서 연 S의 End가 안쪽 F가 열려 있는 동안 와도 바깥 S와 짝이다
    events = [ev(1, "function_run", 0, function="F"), ev(2, "subfunction_start", 1, sub="S"),
              ev(3, "function_run", 2, function="F"), ev(4, "subfunction_end", 3, sub="S"),
              ev(5, "function_end", 4, function="F"), ev(6, "function_end", 5, function="F")]
    assert outcome(pair_runs(events, complete=True)) == [
        ("e1", "e6", "paired"), ("e2", "e4", "paired"), ("e3", "e5", "paired")]


def test_process_rerun_closes_the_previous_process():
    wafer = {"lot": "L1", "pj": "PJ1", "recipe": "R", "wafer": "L1.A01", "slot": "1"}
    same = [ev(1, "process_run", 0, attrs=wafer), ev(2, "process_run", 1, attrs=wafer),
            ev(3, "process_end", 2), ev(4, "process_end", 3)]
    assert outcome(pair_runs(same, complete=True)) == [
        ("e1", None, "duplicate_run"), ("e2", "e3", "paired"), (None, "e4", "orphan_end")]
    other = [ev(1, "process_run", 0, attrs=wafer), ev(2, "process_run", 1, attrs={**wafer, "slot": "2"}),
             ev(3, "process_end", 2)]
    assert outcome(pair_runs(other, complete=False)) == [("e1", None, "missing_end"), ("e2", "e3", "paired")]
    # POST에는 LOT·웨이퍼가 없어(4차 멘토링) pj·recipe가 같아도 같은 공정인지 모른다
    post = {"pj": "PJ1", "recipe": "ISD"}
    rerun = [ev(1, "process_run", 0, attrs=post), ev(2, "process_run", 1, attrs=post), ev(3, "process_end", 2)]
    assert outcome(pair_runs(rerun, complete=True)) == [("e1", None, "missing_end"), ("e2", "e3", "paired")]


def test_source_order_pairs_even_when_time_goes_back_or_is_unknown():
    reversed_ = pair_runs([ev(1, "function_run", 2000, function="F"), ev(2, "function_end", 1000, function="F")],
                          complete=True)
    assert outcome(reversed_) == [("e1", "e2", "paired")]
    assert duration_us(reversed_[0]) == (None, "unavailable", "negative_duration")
    untimed = pair_runs([ev(1, "function_run", None, function="F"), ev(2, "function_end", 1000, function="F")],
                        complete=True)
    assert duration_us(untimed[0]) == (None, "unavailable", "unknown_time")
    open_untimed = pair_runs([ev(1, "function_run", None, function="F")], complete=True)
    assert (open_untimed[0].status, open_untimed[0].candidate) == ("missing_end", None)


def dummy_events(kind):
    template = str(REPO / "dummy_logs" / f"dummy_logs_{kind}" / "{날짜}")
    types = {t.log_type: t for t in PROFILE.log_types}
    files, events = [], {}
    for date in ("20261006", "20261007"):
        for f in list_files(template, date, PROFILE, "PM1"):
            if f.log_type in (None, "alarm"):
                continue
            files.append(stream_file(f.source_file, f, PROFILE))
            events[f.source_file], _ = parse_file(
                root_dir(template) / f.source_file, source_root="PM1", source_file=f.source_file,
                log_profile=types[f.log_type], profile_version="test", pm="PM1")
    return files, events


def test_dummy_overlapping_function28_pairs_both_runs():
    files, events = dummy_events("success")
    seg = next(s for s in segments(files) if any(f.file_id == "20261006/Submodule10_23.log" for f in s))
    pairs = pair_runs(chain.from_iterable(events[f.file_id] for f in seg), complete=True)
    lines = {(p.run.line_no, p.end and p.end.line_no, p.boundary and p.boundary.line_no, p.status)
             for p in pairs if p.run is not None and p.run.source_file.endswith("Submodule10_23.log")
             and p.run.line_no <= 8}
    # DATA_HANDOFF 3장: 2행 subfunction4는 첫 Run, 4행 subfunction1은 둘째 Run 안. 8행 End가 첫 Run의 것
    assert lines == {(1, 8, None, "paired"), (3, 6, None, "paired"),
                     (2, None, 8, "boundary_only"), (4, None, 6, "boundary_only")}
    assert all(p.end.status == "ABORTED" for p in pairs if p.run is not None and p.run.line_no in (1, 3)
               and p.run.source_file.endswith("Submodule10_23.log"))


@pytest.mark.parametrize("kind", ["success", "error"])
def test_dummy_logs_leave_only_pairs_and_parent_closed_subfunctions(kind):
    files, events = dummy_events(kind)
    counts = Counter()
    for seg in segments(files):
        for p in pair_runs(chain.from_iterable(events[f.file_id] for f in seg), complete=True):
            counts[((p.run or p.end).event_type.value, p.status)] += 1
    assert {status for _, status in counts} == {"paired", "boundary_only"}
    assert {t for t, status in counts if status == "boundary_only"} == {"subfunction_start"}
