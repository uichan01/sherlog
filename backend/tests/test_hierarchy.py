from collections import Counter, defaultdict
from datetime import datetime, timedelta
from itertools import chain
from types import SimpleNamespace

from analysis.hierarchy import Segment, build_hierarchy
from analysis.ordering import segments
from test_pairing import dummy_events

T0 = datetime(2026, 10, 27, 10)
WAFER = {"lot": "L1", "pj": "L1_PJ1", "recipe": "R1", "wafer": "L1.A01", "slot": "01"}


def ev(n, event_type, ms=None, *, sub="FUNC_FNC_PROC", function=None, attrs=None, kind="PROC", pm="PM1",
       log_type="submodule", message=None):
    """ms: T0 기준 밀리초. None이면 시각 미상. 공정 줄은 FUNC_FNC_PROC, 함수 줄은 sub를 바꿔 쓴다."""
    return SimpleNamespace(
        event_id=f"{log_type}:{n}", event_type=event_type, pm=pm, submodule=sub, function=function,
        attrs=attrs or {}, log_type=log_type, message=message or f"m{n}",
        process_type=kind if event_type.startswith(("process", "step")) else None,
        ts=None if ms is None else (T0 + timedelta(milliseconds=ms)).isoformat(timespec="microseconds"),
    )


def process(first, ms, *, kind="PROC", steps=(1, 2), end=True, attrs=WAFER, pm="PM1", sub="FUNC_FNC_PROC"):
    """Run → Step들 → (End → 결과). 줄 번호는 first부터 이어진다."""
    out = [ev(first, "process_run", ms, attrs=attrs, kind=kind, pm=pm, sub=sub)]
    for k, no in enumerate(steps, 1):
        out.append(ev(first + k, "step_run", ms + 100 * k, attrs={"step_no": str(no), "step_name": f"S{no}"},
                      kind=kind, pm=pm, sub=sub))
    if end:
        n = first + len(steps) + 1
        out += [ev(n, "process_end", ms + 100 * n, kind=kind, pm=pm, sub=sub),
                ev(n + 1, "process_result", ms + 100 * n + 50, kind=kind, pm=pm, sub=sub)]
    return out


def by_id(h):
    return {x.execution_id: x for x in h.executions}


def test_steps_are_closed_by_the_next_step_or_the_process_end():
    events = process(1, 0, steps=(1, 2, 2))
    h = build_hierarchy([Segment(events, True)])
    x = by_id(h)
    steps = [s for s in h.executions if s.execution_type == "step"]
    assert [(s.step_no, s.ordinal, s.pairing_status, s.end_event_id) for s in steps] == [
        (1, 1, "boundary_only", None), (2, 2, "boundary_only", None), (2, 3, "boundary_only", None)]
    assert [s.metrics["boundary_event_id"] for s in steps] == ["submodule:3", "submodule:4", "submodule:5"]
    assert {s.parent_execution_id for s in steps} == {"process:submodule:1"}
    proc = x["process:submodule:1"]
    assert (proc.pairing_status, proc.end_event_id, proc.parent_execution_id) == ("paired", "submodule:5", None)
    # Step 경계 줄은 다음 Step·공정 것이고, End 뒤 결과 줄도 공정 것이다
    assert h.attribution == {"submodule:1": "process:submodule:1", "submodule:2": "step:submodule:2",
                             "submodule:3": "step:submodule:3", "submodule:4": "step:submodule:4",
                             "submodule:5": "process:submodule:1", "submodule:6": "process:submodule:1"}


def test_a_note_after_the_steps_closes_the_last_step():
    events = process(1, 0, steps=(1,), end=False) + [ev(3, "process_note", 300), ev(4, "process_end", 400)]
    step = by_id(build_hierarchy([Segment(events, True)]))["step:submodule:2"]
    assert (step.pairing_status, step.metrics["boundary_event_id"]) == ("boundary_only", "submodule:3")


def test_open_process_leaves_its_last_step_open_and_cut_stays_cut():
    events = process(1, 0, steps=(1, 2), end=False)
    for complete, status in ((True, "missing_end"), (False, "range_cut")):
        x = by_id(build_hierarchy([Segment(events, complete)]))
        assert x["process:submodule:1"].pairing_status == status
        assert (x["step:submodule:3"].pairing_status, x["step:submodule:3"].end_event_id) == (status, None)
        assert x["step:submodule:2"].pairing_status == "boundary_only"


def sequence_of(*groups):
    """원본 줄을 시각순으로 옮긴 sequence 사본. pm·ts·message가 같아 원본과 1:1 duplicate가 된다."""
    lines = sorted((e for g in groups for e in g), key=lambda e: e.ts)
    return [SimpleNamespace(**{**vars(e), "event_id": f"sequence:{k}", "log_type": "sequence"})
            for k, e in enumerate(lines, 1)]


def test_sequence_order_puts_only_awaited_functions_under_their_step():
    proc = process(1, 0, steps=(1, 2))  # Run 0 · Step1 100 · Step2 200 · End 400 · 결과 450
    funcs = [ev(10, "function_run", 110, sub="Submodule3", function="F"),
             ev(11, "function_run", 120, sub="Submodule3", function="G"),
             ev(12, "function_end", 150, sub="Submodule3", function="F"),
             ev(13, "function_run", 210, sub="Submodule3", function="K"),
             ev(14, "function_end", 250, sub="Submodule3", function="G"),   # 다음 Step 뒤에 끝남
             ev(15, "function_end", 420, sub="Submodule3", function="K"),   # 공정 End 뒤(중단 공정 모양)
             ev(16, "function_run", 500, sub="Submodule3", function="H"),   # 공정 밖
             ev(17, "function_end", 510, sub="Submodule3", function="H")]
    seq = sequence_of(proc, funcs)
    h = build_hierarchy([Segment(funcs, True), Segment(proc, True), Segment(seq, True)])
    x = by_id(h)
    assert {name: x[f"function:submodule:{n}"].parent_execution_id for name, n in
            (("F", 10), ("G", 11), ("K", 13), ("H", 16))} == {
        "F": "step:submodule:2", "G": None, "K": "step:submodule:3", "H": None}
    assert x["function:submodule:10"].metrics == {  # Step 줄·Run·End의 sequence 사본이 근거
        "parent_method": "sequence_order", "parent_evidence_event_ids": ["sequence:2", "sequence:3", "sequence:5"]}
    order = [r.execution_id for r in h.executions]  # 저장은 부모 먼저(FK)
    assert order.index("step:submodule:2") < order.index("function:submodule:10")
    _assert_tree(h)
    # sequence가 없으면 근거가 없어 잇지 않는다
    bare = build_hierarchy([Segment(funcs, True), Segment(proc, True)])
    assert {r.parent_execution_id for r in bare.executions if r.execution_type == "function"} == {None}


def test_sequence_order_keeps_a_function_without_end_in_the_last_open_step():
    proc = process(1, 0, steps=(1,), end=False)
    open_run = [ev(10, "function_run", 150, sub="Submodule3", function="M")]
    h = build_hierarchy([Segment(proc, True), Segment(open_run, True), Segment(sequence_of(proc, open_run), True)])
    assert by_id(h)["function:submodule:10"].parent_execution_id == "step:submodule:2"
    later = proc + [ev(3, "step_run", 300, attrs={"step_no": "2", "step_name": "S2"})]
    h = build_hierarchy([Segment(later, True), Segment(open_run, True), Segment(sequence_of(later, open_run), True)])
    assert by_id(h)["function:submodule:10"].parent_execution_id is None  # 다음 Step이 기다리지 않고 시작했다


def test_functions_without_a_sequence_copy_have_no_process_parent_and_subfunctions_keep_theirs():
    proc = process(1, 0, steps=(1,))
    func = [ev(10, "function_run", 150, sub="Submodule3", function="F"),
            ev(11, "subfunction_start", 160, sub="Submodule3", attrs={"subfunction": "s1"}),
            ev(12, "error", 170, sub="Submodule3"),
            ev(13, "function_end", 180, sub="Submodule3", function="F")]
    h = build_hierarchy([Segment(proc, True), Segment(func, True)])
    x = by_id(h)
    assert x["function:submodule:10"].parent_execution_id is None
    assert x["subfunction:submodule:11"].parent_execution_id == "function:submodule:10"
    assert x["subfunction:submodule:11"].pairing_status == "boundary_only"
    assert h.attribution["submodule:12"] == "subfunction:submodule:11"
    _assert_tree(h)


def test_error_line_naming_a_function_links_the_only_run_inside_that_step():
    error = ev(3, "error", 150, attrs={"step_no": "1", "target_submodule": "Submodule3", "target_function": "F"})
    proc = [*process(1, 0, steps=(1,), end=False), error, ev(4, "process_end", 400), ev(5, "process_result", 450)]
    one = [ev(10, "function_run", 120, sub="Submodule3", function="F"),
           ev(11, "function_end", 130, sub="Submodule3", function="F")]
    h = build_hierarchy([Segment(proc, True), Segment(one, True)])
    assert [(l.from_event_id, l.to_event_id, l.link_type, l.certainty) for l in h.links] == [
        ("submodule:3", "submodule:10", "call", "confirmed")]
    two = one + [ev(12, "function_run", 140, sub="Submodule3", function="F"),
                 ev(13, "function_end", 145, sub="Submodule3", function="F")]
    assert build_hierarchy([Segment(proc, True), Segment(two, True)]).links == []  # 후보가 둘이면 잇지 않는다
    outside = [ev(10, "function_run", 500, sub="Submodule3", function="F")]
    assert build_hierarchy([Segment(proc, True), Segment(outside, True)]).links == []  # Step 밖


def test_sequence_copy_links_one_to_one_and_takes_the_same_execution():
    proc = process(1, 0, steps=(1,))
    seq = [ev(1, "process_run", 0, attrs=WAFER, log_type="sequence", message="m1"),
           ev(2, "step_run", 100, log_type="sequence", message="m2")]
    h = build_hierarchy([Segment(proc, True), Segment(seq, True)])
    assert {(l.from_event_id, l.to_event_id, l.link_type) for l in h.links} == {
        ("sequence:1", "submodule:1", "duplicate"), ("sequence:2", "submodule:2", "duplicate")}
    assert h.attribution["sequence:2"] == "step:submodule:2"
    assert not [x for x in h.executions if "sequence" in x.execution_id]  # sequence로 실행을 또 만들지 않는다
    # 같은 pm·ts·message 원본이 둘이면 어느 쪽인지 모른다
    twin = proc + [ev(9, "process_note", 0, message="m1", sub="FUNC_FNC_POST")]
    assert not [l for l in build_hierarchy([Segment(twin, True), Segment(seq[:1], True)]).links
                if l.from_event_id == "sequence:1"]


def test_metadata_is_confirmed_missing_or_conflict_with_its_evidence():
    base = {k: v for k, v in WAFER.items() if k != "recipe"}
    events = process(1, 0, steps=(1,), attrs=base)
    events.insert(1, ev(9, "process_note", 10, attrs={"recipe": "R1"}))
    meta = by_id(build_hierarchy([Segment(events, True)]))["process:submodule:1"].metrics["metadata_refs"]
    assert meta["recipe"] == {"status": "confirmed", "event_ids": ["submodule:9"]}  # Run 줄에 없고 노트에 있음
    assert meta["slot"] == {"status": "confirmed", "event_ids": ["submodule:1"]}
    events.insert(2, ev(8, "process_note", 20, attrs={"recipe": "R2"}))
    meta = by_id(build_hierarchy([Segment(events, True)]))["process:submodule:1"].metrics["metadata_refs"]
    assert meta["recipe"]["status"] == "conflict"
    post = process(1, 0, kind="POST", attrs={"pj": "PJ1", "recipe": "ISD"})
    meta = by_id(build_hierarchy([Segment(post, True)]))["process:submodule:1"].metrics["metadata_refs"]
    assert {k: v["status"] for k, v in meta.items()} == {
        "lot": "missing", "pj": "confirmed", "recipe": "confirmed", "wafer": "missing", "slot": "missing"}


def test_each_proc_is_its_own_wafer_run_and_post_is_never_paired_with_it():
    procs = process(1, 0) + process(20, 10_000, end=False)
    post = process(40, 5_000, kind="POST", attrs={"pj": "PJ1", "recipe": "ISD"}, sub="FUNC_FNC_POST")
    x = by_id(build_hierarchy([Segment(procs, True), Segment(post, True)]))
    # 바로 뒤에 POST 하나가 와도 묶지 않는다(DATA 4.4 10-30). End 없는 PROC도 웨이퍼 한 장이다
    assert {k: (v.wafer_run_id, v.metrics.get("expected_process_types")) for k, v in x.items()
            if v.execution_type == "process"} == {
        "process:submodule:1": ("wafer_run:process:submodule:1", ["PROC"]),
        "process:submodule:20": ("wafer_run:process:submodule:20", ["PROC"]),
        "process:submodule:40": (None, None)}
    assert all(v.wafer_run_id is None for v in x.values() if v.execution_type != "process")


def test_ten_minutes_count_from_the_last_record_of_the_open_run():
    minute = 60_000
    # F는 End 없이 열려 있다. 다른 함수 G가 같은 흐름에서 관측 끝을 12분으로 민다. Run에서는 12분, 마지막 기록에서는 9분
    quiet = [ev(1, "function_run", 0, sub="Submodule3", function="F"),
             ev(2, "subfunction_start", 2 * minute, sub="Submodule3", attrs={"subfunction": "s"}),
             ev(3, "subfunction_end", 3 * minute, sub="Submodule3", attrs={"subfunction": "s"}),
             ev(4, "function_run", 11 * minute, sub="Submodule3", function="G"),
             ev(5, "function_end", 12 * minute, sub="Submodule3", function="G")]
    f = by_id(build_hierarchy([Segment(quiet, True)]))["function:submodule:1"]
    assert f.pairing_status == "missing_end"
    assert (f.metrics["last_record_event_id"], f.metrics["missing_end_candidate"]) == ("submodule:3", False)
    quiet[-2:] = [ev(4, "function_run", 13 * minute, sub="Submodule3", function="G"),
                  ev(5, "function_end", 13 * minute + 1, sub="Submodule3", function="G")]
    assert by_id(build_hierarchy([Segment(quiet, True)]))["function:submodule:1"].metrics[
        "missing_end_candidate"] is True  # 3분 → 13분: 10분 공백
    # 공정이 Step을 계속 찍다 관측 끝 직전까지 기록했으면 Run에서 15분이 지나도 후보가 아니다(D02 Run 기점이면 후보)
    busy = process(1, 0, steps=(1, 2), end=False) + [ev(4, "step_run", 15 * minute, attrs={"step_no": "3"})]
    proc = by_id(build_hierarchy([Segment(busy, True)]))["process:submodule:1"]
    assert (proc.metrics["last_record_event_id"], proc.metrics["missing_end_candidate"]) == ("submodule:4", False)


def test_open_function_does_not_take_lines_after_the_next_function_run():
    events = [ev(1, "function_run", 0, sub="Submodule3", function="F"), ev(2, "info", 10, sub="Submodule3"),
              ev(3, "function_run", 20, sub="Submodule3", function="G"),
              ev(4, "function_end", 30, sub="Submodule3", function="G"), ev(5, "error", 40, sub="Submodule3")]
    h = build_hierarchy([Segment(events, True)])
    assert h.attribution["submodule:2"] == "function:submodule:1"
    assert "submodule:5" not in h.attribution  # 겹쳐 도는 F 것인지 모른다


def test_unknown_last_record_time_leaves_the_candidate_undecided():
    events = [ev(1, "function_run", 0, sub="Submodule3", function="F"),
              ev(2, "info", None, sub="Submodule3"), ev(3, "function_run", 20 * 60_000, sub="Submodule3",
                                                        function="G"),
              ev(4, "function_end", 20 * 60_000 + 1, sub="Submodule3", function="G")]
    f = by_id(build_hierarchy([Segment(events, True)]))["function:submodule:1"]
    assert f.metrics["missing_end_candidate"] is None


def _assert_tree(h):
    x = by_id(h)
    for e in h.executions:
        seen, cur = set(), e
        while cur.parent_execution_id is not None:  # 부모는 같은 결과 안에 있고 순환하지 않는다
            assert cur.execution_id not in seen
            seen.add(cur.execution_id)
            cur = x[cur.parent_execution_id]
    ordinals = defaultdict(list)
    for e in h.executions:
        ordinals[e.parent_execution_id].append(e.ordinal)
    assert all(sorted(o) == list(range(1, len(o) + 1)) for o in ordinals.values())


def dummy_hierarchy(kind):
    files, events = dummy_events(kind)
    segs = [Segment(list(chain.from_iterable(events[f.file_id] for f in s)), True) for s in segments(files)]
    return segs, build_hierarchy(segs)


def test_dummy_logs_build_a_complete_deterministic_tree():
    for kind in ("success", "error"):
        segs, h = dummy_hierarchy(kind)
        assert h == build_hierarchy(segs)  # 다시 돌려도 같다
        _assert_tree(h)
        procs = [x for x in h.executions if x.execution_type == "process"]
        assert len(procs) == 14 and {x.pairing_status for x in procs} == {"paired"}
        assert {v["status"] for p in procs for v in p.metrics["metadata_refs"].values()} == {"confirmed"}
        assert {x.pairing_status for x in h.executions if x.execution_type == "step"} == {"boundary_only"}
        assert all(isinstance(x.step_no, int) for x in h.executions if x.execution_type == "step")
        # 귀속 안 된 줄은 함수 밖의 알람뿐이다. sequence 줄은 원본과 1:1로 이어진다
        loose = Counter(e.event_type.value for s in segs for e in s.events if e.event_id not in h.attribution)
        assert set(loose) <= {"alarm_act", "alarm_clr", "alarm_rcv"}
        sequence = sum(len(s.events) for s in segs if s.events[0].log_type == "sequence")
        assert Counter(l.link_type for l in h.links) == {"duplicate": sequence}
        # -337: 공정 안 Function은 모두 Step 아래(멘토 생성기는 Step마다 함수를 불러 다 끝난 뒤 다음 Step)
        x = by_id(h)
        attached = [f for f in h.executions if f.execution_type == "function" and f.parent_execution_id]
        assert len(attached) == {"success": 282, "error": 264}[kind]
        assert {x[f.parent_execution_id].execution_type for f in attached} == {"step"}
