import json
import os
import re
import shutil
from pathlib import Path

import pytest

from parsing.catalog import list_files, quick_check_files, root_dir
from parsing.models import LogFile
from parsing.profile import ParsingProfile
from parsing.runner import FileJob
from parsing import validator
from parsing.validator import check_profile

REPO = Path(__file__).resolve().parents[2]
PROFILE_PATH = REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json"
PROFILE = ParsingProfile.model_validate_json(PROFILE_PATH.read_text(encoding="utf-8"))
TEMPLATE = str(REPO / "dummy_logs" / "dummy_logs_error" / "{날짜}")
DAY = root_dir(TEMPLATE) / "20261006"
ALARM = REPO / "dummy_logs" / "Alarm log format.txt"
SAMPLE = REPO / "backend" / "parsing" / "examples" / "profile_report.sample.json"
HEAD = b"[2026/10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) "


def day_jobs():
    return [FileJob(root_dir(TEMPLATE) / f.source_file, f, pm="Module1") for f in list_files(TEMPLATE, "20261006", PROFILE, "Module1")]


def alarm_job():
    log_file = LogFile(source_root="alarm", source_file=ALARM.name, date="20261009", log_type="alarm", size=0, mtime=0)
    return FileJob(ALARM, log_file)


def quick_jobs():
    """빠른 확인처럼 종류·파일 이름 묶음마다 대표 파일 하나(BE profile_service와 같은 고르기)."""
    jobs = {job.log_file.source_file: job for job in day_jobs() + [alarm_job()]}
    return [jobs[f.source_file] for f in quick_check_files([job.log_file for job in jobs.values()])]


def submodule_job(path):
    log_file = LogFile(source_root="Module1", source_file=f"20261006/{path.name}", date="20261006", hour=18, log_type="submodule", size=0, mtime=0)
    return FileJob(path, log_file, pm="Module1")


def edited(change):
    data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    change({t["log_type"]: t for t in data["log_types"]})
    return ParsingProfile.model_validate(data)


def report_of(jobs, profile=PROFILE, **kwargs):
    report = check_profile(jobs, profile, **kwargs)
    return report, {t.log_type: t for t in report.log_types}


def rules_of(type_report):
    return {r.rule_id: r for r in type_report.rules}


def test_default_profile_passes_every_dummy_line():
    _, types = report_of(day_jobs() + [alarm_job()])
    for name in ["sequence", "submodule"]:
        t = types[name]
        assert (t.verdict, t.rate, t.passed) == ("all", 1.0, t.total) and t.total > 0
        assert not any(r.review for r in t.rules)
        assert t.event_counts["function_run"] == t.event_counts["function_end"]
        assert t.event_counts["process_run"] == t.event_counts["process_end"]
    assert types["submodule"].info > 0  # recipe·wafer id·... 줄은 info로 따로 센다

    # 알람 형식 파일: 설명 줄은 줄 머리에 안 맞고(빈 줄은 건너뜀), 로그 줄은 모두 통과한다. ACT·CLR 짝은 원문에서 센 것과 같다
    lines = [line for line in ALARM.read_text(encoding="utf-8").splitlines() if line.strip()]
    log = [line for line in lines if re.match(r"\[\d{4}/", line)]
    alarm = types["alarm"]
    assert (alarm.verdict, alarm.passed, alarm.unmatched) == ("partial", len(log), {"header_mismatch": len(lines) - len(log)})
    act = [re.search(r"\[ACT\]\[(\d+)\]", line).group(1) for line in log if "[ACT]" in line]
    clr = [re.search(r"\[CLR\]\[(\d+)\]", line).group(1) for line in log if "[CLR]" in line]
    unpaired = {i: act.count(i) - clr.count(i) for i in set(act + clr)}
    assert alarm.alarm_unpaired == {
        "act_without_clr": sum(n for n in unpaired.values() if n > 0),
        "clr_without_act": sum(-n for n in unpaired.values() if n < 0),
    }


@pytest.mark.parametrize(
    "broken, can_proceed",
    [(None, True), ("sequence", False), ("alarm", True)],  # Alarm만 못 읽으면 경고 후 진행한다(FR-04)
)
def test_quick_check_reads_first_lines_and_gates(broken, can_proceed):
    def change(types):
        if broken:
            types[broken]["header"] = {"regex": r"^NEVER "}

    report, types = report_of(quick_jobs(), edited(change), max_lines=200)
    assert report.can_proceed is can_proceed
    assert all(t.total <= 200 * t.files for t in types.values())
    assert {name: t.files for name, t in types.items()} == {"sequence": 1, "submodule": 2, "alarm": 1}  # 공정 파일 + Submodule
    if broken:
        assert types[broken].verdict == "none"
    assert types["submodule"].verdict == "all"


def test_quick_check_reads_submodule_function_lines():
    # 함수 Run 규칙이 틀린 프로파일. 종류마다 첫 파일(공정 파일 FUNC_FNC_PROC_18)만 보던 때는 '모두 읽음'으로 통과했다(-257)
    def change(types):
        for rule in types["submodule"]["rules"]:
            if rule["id"] in ("function_run", "function_run_noargs"):
                rule["regex"] = r"^NEVER$"

    first = {}
    for job in day_jobs():
        first.setdefault(job.log_file.log_type, job)
    _, before = report_of(list(first.values()), edited(change), max_lines=200)
    _, after = report_of(quick_jobs(), edited(change), max_lines=200)
    assert before["submodule"].verdict == "all" and after["submodule"].verdict == "partial"


@pytest.mark.parametrize("position", [0, None])
@pytest.mark.parametrize("template", ["<*>", "line <*>"])
def test_catch_all_rule_does_not_inflate_rate(position, template):
    job = submodule_job(DAY / "Submodule13_18.log")

    def without_subfunction(types):
        types["submodule"]["rules"] = [r for r in types["submodule"]["rules"] if r["id"] != "subfunction_start"]

    def with_catch_all(types):
        without_subfunction(types)
        rules = types["submodule"]["rules"]
        rules.insert(len(rules) if position is None else position, {"id": "any", "regex": ".*", "template": template, "event_type": "info"})

    _, base = report_of([job], edited(without_subfunction))
    _, caught = report_of([job], edited(with_catch_all))
    assert 0 < base["submodule"].rate < 1
    assert caught["submodule"].rate <= base["submodule"].rate
    any_rule = rules_of(caught["submodule"])["any"]
    assert any_rule.hits > 0 and any_rule.passed == 0
    assert any_rule.review == ["generic_template" if template == "<*>" else "template_mismatch"]


def _drop_function_group(types):
    for t in types.values():
        for r in t["rules"]:
            if r["id"] in ("function_run", "function_run_noargs"):
                r["regex"] = r["regex"].replace("?P<function>", "?P<fn>")


def _narrow_subfunction(types):
    rule = next(r for r in types["submodule"]["rules"] if r["id"] == "subfunction_start")
    rule["regex"] = r"^(?P<subfunction>subfunction[1-3]) Start\.$"


def _swap_day_and_month(types):
    types["submodule"]["header"]["ts_format"] = "%Y/%d/%m %H:%M:%S.%f"


@pytest.mark.parametrize(
    "change, rule_id, review, verdict",
    [
        (_drop_function_group, "function_run", ["missing:function"], "partial"),
        (_narrow_subfunction, "subfunction_start", ["near_miss"], "partial"),
        (_swap_day_and_month, "subfunction_end", ["bad_format:ts"], "none"),  # 2026/10/06이 모든 줄에서 6월 10일로 읽힌다
    ],
)
def test_broken_rules_are_flagged(change, rule_id, review, verdict):
    path = DAY / "Submodule13_18.log"
    _, types = report_of([submodule_job(path)], edited(change))
    rule = rules_of(types["submodule"])[rule_id]
    assert rule.review == review and rule.examples
    if rule_id == "subfunction_start":  # 걸렀어야 할 줄 수는 원문에서 센 것과 같다
        raw = path.read_text(encoding="utf-8").splitlines()
        assert rule.near_miss == sum(1 for line in raw if re.search(r"subfunction([4-9]|\d{2,}) Start\.$", line))
    else:
        assert rule.passed == 0 < rule.hits
    assert types["submodule"].verdict == verdict


def test_timestamps_without_a_year_skip_the_file_date_check(tmp_path):
    # 공개 로그(Proxifier 등)는 시각에 연도가 없어 1900년으로 읽힌다. 파일 날짜와 비교하면 모든 줄이 떨어진다.
    # 연도가 있는 형식의 월·일 뒤바뀜은 위 test_broken_rules_are_flagged가 그대로 잡는다
    def no_year(types):
        types["submodule"]["header"]["ts_format"] = "%m/%d %H:%M:%S.%f"

    path = tmp_path / "Submodule98_18.log"
    path.write_bytes(b"[10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) subfunction1 Start.\r\n")
    _, types = report_of([submodule_job(path)], edited(no_year))
    assert types["submodule"].verdict == "all" and not any(r.review for r in types["submodule"].rules)


def test_timestamps_that_do_not_fit_the_format_are_shown(tmp_path):
    # 사유(ts_format_mismatch)와 메시지 예시만으로는 형식을 어떻게 고칠지 모른다. 안 맞은 시각 값을 서로 다른 것만 보여 준다
    def dashed(types):
        types["submodule"]["header"]["ts_format"] = "%Y-%m-%d %H:%M:%S.%f"

    path = tmp_path / "Submodule98_18.log"
    path.write_bytes(HEAD + b"subfunction1 Start.\r\n" + HEAD + b"subfunction1 End.\r\n"
                     + HEAD.replace(b"58.821", b"59.002") + b"something nobody knows\r\n")
    _, types = report_of([submodule_job(path)], edited(dashed))
    t = types["submodule"]
    assert t.verdict == "none" and t.unmatched == {"ts_format_mismatch": 1, "no_rule_matched": 1}
    assert t.ts_examples == ["2026/10/06 18:03:58.821", "2026/10/06 18:03:59.002"]
    _, fine = report_of([submodule_job(path)])
    assert fine["submodule"].ts_examples == []


def test_date_check_can_be_turned_off_for_files_that_are_not_daily():
    # 공개 로그는 한 파일이 여러 날에 걸쳐(Windows 2016-09-28~29) 파일 날짜와 비교할 수 없다
    job = submodule_job(DAY / "Submodule13_18.log")
    next_day = job._replace(log_file=job.log_file.model_copy(update={"date": "20261007"}))
    _, checked = report_of([next_day])
    _, unchecked = report_of([next_day], check_dates=False)
    assert checked["submodule"].verdict == "none" and "bad_format:ts" in rules_of(checked["submodule"])["subfunction_start"].review
    assert unchecked["submodule"].verdict == "all"


@pytest.mark.parametrize("rule_id, group, other", [("process_run", "recipe", "rcp"), ("step_run", "step_no", "step")])
def test_values_under_other_names_are_flagged(rule_id, group, other):
    # BE 2는 고정 이름으로 attrs를 찾는다(6.1장). 다른 이름으로 뽑으면 값이 있어도 빠진 것으로 본다
    def rename(types):
        rule = next(r for r in types["submodule"]["rules"] if r["id"] == rule_id)
        rule["regex"] = rule["regex"].replace(f"?P<{group}>", f"?P<{other}>")

    _, types = report_of([submodule_job(DAY / "FUNC_FNC_PROC_18.log")], edited(rename))
    rule = rules_of(types["submodule"])[rule_id]
    assert rule.review == [f"missing:{group}"] and rule.passed == 0 < rule.hits
    assert types["submodule"].verdict == "partial"


@pytest.mark.parametrize(
    "line, rule_id, review",
    [
        # -571: a Run PROCESS line no shaped rule fits now opens a process through process_run_other (v11), so the
        # process is no longer dropped; its columns are empty, so the review still asks for a closer rule.
        ("[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]DUMMYLOT003_PJ2@261006182241/Module1/RUN/Process/Module1/Process"
         "/TEST/TEST_RCP_03.rcp DUMMYLOT003.A03 DUMMYLOT003 15 1 mode.",  # 인자가 하나 더 붙음
         "process_run_other", "missing:recipe"),
        ("[FUNC_FNC_POST] ===> Run PROCESS  [(@RMS@)]_PJ2@261006182241/Module1/RUN/Process/Module1/Process"
         "/TEST/TEST_ISD_01.rcp mode.",  # Job 번호 모양이 다른 POST(LOT 자리에 `_`만 남음)
         "process_run_other", "missing:recipe"),
        ("[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]PJ2@261006182241/Module1/RUN/Process/Module1/Process"
         "/TEST/TEST_RCP_03.rcp mode.",  # LOT·웨이퍼가 빠진 PROC. 웨이퍼 없는 규칙은 POST에만 쓴다
         "process_run_other", "missing:recipe"),
        ("[FUNC_FNC_PROC] ===> End PROCESS mode [SUCCESS]", "function_end", "process_as_function"),
    ],
)
def test_process_line_read_as_function_is_flagged(tmp_path, line, rule_id, review):
    # 공정 규칙이 놓친 공정 줄을 일반 함수 규칙이 받으면 ②에서 공정이 통째로 빠지는데 성공률은 그대로다(silent fail)
    path = tmp_path / "FUNC_FNC_PROC_18.log"
    path.write_bytes((DAY / path.name).read_bytes() + HEAD + line.encode() + b"\r\n")
    _, types = report_of([submodule_job(path)])
    t = types["submodule"]
    flagged = [r for r in t.rules if r.review]
    assert len(flagged) == 1 and flagged[0].rule_id == rule_id
    assert flagged[0].review == [review] and flagged[0].examples[0].message == line
    assert t.verdict == "partial" and t.passed == t.total - 1


def test_alarm_pm_under_another_name_is_flagged():
    # 엔진은 module 그룹만 pm으로 옮긴다. 다른 이름으로 잡으면 모든 알람의 pm이 비어 BE가 PM별 알람을 못 찾는다
    def rename(types):
        for rule in types["alarm"]["rules"]:
            rule["regex"] = rule["regex"].replace("?P<module>", "?P<pm>")

    _, types = report_of([alarm_job()], edited(rename))
    alarm = types["alarm"]
    assert alarm.passed == 0 and alarm.verdict == "none"
    assert [r.review for r in alarm.rules if r.hits] and all(r.review == ["missing:pm"] for r in alarm.rules if r.hits)


def test_rule_shadowed_by_an_earlier_general_rule_is_flagged(tmp_path):
    # 일반 규칙이 앞에 오면 ABORTED 줄이 INFO로 읽히는데 성공률은 그대로다(silent fail). 가려진 규칙을 검토 사유로 드러낸다
    def general_first(types):
        rules = types["submodule"]["rules"]
        i = next(k for k, r in enumerate(rules) if r["id"] == "process_end_aborted")
        rules.insert(i + 1, rules.pop(i))  # 바로 뒤의 process_end보다 뒤로 보낸다

    path = DAY / "FUNC_FNC_PROC_18.log"
    aborted = len(re.findall(r"End\s+mode \[ABORTED\]", path.read_text(encoding="utf-8")))
    _, base = report_of([submodule_job(path)])
    _, types = report_of([submodule_job(path)], edited(general_first))
    rule = rules_of(types["submodule"])["process_end_aborted"]
    assert aborted and rule.hits == 0 and rule.shadowed_by == {"process_end": aborted}
    assert rule.review == ["shadowed"] and rule.examples and all("ABORTED" in e.message for e in rule.examples)
    assert types["submodule"].rate == base["submodule"].rate  # 성공률만 봐서는 알 수 없다
    # 기본 순서(구체 규칙이 앞)에서는 두 규칙이 겹쳐도 둘 다 줄을 받으므로 표시하지 않는다
    assert not rules_of(base["submodule"])["process_end_aborted"].review and not rules_of(base["submodule"])["process_end"].shadowed_by
    # 이 파일에는 함수 줄이 없어 function_run이 0줄이지만, 앞의 process_run이 더 구체적이라 의도한 순서로 본다
    assert rules_of(base["submodule"])["function_run"].hits == 0 and not rules_of(base["submodule"])["function_run"].review
    # End 줄이 모두 ABORTED면 뒤의 일반 규칙 process_end가 0줄이지만, 앞 규칙이 가져간 줄을 모두 읽을 수 있어 의도한 순서로 본다
    only = tmp_path / path.name
    only.write_bytes(b"".join(line for line in path.read_bytes().splitlines(keepends=True) if b"End  mode [SUCCESS]" not in line))
    _, types = report_of([submodule_job(only)])
    assert rules_of(types["submodule"])["process_end"].hits == 0 and rules_of(types["submodule"])["process_end_aborted"].hits == aborted
    assert not any(r.review for r in types["submodule"].rules)


@pytest.mark.parametrize("regex, flagged", [
    (r"^ERROR : .+$", True),
    (r"^ERROR : (?P<error>.+)$", False),  # 이름 있는 그룹은 일부러 둔 필드다(기본 프로파일의 process_error)
])
def test_rule_that_lumps_different_sentences_is_flagged(tmp_path, regex, flagged):
    # 모든 줄이 통과해 "모두 읽음"인데 오류 종류를 가를 수 없다. LLM 실험에서 Proxifier 오류 5종을 `<*> error : <*>` 하나로 묶었다
    def lumped(types):
        types["submodule"]["rules"] = [
            {"id": "error", "regex": regex, "template": "ERROR : <*>", "event_type": "error", "level": "ERROR"},
            {"id": "mode", "regex": r"^valve mode \w+$", "template": "valve mode <*>", "event_type": "info"},
        ]

    path = tmp_path / "Submodule98_18.log"
    lines = [b"ERROR : Sensor Read Error on chamber", b"ERROR : WaitSeconds timed out after 30 sec",
             b"ERROR : Sensor Read Error on chamber", b"valve mode ON", b"valve mode OFF"]  # 한 단어 값의 열거는 일부러 둔 변수일 수 있다
    path.write_bytes(b"".join(HEAD + line + b"\r\n" for line in lines))
    _, types = report_of([submodule_job(path)], edited(lumped))
    t = types["submodule"]
    assert t.verdict == "all"  # 판정은 바꾸지 않는다
    error, mode = rules_of(t)["error"], rules_of(t)["mode"]
    assert error.review == (["broad_slot"] if flagged else [])
    assert [e.line_no for e in error.examples] == ([1, 2] if flagged else [])  # 문장 모양마다 한 줄
    assert mode.review == []


@pytest.mark.parametrize("values, examples", [
    # 사용자 이름처럼 글자로만 된 값이 바뀌어도 한 형태다. 이름이 9종을 넘어도(OpenSSH invalid user) 놓치지 않는다
    ([f"invalid user {name}" for name in "admin oracle test guest ubnt pi support ftpuser nagios git".split()]
     + ["root", "git", "root"], [1, 11]),
    # 대문자 이름(SOFTWARE·SYSTEM)만 다른 한 문장은 한 형태라 걸지 않는다
    ([f"{hive} into registry key from path" for hive in "SOFTWARE SYSTEM SECURITY SAM COMPONENTS DEFAULT".split()], []),
    # 자리마다 단어가 다 다른 자유 글은 형태가 9종 이상이라 걸지 않는다
    ([f"{a} {b} {c}" for a, b, c in zip("one two three four five six seven eight nine".split(),
                                        "red blue green gold pink gray cyan lime teal".split(),
                                        "cat dog fox owl bee ant elk yak emu".split())], []),
])
def test_values_that_differ_in_one_place_are_one_form(tmp_path, values, examples):
    def lumped(types):
        types["submodule"]["rules"] = [{"id": "failed", "regex": r"^Failed password for .+ from \S+$",
                                        "template": "Failed password for <*> from <*>", "event_type": "info"}]

    path = tmp_path / "Submodule98_18.log"
    path.write_bytes(b"".join(HEAD + f"Failed password for {v} from 10.0.0.{i}".encode() + b"\r\n" for i, v in enumerate(values)))
    _, types = report_of([submodule_job(path)], edited(lumped))
    failed = rules_of(types["submodule"])["failed"]
    assert failed.review == (["broad_slot"] if examples else [])
    assert [e.line_no for e in failed.examples] == examples  # 형태마다 첫 줄


def test_slow_rule_is_flagged_and_runaway_file_fails_alone(tmp_path):
    def slow_first(types):
        # (a+)+$는 a가 이어지다 b로 끝나는 줄에서 a 수에 따라 지수 시간이 걸린다(22개는 약 0.1초, 40개는 끝나지 않음)
        types["submodule"]["rules"].insert(0, {"id": "slow", "regex": "^(a+)+$", "template": "<*>", "event_type": "info"})

    slow, stuck = tmp_path / "Submodule98_18.log", tmp_path / "Submodule99_18.log"
    slow.write_bytes(HEAD + b"a" * 22 + b"b\r\n")
    stuck.write_bytes(HEAD + b"a" * 40 + b"b\r\n")
    good = tmp_path / "Submodule13_18.log"
    shutil.copy(DAY / good.name, good)
    _, types = report_of([submodule_job(p) for p in (slow, stuck, good)], edited(slow_first), timeout_s=5)
    t = types["submodule"]
    assert t.failed_files == {f"20261006/{stuck.name}": "timeout"} and t.files == 3
    assert "slow" in rules_of(t)["slow"].review
    assert t.verdict == "partial"


def test_nul_bytes_from_a_crash_are_shown_with_a_reason(tmp_path):
    # -243: 비정상 종료로 NUL이 채워진 파일. 다시 쓴 줄은 규칙에 걸려도 통과로 세지 않고, NUL만 있는 줄은 못 읽은 줄로 남는다
    path = tmp_path / "Submodule98_18.log"
    path.write_bytes(HEAD + b"subfunction1 Start.\r\n" + b"\0" * 64 + b"\r\n" + b"\0" * 300 + HEAD + b"subfunction1 End.\r\n")
    _, types = report_of([submodule_job(path)])
    t = types["submodule"]
    assert (t.total, t.passed, t.verdict) == (3, 1, "partial")
    assert t.unmatched == {"header_mismatch": 1, "nul_bytes": 1}
    assert rules_of(t)["subfunction_end"].problems == {"nul_bytes": 1}


def test_lines_glued_by_continuation_are_counted_and_shown(tmp_path):
    # continuation은 줄 머리가 안 맞는 줄을 앞 기록에 붙인다. 머리가 깨진 에러 줄도 붙어 성공률로는 안 보인다
    # (-565: v10부터 ( 파일.cpp )만 빠진 줄은 정상 머리말이라, 모듈 괄호가 없는 줄로 예를 든다)
    def glue(types):
        types["submodule"]["continuation"] = True

    hidden = "[2026/10/06 18:03:58.900] ERROR : Sensor Read Error"
    path = tmp_path / "Submodule98_18.log"
    path.write_bytes(HEAD + b"subfunction1 Start.\r\n" + hidden.encode() + b"\r\n" + HEAD + b"subfunction1 End.\r\n")
    _, types = report_of([submodule_job(path)], edited(glue))
    t = types["submodule"]
    assert (t.total, t.verdict, t.continued) == (2, "all", 1)
    assert [(e.line_no, e.message) for e in t.continued_examples] == [(2, hidden)]


def test_files_of_unknown_type_are_listed_not_read(tmp_path):
    # 이름 규칙이 좁으면 근거 파일이 통째로 빠진다. 검토 화면에서 보이도록 이름을 남긴다
    stray = tmp_path / "Submodule13_18_1.log"
    shutil.copy(DAY / "Submodule13_18.log", stray)
    unknown = submodule_job(stray)._replace(log_file=submodule_job(stray).log_file.model_copy(update={"log_type": None}))
    report, types = report_of([unknown, submodule_job(DAY / "Submodule13_18.log")])
    assert report.unknown_files == ["20261006/Submodule13_18_1.log"]
    assert types["submodule"].files == 1 and types["submodule"].verdict == "all"


def test_overlapping_and_open_file_patterns_are_reported():
    # 넓고 끝이 열린 sequence 규칙. 공정·Submodule 파일 이름에도 맞고 sequence_10.log.1 같은 사본에도 맞는다(-259)
    def change(types):
        types["sequence"]["file_patterns"] = [r"^\w+_(?P<hour>\d{2})\.log"]

    report, types = report_of(quick_jobs(), edited(change), max_lines=200)
    assert types["sequence"].open_file_patterns == [r"^\w+_(?P<hour>\d{2})\.log"]
    assert report.ambiguous_files and all(kinds == ["sequence", "submodule"] for kinds in report.ambiguous_files.values())
    assert "20261006/FUNC_FNC_PROC_22.log" in report.ambiguous_files

    default, _ = report_of(quick_jobs(), max_lines=200)  # 기본 프로파일은 겹치지 않고 끝이 모두 고정돼 있다
    assert default.ambiguous_files == {} and all(t.open_file_patterns == [] for t in default.log_types)


def test_report_does_not_depend_on_which_file_finishes_first(monkeypatch):
    # 작업자가 끝나는 순서는 OS·실행마다 다르다(리눅스 CI에서 Submodule 파일이 먼저 끝나 통계 순서가 바뀌었다, -257)
    def stable(report):
        for t in report.log_types:
            for r in t.rules:
                r.total_ms = r.slowest_ms = 0.0
        return report.model_dump_json()

    forward = stable(report_of(quick_jobs(), max_lines=200)[0])
    original = validator.run_jobs
    monkeypatch.setattr(validator, "run_jobs", lambda *args, **kwargs: list(original(*args, **kwargs))[::-1])
    assert stable(report_of(quick_jobs(), max_lines=200)[0]) == forward


def test_report_sample_is_current():
    # FE와 맞춰 보는 예시. 실행 시간은 PC마다 달라 0으로 둔다. 다시 만들려면 WRITE_SAMPLES=1로 pytest를 돌린다
    report, _ = report_of(quick_jobs(), max_lines=200)
    for t in report.log_types:
        for r in t.rules:
            r.total_ms = r.slowest_ms = 0.0
    text = report.model_dump_json(indent=2) + "\n"
    if os.environ.get("WRITE_SAMPLES"):
        SAMPLE.write_text(text, encoding="utf-8")
    assert SAMPLE.read_text(encoding="utf-8") == text
