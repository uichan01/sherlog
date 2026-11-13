import copy
from pathlib import Path

import pytest

from parsing.engine import match_file, parse_file
from parsing.models import Level, LevelSource, ParseStatus, ProcessType
from parsing.profile import LogTypeProfile

REPO = Path(__file__).resolve().parents[2]

SUBMODULE = {
    "log_type": "submodule",
    "file_patterns": [
        r"^(?P<submodule>Submodule\d+)_(?P<hour>\d{2})\.log$",
        r"^(?P<submodule>FUNC_FNC_(?:PROC|POST))_(?P<hour>\d{2})\.log$",
    ],
    "header": {
        "regex": r"^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\]\s+\(\s*(?P<src>[^)]+?)\s*\)\s+",
        "ts_format": "%Y/%m/%d %H:%M:%S.%f",
    },
    "rules": [
        {
            "id": "function_run",
            "regex": r"^\[(?P<submodule>\w+)\] ===> Run (?P<function>\w+)(?: (?P<args>.+?))? mode\.$",
            "template": "[<*>] ===> Run <*> <*> mode.",
            "event_type": "function_run",
        },
        {
            "id": "function_end",
            "regex": r"^\[(?P<submodule>\w+)\] ===> End (?P<function>\w+) mode \[(?P<status>\w+)\]$",
            "template": "[<*>] ===> End <*> mode [<*>]",
            "event_type": "function_end",
        },
        {
            "id": "process_end",
            "regex": r"^\[(?P<submodule>FUNC_FNC_\w+)\] ===> End  mode \[(?P<status>\w+)\]$",
            "template": "[<*>] ===> End  mode [<*>]",
            "event_type": "process_end",
        },
        {
            "id": "subfunction_start",
            "regex": r"^(?P<subfunction>subfunction\d+) Start\.$",
            "template": "<*> Start.",
            "event_type": "subfunction_start",
            "level": "DEBUG",
        },
        {
            "id": "runtime",
            "regex": r"^Runtime is (?P<param_value>[\d.]+)\((?P<param_unit>\w+)\)$",
            "template": "Runtime is <*>(<*>)",
            "event_type": "runtime",
            "level": "DEBUG",
            "param_name": "runtime",
        },
        {"id": "error", "regex": r"^ERROR : (?P<error>.+)$", "template": "ERROR : <*>", "event_type": "error", "level": "ERROR"},
    ],
    "process_type_map": {"FUNC_FNC_PROC": "PROC", "FUNC_FNC_POST": "POST"},
}

HEAD = "[2026/10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) "


def profile(**changes):
    data = copy.deepcopy(SUBMODULE)
    data.update(changes)
    return LogTypeProfile.model_validate(data)


def write(tmp_path, name, lines, prefix=b""):
    path = tmp_path / name
    path.write_bytes(prefix + b"\r\n".join(lines) + b"\r\n")
    return path


def parse(path, log_profile, **kwargs):
    return parse_file(
        path,
        source_root="Module1",
        source_file=f"20261006/{path.name}",
        log_profile=log_profile,
        profile_version="test-v1",
        pm=kwargs.pop("pm", "Module1"),
        **kwargs,
    )


def assert_positions(path, events):
    """event의 줄 번호·바이트 위치로 원문을 다시 읽으면 그 줄이 나와야 한다."""
    data = path.read_bytes()
    for event in events:
        end = data.find(b"\n", event.byte_offset)
        line = data[event.byte_offset : end if end != -1 else None].rstrip(b"\r")
        assert data[: event.byte_offset].count(b"\n") == event.line_no - 1, event.event_id
        assert line.decode("utf-8", errors="replace").endswith(event.message.split("\n")[0]), event.event_id


def test_each_kind_of_line(tmp_path):
    path = write(
        tmp_path,
        "Submodule13_18.log",
        [
            (HEAD + "[Submodule13] ===> Run FUNCTION138 arg1 mode.").encode(),
            (HEAD + "subfunction1 Start.").encode(),
            (HEAD + "Runtime is 20.89(sec)").encode(),
            b"garbage without header",
            (HEAD + "something nobody knows").encode(),
            HEAD.replace("Module1", "Module2").encode() + b"ERROR : WaitSeconds Error",
            HEAD.encode() + b"ERROR : \xff\xfe",
        ],
    )
    events, stats = parse(path, profile())
    run, sub, runtime, no_header, no_rule, other_pm, broken = events

    assert (run.event_type, run.function, run.args, run.submodule) == ("function_run", "FUNCTION138", ["arg1"], "Submodule13")
    assert run.ts == "2026-10-06T18:03:58.821" and run.level is Level.INFO and run.level_source is LevelSource.RULE
    assert run.attrs == {"src": "408-I-Func_code.cpp"}  # 예약 이름이 아닌 그룹은 attrs로

    assert sub.submodule == "Submodule13"  # 줄에 없으면 파일 이름에서
    assert sub.level is Level.DEBUG and sub.attrs["subfunction"] == "subfunction1"

    assert [(p.name, p.value, p.unit) for p in runtime.params] == [("runtime", 20.89, "sec")]

    assert (no_header.parse_status, no_header.unparsed_reason) == (ParseStatus.UNPARSED, "header_mismatch")
    assert no_header.message == "garbage without header" and no_header.ts is None

    assert (no_rule.parse_status, no_rule.unparsed_reason) == (ParseStatus.UNPARSED, "no_rule_matched")
    assert no_rule.ts == "2026-10-06T18:03:58.821" and no_rule.event_type is None

    assert (other_pm.parse_status, other_pm.unparsed_reason, other_pm.pm) == (ParseStatus.PARTIAL, "pm_mismatch", "Module1")
    assert (broken.parse_status, broken.unparsed_reason) == (ParseStatus.PARTIAL, "decode_error")

    assert (stats.ok, stats.partial, stats.unparsed, stats.total) == (3, 2, 2, 7)
    assert stats.unparsed_reasons == {"header_mismatch": 1, "no_rule_matched": 1, "pm_mismatch": 1, "decode_error": 1}
    assert stats.rule_hits == {"function_run": 1, "subfunction_start": 1, "runtime": 1, "error": 2}
    assert_positions(path, events)


def test_unparsed_line_keeps_every_reason(tmp_path):
    path = write(tmp_path, "Submodule1_10.log", [HEAD.encode() + b"\xff\xfe nothing matches"])
    (event,), _ = parse(path, profile())
    assert (event.parse_status, event.unparsed_reason) == (ParseStatus.UNPARSED, "decode_error,no_rule_matched")


def test_ts_that_does_not_fit_the_format_is_kept_raw(tmp_path):
    # 사유만으로는 어떤 값이 형식과 안 맞았는지 모른다. 검증기 보고서와 보완 피드백이 그 값을 보여 준다
    wrong = profile(header={**SUBMODULE["header"], "ts_format": "%Y-%m-%d %H:%M:%S.%f"})
    path = write(tmp_path, "Submodule13_18.log", [(HEAD + "subfunction1 Start.").encode(), (HEAD + "something nobody knows").encode()])
    (matched, unmatched), _ = parse(path, wrong)
    assert (matched.ts, matched.unparsed_reason) == (None, "ts_format_mismatch")
    assert matched.attrs["ts_raw"] == "2026/10/06 18:03:58.821"
    assert unmatched.unparsed_reason == "ts_format_mismatch,no_rule_matched"
    assert unmatched.attrs["ts_raw"] == "2026/10/06 18:03:58.821"
    assert unmatched.attrs["header_fields"]["module"] == "Module1"

    (ok,), _ = parse(write(tmp_path, "Submodule1_10.log", [(HEAD + "subfunction1 Start.").encode()]), profile())
    assert "ts_raw" not in ok.attrs  # 읽힌 시각은 ts에만 둔다


@pytest.mark.parametrize("ts_group, ts_format, truncated", [
    (r"(?P<ts>[^\].]+)\.(?P<ms>\d+)", "%Y/%m/%d %H:%M:%S", True),  # 밀리초를 다른 그룹에 뺐다(공개 HealthApp에서 LLM이 한 실수)
    (r"(?P<ts>\d{4}/\d{2}/\d{2} \d{2}:\d{2}):[^\]]+", "%Y/%m/%d %H:%M", True),  # 초까지 버렸다
    (r"(?P<ts>.{21})\d*", "%Y/%m/%d %H:%M:%S.%f", True),  # %f가 있어도 소수 초 일부만 잡았다(-264). 구분자 없이 숫자가 바로 붙는다
    (r"(?P<ts>[^\]]+)", "%Y/%m/%d %H:%M:%S.%f", False),  # 기본 프로파일
])
def test_digits_left_right_after_the_ts_are_flagged(tmp_path, ts_group, ts_format, truncated):
    # 시각은 읽혔지만 원문의 밀리초·초가 버려졌다. 검증기 통과율과 채점이 모두 멀쩡해 보여 경고 없이 같은 초 안의 순서가 사라진다
    header = SUBMODULE["header"]["regex"].replace(r"(?P<ts>[^\]]+)", ts_group)
    path = write(tmp_path, "Submodule1_10.log", [(HEAD + "subfunction1 Start.").encode()])
    (event,), _ = parse(path, profile(header={"regex": header, "ts_format": ts_format}))
    assert event.unparsed_reason == ("ts_truncated" if truncated else None)
    assert event.ts.startswith("2026-10-06T18:03")


def test_empty_param_name_marks_only_that_line(tmp_path):
    # 이름 그룹이 빈 값을 잡거나 안 잡히고 기본 이름도 없으면 그 줄만 partial이다. 전에는 파일 전체가 실패했다(-264)
    rule = {"id": "runtime", "regex": r"^Runtime is (?:(?P<param_name>[a-z]*)=)?(?P<param_value>[\d.]+)\((?P<param_unit>\w+)\)$",
            "template": "Runtime is <*>(<*>)", "event_type": "runtime"}
    lines = [HEAD + "Runtime is =1.0(sec)", HEAD + "Runtime is 2.0(sec)", HEAD + "Runtime is speed=3.0(sec)"]
    empty, missing, named = parse(write(tmp_path, "Submodule1_10.log", [line.encode() for line in lines]), profile(rules=[rule]))[0]
    assert [(e.parse_status, e.unparsed_reason, e.params) for e in (empty, missing)] == [(ParseStatus.PARTIAL, "param_name_empty", [])] * 2
    assert (named.parse_status, named.params[0].name, named.params[0].value) == (ParseStatus.OK, "speed", 3.0)


def test_process_lines_get_process_type_from_the_map(tmp_path):
    path = write(
        tmp_path,
        "FUNC_FNC_PROC_18.log",
        [(HEAD + "[FUNC_FNC_PROC] ===> End  mode [ABORTED]").encode(), (HEAD + "[FUNC_FNC_XYZ] ===> End  mode [SUCCESS]").encode()],
    )
    (known, unknown), _ = parse(path, profile())
    assert (known.event_type, known.process_type, known.status) == ("process_end", ProcessType.PROC, "ABORTED")
    assert (unknown.parse_status, unknown.unparsed_reason, unknown.process_type) == (ParseStatus.PARTIAL, "process_type_unknown", None)


def test_alarm_style_file_takes_pm_from_each_line_through_aliases(tmp_path):
    alarm = LogTypeProfile.model_validate(
        {
            "log_type": "alarm",
            "file_patterns": [r"^(?P<date>\d{8})\.log$"],
            "header": {"regex": r"^\[(?P<ts>[^\]]+)\]\[(?P<system>\w+)\] ", "ts_format": "%Y/%m/%d %H:%M:%S.%f"},
            "rules": [
                {
                    "id": "act",
                    "regex": r"^\[ACT\]\[(?P<alarm_id>\d+)\]\[(?P<module>\w+)\]\[(?P<alarm_message>[^\]]*)\]\[Severity:(?P<severity>\d+)\]$",
                    "template": "[ACT][<*>][<*>][<*>][Severity:<*>]",
                    "event_type": "alarm_act",
                    "level": "WARN",
                }
            ],
        }
    )
    path = write(tmp_path, "20261009.log", [b"[2026/10/09 09:25:59.313][SCAMS] [ACT][0160722][PM6][submodule1 WARNING][Severity:1]"])
    (event,), _ = parse_file(
        path, source_root="alarm", source_file=path.name, log_profile=alarm, profile_version="test-v1", pm_aliases={"PM6": "Module1"}
    )
    assert event.pm == "Module1" and event.event_id == "alarm/20261009.log:1"
    assert event.attrs == {"system": "SCAMS", "alarm_id": "0160722", "alarm_message": "submodule1 WARNING", "severity": "1"}


def test_continuation_joins_lines_without_header(tmp_path):
    path = write(tmp_path, "Submodule1_10.log", [(HEAD + "ERROR : Traceback").encode(), b"  at line 3", b"  at line 9"])
    events, stats = parse(path, profile(continuation=True))
    assert len(events) == 1 and events[0].message == "ERROR : Traceback\n  at line 3\n  at line 9"
    assert (stats.ok + stats.partial + stats.unparsed, stats.continued, stats.total) == (1, 2, 3)  # total은 전체 줄 수다


@pytest.mark.parametrize("continuation", [False, True])
def test_blank_lines_are_skipped_but_keep_line_numbers(tmp_path, continuation):
    # CRLF 빈 줄과 공백뿐인 줄은 이벤트를 만들지 않고 blank로만 센다. 글자가 있는 줄 머리 없는 줄은 그대로 드러난다
    lines = [(HEAD + "Runtime is 1.0(sec)").encode(), b"", b" \t", (HEAD + "Runtime is 2.0(sec)").encode(), b"stray text"]
    path = write(tmp_path, "Submodule1_10.log", lines)
    events, stats = parse(path, profile(continuation=continuation))
    raw = path.read_bytes()
    # 모든 원문 줄이 통계 어딘가에 남는다. blank가 없으면 원문 줄 수와 통계의 차이에 남은 사유가 없다(-231)
    assert (stats.blank, stats.total + stats.blank) == (2, raw.count(b"\n"))
    assert events[0].message == "Runtime is 1.0(sec)"  # continuation이 켜져도 빈 줄을 붙이지 않는다
    assert events[1].line_no == 4 and raw[events[1].byte_offset:].startswith(lines[3])
    if continuation:
        assert (len(events), events[1].message, stats.continued, stats.total) == (2, "Runtime is 2.0(sec)\nstray text", 1, 3)
    else:
        assert (len(events), events[2].line_no, events[2].parse_status, stats.total) == (3, 5, ParseStatus.UNPARSED, 3)


def test_incomplete_lines_that_look_like_errors_are_counted_apart(tmp_path):
    # -568: 웨이퍼 판정은 완전히 읽지 못한 줄 중 오류처럼 보이는 줄이 있을 때만 막는다. 드라이버 원시 데이터 같은 줄은 세지 않는다
    lines = [b"0x1F 0x22 0x00 RX 128 bytes",                       # 줄 머리 없음, 오류 아님
             (HEAD + "Driver buffer 3 ready").encode(),            # 규칙 없음, 오류 아님
             b"[18:03:59] FATAL : interlock lost",                  # 줄 머리 없음 + 오류 낱말
             (HEAD + "Heater fault detected on zone 2").encode(),   # 규칙 없음 + 오류 낱말
             HEAD.replace("Module1", "Module2").encode() + b"ERROR : Valve stuck",  # 부분 해석(pm_mismatch)된 오류 줄
             (HEAD + "ERROR : Sensor Read Error").encode()]         # 다 읽은 오류 줄은 세지 않는다
    _, stats = parse(write(tmp_path, "Submodule1_10.log", lines), profile())
    assert (stats.ok, stats.partial, stats.unparsed, stats.incomplete_errors) == (1, 1, 4, 3)


def test_level_letter_from_the_log_wins_over_the_rule(tmp_path):
    log_profile = profile(
        header={
            "regex": r"^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\]\s+\(\s*(?P<src>\d+-(?P<lvl>[A-Z])-[^)]+?)\s*\)\s+",
            "ts_format": "%Y/%m/%d %H:%M:%S.%f",
        },
        level_group="lvl",
        level_map={"E": "ERROR", "I": "INFO"},
    )
    path = write(
        tmp_path,
        "Submodule1_10.log",
        [(HEAD.replace("-I-", "-E-") + "Runtime is 1.0(sec)").encode(), (HEAD.replace("-I-", "-W-") + "Runtime is 2.0(sec)").encode()],
    )
    (from_log, unmapped), _ = parse(path, log_profile)
    assert (from_log.level, from_log.level_source) == (Level.ERROR, LevelSource.LOG)
    assert (unmapped.level, unmapped.level_source, unmapped.unparsed_reason) == (Level.DEBUG, LevelSource.RULE, "level_unmapped")


def test_utf8_bom_does_not_break_the_first_line(tmp_path):
    path = write(tmp_path, "Submodule1_10.log", [(HEAD + "Runtime is 1.0(sec)").encode()], prefix=b"\xef\xbb\xbf")
    (event,), _ = parse(path, profile())
    assert event.parse_status is ParseStatus.OK and event.byte_offset == 0


START, RUNTIME = (HEAD + "subfunction1 Start.").encode(), (HEAD + "Runtime is 1.0(sec)").encode()


@pytest.mark.parametrize("data, want", [
    # 이어 붙인 파일: 중간 줄 앞의 BOM은 1행이 아니어도 뗀다
    (START + b"\r\n\xef\xbb\xbf" + RUNTIME + b"\r\n", [("ok", None)] * 2),
    # 비정상 종료 뒤 NUL로 채워진 자리에 다시 쓴 줄: NUL을 떼고 읽되 사유를 남긴다. 전에는 그 줄이 header_mismatch로 묻혔다
    (START + b"\r\n" + b"\0" * 300 + RUNTIME + b"\r\n", [("ok", None), ("partial", "nul_bytes")]),
    # NUL만 있는 줄·파일 끝의 NUL 채움은 빈 줄로 건너뛰지 않는다
    (START + b"\r\n" + b"\0" * 64 + b"\r\n" + RUNTIME + b"\r\n", [("ok", None), ("unparsed", "header_mismatch,nul_bytes"), ("ok", None)]),
    (START + b"\r\n" + RUNTIME + b"\r\n" + b"\0" * 4096, [("ok", None), ("ok", None), ("unparsed", "header_mismatch,nul_bytes")]),
    # NUL 채움 뒤 공백만 남은 줄도 빈 줄이 아니다. 전에는 NUL을 뗀 뒤 공백뿐이라 사유 없이 사라졌다(-231)
    (START + b"\r\n" + b"\0" * 64 + b" \t\r\n" + RUNTIME + b"\r\n", [("ok", None), ("unparsed", "header_mismatch,nul_bytes"), ("ok", None)]),
    # 줄 안의 NUL은 어느 칸이든 드러난다(소스 위치 칸이면 값은 맞게 읽혀도 partial)
    (HEAD.replace("Func_code", "Func\0code").encode() + b"subfunction1 Start.\r\n" + START.replace(b"Start", b"St\0art") + b"\r\n",
     [("partial", "nul_bytes"), ("unparsed", "no_rule_matched,nul_bytes")]),
    # 줄 끝이 섞인 파일(LF, CRLF, CR CR LF)은 그대로 읽는다
    (START + b"\n" + RUNTIME + b"\r\r\n" + START + b"\r\n", [("ok", None)] * 3),
    # 알려진 한계: CR만으로 나뉜 줄은 한 줄로 합쳐져 실패 줄 하나로 드러난다(행 번호는 LF만 센다)
    (START + b"\r" + RUNTIME + b"\r\n", [("unparsed", "no_rule_matched")]),
    (b"", []),
])
def test_file_anomalies_show_up_instead_of_dropping_lines(tmp_path, data, want):
    path = tmp_path / "Submodule1_10.log"
    path.write_bytes(data)
    events, stats = parse(path, profile())
    assert [(e.parse_status.value, e.unparsed_reason) for e in events] == want
    assert stats.total == len(want)
    assert_positions(path, events)


def test_nul_line_is_not_glued_by_continuation(tmp_path):
    # continuation이 켜져도 NUL 채움 줄은 앞 기록에 붙지 않는다. 붙으면 사유 없이 continued로만 세어진다
    path = tmp_path / "Submodule1_10.log"
    path.write_bytes(START + b"\r\n" + b"\0" * 64 + b"\r\n")
    (start, nul_line), stats = parse(path, profile(continuation=True))
    assert (start.message, stats.continued) == ("subfunction1 Start.", 0)
    assert (nul_line.parse_status.value, nul_line.unparsed_reason) == ("unparsed", "header_mismatch,nul_bytes")


def test_file_name_groups():
    assert match_file(profile(), "Submodule13_18.log") == {"submodule": "Submodule13", "hour": "18"}
    assert match_file(profile(), "sequence_18.log") is None


@pytest.mark.parametrize("name", ["Submodule13_18.log", "FUNC_FNC_PROC_18.log"])
def test_real_dummy_file_keeps_every_line_and_its_position(name):
    path = REPO / "dummy_logs" / "dummy_logs_error" / "20261006" / name
    events, stats = parse(path, profile())
    assert stats.total == len(events) == path.read_bytes().count(b"\n")
    assert_positions(path, events)
