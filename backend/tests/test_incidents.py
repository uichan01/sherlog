import sys
from collections import Counter
from pathlib import Path

from analysis.hierarchy import Segment, build_hierarchy
from analysis.incidents import build_incidents
from test_hierarchy import dummy_hierarchy, ev, process, sequence_of

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from domain_review_reference import evaluate  # noqa: E402


def e(n, event_type, ms, *, level=None, status=None, **kw):
    x = ev(n, event_type, ms, **kw)
    x.level, x.status = level, status
    return x


def proc(first, ms, *, status="SUCCESS", **kw):
    out = process(first, ms, **kw)
    for x in out:
        x.level, x.status = None, None
    if out[-1].event_type == "process_result":
        out[-2].status = status
        out[-2].level = out[-1].level = "ERROR" if status == "ABORTED" else "INFO"
    return out


def func(first, ms, *inner, sub="Submodule3", name="F", status="SUCCESS", pm="PM1"):
    """Run(first), inner(first+1부터 이어서 번호를 붙여 넘긴다), End(그다음 번호)."""
    level = "ERROR" if status == "ABORTED" else "INFO"
    end = e(first + len(inner) + 1, "function_end", ms + 100, sub=sub, function=name, status=status, level=level, pm=pm)
    return [e(first, "function_run", ms, sub=sub, function=name, pm=pm), *inner, end]


def alarm(n, kind, ms, alarm_id="0004101", *, pm="PM1", log_type="alarm", sub=None):
    return e(n, f"alarm_{kind}", ms, attrs={"alarm_id": alarm_id}, pm=pm, log_type=log_type, sub=sub,
             level="WARN" if kind == "act" else "INFO")


def build(*segs, observed=True, complete=True):
    segs = [Segment(s, complete) for s in segs]
    return build_incidents(segs, build_hierarchy(segs), rules_version="rules-demo-v1", alarm_observed=observed)


def rules(incidents):
    return Counter(i.metrics["rule_id"] for i in incidents)


def items(incident):
    return {m["metric_key"]: (m["value"], m["null_reason"]) for m in incident.metrics["items"]}


def test_aborted_process_takes_the_aborted_function_its_step_waited_for():
    p = proc(1, 0, steps=(1,), status="ABORTED")  # Run 0 · Step 100 · End 300 · 결과 350
    called = func(10, 110, e(11, "error", 120, sub="Submodule3", level="ERROR", message="ERROR : Gas flow"),
                  status="ABORTED")  # Step 안에서 Run, 공정 End 전에 End ABORTED
    outside = func(20, 500, sub="Submodule3", name="G", status="ABORTED")  # 공정 밖
    recovered = func(30, 130, e(31, "error", 140, sub="Submodule4", level="ERROR", message="ERROR : Timeout"),
                     sub="Submodule4", name="R")  # 같은 Step에서 오류 뒤 SUCCESS로 끝난 함수
    got = build(p, called + outside, recovered, sequence_of(p, called + outside, recovered))
    assert rules(got) == {"process_aborted": 1, "function_aborted": 1, "error": 1}
    aborted = next(i for i in got if i.metrics["rule_id"] == "process_aborted")
    assert aborted.metrics["linked_execution_ids"] == ["function:submodule:10"]
    assert dict(aborted.evidence)["submodule:11"] == "related"  # 함수 안 ERROR가 공정 사건 근거로
    assert "submodule:31" not in dict(aborted.evidence)  # 정상 종료한 함수의 오류는 중단 근거에 섞지 않는다
    assert items(aborted)["error.count"] == (1, None)  # 자손 줄을 두 번 세지 않는다
    apart = next(i for i in got if i.metrics["rule_id"] == "function_aborted")
    assert (apart.execution_id, apart.scope[2]) == ("function:submodule:20", 2)  # 공정 밖은 반복 묶음 대상(tier 2)
    timeout = next(i for i in got if i.metrics["rule_id"] == "error")
    assert (timeout.execution_id, timeout.scope[2]) == ("function:submodule:30", 1)  # 공정 안의 따로 남는 오류
    # 정상 공정의 Step 아래 Function 중단은 따로 남지만 공정 사건(tier 1)이다
    ok = proc(1, 0, steps=(1,))
    inside = func(10, 110, status="ABORTED")
    got = build(ok, inside, sequence_of(ok, inside))
    assert [(i.metrics["rule_id"], i.execution_id, i.scope[2]) for i in got] == [
        ("function_aborted", "function:submodule:10", 1)]


def test_aborted_process_takes_the_called_function_and_keeps_other_aborts_apart():
    error = e(9, "error", 150, level="ERROR", attrs={"step_no": "1", "target_submodule": "Submodule3", "target_function": "F"})
    p = proc(1, 0, steps=(1,), status="ABORTED")
    p.insert(2, error)
    called = func(10, 110, e(11, "info", 115, sub="Submodule3", level="WARN", message="WARNING : delay"),
                  e(12, "error", 120, sub="Submodule3", level="ERROR", message="ERROR : Sensor Read Error"),
                  alarm(13, "act", 125, log_type="submodule", sub="Submodule3"), status="ABORTED")
    other = func(20, 130, status="ABORTED", sub="Submodule4", name="G")  # 이름이 적히지 않은 Function: 시각만 겹친다
    got = build(p, called, other)
    assert rules(got) == {"process_aborted": 1, "function_aborted": 1, "alarm": 1}
    whole = next(i for i in got if i.metrics["rule_id"] == "process_aborted")
    assert whole.execution_id == "process:submodule:1" and whole.candidate_type == "error"
    assert whole.metrics["linked_execution_ids"] == ["function:submodule:10"]
    roles = dict(whole.evidence)
    assert roles["submodule:3"] == "trigger"  # 공정 End ABORTED가 기준점
    assert {roles[f"submodule:{n}"] for n in (4, 9, 12, 13, 14)} == {"related"}
    assert whole.metrics["alarm_links"] == [{"incident_id": "alarm:submodule:13", "link": "attributed"}]
    assert roles["submodule:11"] == "preceding" and roles["submodule:10"] == "boundary"
    assert items(whole)["error.count"] == (2, None) and items(whole)["execution.duration"] == (300.0, None)
    assert next(i for i in got if i.metrics["rule_id"] == "function_aborted").execution_id == "function:submodule:20"


def test_monitor_function_stopped_without_an_error_is_not_an_abort_candidate():
    # -567 멘토 11-12: 온도·파워 감시 함수는 감시가 끝나면 ABORTED로 끝나는 것이 보통이다(FUNC_MON_*, MON_CNTRL).
    # 오류 줄이 없으면 후보가 아니고, 오류 줄이 있거나 이름이 감시 함수가 아니면 지금처럼 후보다.
    p = proc(1, 0)                                                         # 공정은 SUCCESS
    quiet = func(10, 110, status="ABORTED", sub="FUNC_MON_GAS10", name="MON_FLOW")
    named = func(20, 120, status="ABORTED", sub="FUNC_MON_TVP", name="PRESSURE")     # 이름은 Submodule에만
    failed = func(30, 130, e(31, "error", 135, sub="FUNC_MON_PIN", level="ERROR", message="ERROR : WaitSeconds Error"),
                  status="ABORTED", sub="FUNC_MON_PIN", name="MON_CNTRL")
    plain = func(40, 140, status="ABORTED", sub="Submodule10", name="FUNCTION29")      # 합성 로그 이름
    lookalike = func(50, 150, status="ABORTED", sub="COMMON_IO", name="MONTH_END")     # MON 토큰이 아님
    got = build(p, quiet, named, failed, plain, lookalike)
    aborted = sorted(i.execution_id for i in got if i.metrics["rule_id"] == "function_aborted")
    assert aborted == ["function:submodule:30", "function:submodule:40", "function:submodule:50"]


def test_errors_group_by_execution_and_template_and_warnings_only_precede():
    warn = e(2, "info", 105, sub="Submodule3", level="WARN", message="WARNING : slow")
    inner = [warn, e(3, "error", 110, sub="Submodule3", level="ERROR", message="ERROR : Timeout (100ms)"),
             e(4, "error", 120, sub="Submodule3", level="ERROR", message="ERROR : Timeout (250ms)"),
             e(5, "error", 130, sub="Submodule3", level="ERROR", message="ERROR : Vacuum Error"),
             e(6, "info", 140, sub="Submodule3", level="WARN", message="WARNING : after")]
    again = func(20, 300, e(21, "error", 310, sub="Submodule3", level="ERROR", message="ERROR : Timeout (90ms)"))
    loose = [e(30, "error", 500, sub="Submodule3", level="ERROR", message="ERROR : Timeout (1ms)", log_type="x"),
             e(31, "error", 510, sub="Submodule3", level="ERROR", message="ERROR : Timeout (1ms)", log_type="x")]
    lone_warn = func(40, 600, e(41, "info", 610, sub="Submodule3", level="WARN", message="WARNING : alone"))
    got = build(func(1, 100, *inner) + again, loose, lone_warn)
    by_trigger = {next(i for i, r in x.evidence if r == "trigger"): x for x in got}
    assert set(by_trigger) == {"submodule:3", "submodule:5", "submodule:21", "x:30", "x:31"}  # 혼자 있는 WARNING은 후보가 아니다
    timeout = by_trigger["submodule:3"]
    assert dict(timeout.evidence) == {"submodule:3": "trigger", "submodule:4": "related", "submodule:2": "preceding",
                                      "submodule:1": "boundary", "submodule:7": "boundary"}
    assert items(timeout)["error.count"] == (2, None)
    assert by_trigger["x:30"].execution_id is None and items(by_trigger["x:30"]) == {"error.count": (1, None)}


def test_alarm_episode_runs_from_act_to_clear_and_restarts_after_recovery():
    scams = [alarm(1, "act", 0), alarm(2, "act", 1_000), alarm(3, "rcv", 1_500), alarm(4, "clr", 2_000),
             alarm(5, "act", 3_000),  # 복구 뒤 재발
             alarm(6, "act", 3_000, pm="PM2"),  # 다른 PM의 동시 알람
             alarm(7, "act", 4_000, "0009999")]  # 끝까지 CLR 없음
    module = func(10, 0, alarm(11, "act", 0, "4101", log_type="submodule", sub="Submodule3"), sub="Submodule3")
    got = {i.incident_id: i for i in build(scams, module)}
    first = got["alarm:alarm:1"]
    assert first.execution_id == "function:submodule:10" and first.candidate_type == "alarm"
    # 모듈 로그 `[4101]`과 SCAMS `[0004101]` 같은 시각은 같은 발생: 둘 다 근거, 한 번 센다
    assert dict(first.evidence) == {"alarm:1": "trigger", "submodule:11": "related", "alarm:2": "related",
                                    "alarm:3": "related", "alarm:4": "boundary"}
    assert items(first) == {"alarm.act_count": (2, None), "alarm.active_duration": (2000.0, None)}
    again = got["alarm:alarm:5"]
    assert [m["occurrence"] for m in again.metrics["items"]] == [2, 2]
    assert items(again)["alarm.active_duration"] == (None, "not_cleared")
    assert {"alarm:alarm:6", "alarm:alarm:7"} <= set(got) and len(got) == 4


def test_alarm_in_another_execution_is_a_new_episode_even_before_clear():
    a = func(1, 0, alarm(2, "act", 10, log_type="submodule", sub="Submodule3"), sub="Submodule3")
    b = func(10, 200, alarm(11, "act", 210, log_type="submodule", sub="Submodule3"), sub="Submodule3")
    assert sorted(i.execution_id for i in build(a + b)) == ["function:submodule:1", "function:submodule:10"]


def test_alarms_in_an_abort_window_are_time_only_and_unobserved_alarms_are_not_zero():
    p = proc(1, 0, steps=(1,), status="ABORTED")  # 0 ~ 300ms
    inside, later = alarm(20, "act", 100), alarm(21, "act", 900, "0000002")
    other_pm = alarm(22, "act", 100, "0000003", pm="PM2")
    got = {i.metrics["rule_id"]: i for i in build(p, [inside, later, other_pm])}["process_aborted"]
    assert got.metrics["alarm_links"] == [{"incident_id": "alarm:alarm:20", "link": "time_only"}]
    assert dict(got.evidence)["alarm:20"] == "related" and items(got)["alarm.window_count"] == (1, None)
    quiet = {i.metrics["rule_id"]: i for i in build(proc(1, 0, steps=(1,), status="ABORTED"))}["process_aborted"]
    assert items(quiet)["alarm.window_count"] == (0, None)  # 알람 로그를 읽었는데 없음: 관측된 0
    blind = build(proc(1, 0, steps=(1,), status="ABORTED"), observed=False)[0]
    assert items(blind)["alarm.window_count"] == (None, "alarm_not_observed")


def test_structure_candidates_follow_pairing_and_skip_observation_cuts():
    open_f = [e(1, "function_run", 0, sub="Submodule3", function="F"), e(2, "info", 50, sub="Submodule3")]
    later = func(10, 15 * 60_000, name="G")  # 같은 흐름의 다음 기록은 15분 뒤 다른 함수
    got = build(open_f + later)
    assert rules(got) == {"missing_end": 1}
    (x,) = got
    assert x.metrics["observation"] == "END_NOT_RECORDED" and x.metrics["missing_end_candidate"] is True
    assert dict(x.evidence) == {"submodule:1": "trigger", "submodule:2": "boundary"}  # 마지막 귀속 기록
    assert items(x)["execution.silence"] == (15 * 60_000 + 100 - 50.0, None)
    assert build(open_f, complete=False) == []  # range_cut은 관측 한계라 후보가 아니다
    assert rules(build(proc(1, 0, steps=(1,))[:-2])) == {"missing_end": 1}  # 공정만. 같이 열린 Step은 세지 않는다
    orphan = [e(1, "function_end", 0, sub="Submodule3", function="F", status="SUCCESS", level="INFO")]
    assert rules(build(orphan)) == {"orphan_end": 1}


def test_process_end_before_the_days_first_run_is_an_observation_cut_not_a_candidate():
    end_of = lambda first, ms: next(x for x in proc(first, ms, steps=(1,)) if x.event_type == "process_end")
    carried = end_of(1, 0)  # 전날 시작한 공정의 End가 그날 첫 공정 기록
    assert rules(build([carried] + proc(20, 60_000, steps=(1,)))) == {}
    stray = end_of(40, 120_000)  # 같은 날 앞 공정이 이미 짝을 맞춘 뒤 Run 없이 나온 End는 그대로 후보
    assert rules(build(proc(20, 60_000, steps=(1,)) + [stray])) == {"orphan_end": 1}


def test_subfunction_without_end_is_a_candidate_only_under_a_successful_function():
    sub = e(2, "subfunction_start", 10, sub="Submodule3", attrs={"subfunction": "s1"})
    assert rules(build(func(1, 0, sub))) == {"subfunction_end_missing": 1}
    assert rules(build(func(1, 0, sub, status="ABORTED"))) == {"function_aborted": 1}


def post(n, ms):
    out = proc(n, ms, kind="POST", attrs={"pj": "PJ1", "recipe": "ISD"}, sub="FUNC_FNC_POST")
    for x in out:
        x.event_id = x.event_id.replace("submodule", "post")
    return out


def test_post_missing_needs_observed_posts_and_a_next_proc():
    a, b, c, d = proc(1, 0), proc(20, 10_000), proc(40, 20_000, status="ABORTED"), proc(70, 30_000)
    got = build(a + b + c + d, post(60, 5_000))  # a 뒤 POST 있음, b 뒤 POST 없이 c, 중단된 c 뒤 POST 없이 d
    missing = [i for i in got if i.metrics["rule_id"] == "post_missing"]
    assert [(i.execution_id, dict(i.evidence)) for i in missing] == [
        ("process:submodule:20", {"submodule:23": "trigger", "submodule:40": "boundary"})]
    assert items(missing[0]) == {"post.count": (0, None)}
    assert "post_missing" not in rules(build(a + b + c + d))  # POST를 하나도 관측하지 못한 PM은 판단하지 않는다


def test_every_incident_has_evidence_valid_metrics_and_is_deterministic():
    for kind in ("success", "error"):
        segs, h = dummy_hierarchy(kind)
        got = build_incidents(segs, h, rules_version="rules-demo-v1", alarm_observed=False)
        assert got == build_incidents(segs, h, rules_version="rules-demo-v1", alarm_observed=False)
        assert len({i.incident_id for i in got}) == len(got)
        events = {x.event_id for s in segs for x in s.events}
        for i in got:
            assert [r for _, r in i.evidence].count("trigger") == 1
            assert {eid for eid, _ in i.evidence} <= events and i.metrics["rules_version"] == "rules-demo-v1"
            assert all(evaluate("metric", m) == {"valid": True} for m in i.metrics["items"])
            assert i.metrics.get("classification") is None  # 최종 4분류는 AI가 한다
        # 멘토 더미: 오류 세트는 공정 중단 3건, 두 세트 모두 함수 ABORTED와 함수 안 알람. 따로 남는 ERROR는 없다.
        # -337: 18:37 중단 공정의 Step이 부른 FUNCTION34 중단은 공정 사건에 합쳐져 Function 중단이 하나 줄었다
        expected = {"error": {"process_aborted": 3, "function_aborted": 79, "alarm": 10},
                    "success": {"function_aborted": 77, "alarm": 9}}
        assert rules(got) == expected[kind]


def analyze_run(run):
    """생성기 Run 하나를 DB 없이 메모리에서 바로 분석한다: (event_id → 이벤트, 계층, 사건)."""
    from itertools import chain

    from analysis.ordering import segments, stream_file
    from parsing.engine import parse_file
    from test_generator_labels import PROFILE, run_files

    types = {t.log_type: t for t in PROFILE.log_types}
    files, parsed = [], {}
    for path, log_file, pm in run_files(run):
        file_id = f"{log_file.source_root}/{log_file.source_file}"
        files.append(stream_file(file_id, log_file, PROFILE))
        parsed[file_id], _ = parse_file(path, source_root=log_file.source_root, source_file=log_file.source_file,
                                        log_profile=types[log_file.log_type], profile_version="t", pm=pm)
    segs = [Segment(list(chain.from_iterable(parsed[f.file_id] for f in s)), True) for s in segments(files)]
    hierarchy = build_hierarchy(segs)
    events = {x.event_id: x for s in segs for x in s.events}
    return events, hierarchy, build_incidents(segs, hierarchy, rules_version="r", alarm_observed=True)


def test_generator_scenarios_match_ground_truth(tmp_path):
    """생성기 정답과 대조: 중단 공정에 이어진 Function = investigation_targets, 따로 남은 ERROR = 복구 오류 수."""
    import json

    from test_generator_labels import generate

    for scenario in ("S1", "S2", "S5", "RS1"):
        run = generate(scenario, 1, 42, tmp_path, 0.15, 0.05)[0]
        events, _, got = analyze_run(run)
        truth = json.loads((run / "ground_truth.json").read_text(encoding="utf-8"))
        (aborted,) = [i for i in got if i.metrics["rule_id"] == "process_aborted"]
        if scenario == "RS1":  # 직접 오류 없이 다른 모듈 알람 하나: 시각만 겹친 관련 알람으로만 남는다
            (link,) = aborted.metrics["alarm_links"]
            assert link["link"] == "time_only" and "VALUE_INTERLOCK" in link["incident_id"]
            continue
        (linked,) = aborted.metrics["linked_execution_ids"]
        run_line = events[linked.split(":", 1)[1]]
        (target,) = truth["investigation_targets"]
        assert (run_line.submodule, run_line.function) == (target["submodule"], target["function"]), scenario
        assert rules(got)["error"] == len(truth["recovered_error_ids"]), scenario


def test_repeats_outside_processes_group_and_every_incident_gets_a_selection():
    """-181: 같은 Function 중단은 하나로(첫 발생이 기준, 근거·발생 목록은 상한까지), 공정 사건·알람은 그대로."""
    from analysis.incidents import KEEP_EVIDENCE, KEEP_OCCURRENCES, group_repeats

    count = KEEP_OCCURRENCES + 2
    repeats = [func(100 + 10 * n, 1000 + 200 * n, status="ABORTED", sub="Submodule4", name="G") for n in range(count)]
    once = func(2000, 900, status="ABORTED", sub="Submodule5", name="H")
    alarms = [alarm(3000, "act", 50), alarm(3001, "clr", 60), alarm(3002, "act", 70)]  # 같은 ID의 두 구간
    raw = build(proc(1, 0, steps=(1,), status="ABORTED"), *repeats, once, alarms)
    assert rules(raw) == {"process_aborted": 1, "function_aborted": count + 1, "alarm": 2}

    got = {i.incident_id: i for i in group_repeats(raw)}
    assert rules(got.values()) == {"process_aborted": 1, "function_aborted": 2, "alarm": 2}
    g = got["function_aborted:submodule:101"]  # 첫 발생(가장 이른 End)
    repeat = g.metrics["repeat"]
    assert (repeat["count"], len(repeat["occurrences"]), repeat["truncated"]) == (count, KEEP_OCCURRENCES, True)
    assert repeat["occurrences"][1] == {"incident_id": "function_aborted:submodule:111",
                                        "execution_id": "function:submodule:110", "ts": repeat["occurrences"][1]["ts"]}
    assert items(g)["repeat.count"] == (count, None)
    roles = dict(g.evidence)
    assert [e for e, role in g.evidence if role == "trigger"] == ["submodule:101"]
    assert roles["submodule:111"] == "related" and f"submodule:{100 + 10 * KEEP_EVIDENCE + 1}" not in roles

    selection = {i.metrics["rule_id"] if i.metrics["rule_id"] != "function_aborted" else i.incident_id:
                 i.metrics["selection"] for i in got.values()}
    assert selection["process_aborted"] == {"tier": 1, "repeat_count": 1, "rank": 1}
    assert selection["function_aborted:submodule:2001"]["tier"] == 2  # 한 번뿐인 H가 52번 난 G보다 앞
    assert selection["function_aborted:submodule:2001"]["rank"] < selection["function_aborted:submodule:101"]["rank"]
    assert sorted(i.metrics["selection"]["rank"] for i in got.values()) == list(range(1, len(got) + 1))
    assert group_repeats(raw) == group_repeats(raw)  # 결정적
