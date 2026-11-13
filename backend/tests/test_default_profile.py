from pathlib import Path

import pytest

from parsing.engine import match_file, parse_file
from parsing.models import EventType, ParsedEvent, ParseStatus
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
DUMMY = REPO / "dummy_logs"
PROFILE = ParsingProfile.model_validate_json(
    (REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8")
)
EXAMPLES = REPO / "backend" / "parsing" / "examples" / "parsed_events.sample.jsonl"
ALARM_FORMAT = DUMMY / "Alarm log format.txt"


def log_type_of(file_name):
    return next(t for t in PROFILE.log_types if match_file(t, file_name) is not None)


def alarm_type():
    return next(t for t in PROFILE.log_types if t.log_type == "alarm")


def parse_module_file(path, dataset):
    return parse_file(
        path,
        source_root="Module1",
        source_file=path.relative_to(DUMMY / dataset).as_posix(),
        log_profile=log_type_of(path.name),
        profile_version=PROFILE.version_id,
        pm="Module1",
    )


def test_default_profile_is_approved():
    assert (PROFILE.version_id, PROFILE.status) == ("dummy-etch-v11", "approved")
    assert [t.log_type for t in PROFILE.log_types] == ["sequence", "submodule", "alarm"]


@pytest.mark.parametrize("name", ["sequence_08.log", "Sequence_08.log", "SEQUENCE_08.log"])
def test_sequence_filename_case_matches_only_sequence_and_parses(tmp_path, name):
    path = tmp_path / name
    path.write_text(
        "[2026/10/06 08:00:02.100][PM1] [FUNC_FNC_PROC] ===> End  mode [SUCCESS]\n", encoding="utf-8",
    )
    matches = [rules for rules in PROFILE.log_types if match_file(rules, name) is not None]
    assert [rules.log_type for rules in matches] == ["sequence"]
    assert match_file(matches[0], name) == {"hour": "08"}
    events, _ = parse_file(path, source_root="PM1", source_file=name, log_profile=matches[0],
                           profile_version=PROFILE.version_id, pm="PM1")
    event, = events
    assert (event.parse_status, event.event_type) == (ParseStatus.OK, EventType.PROCESS_END)
    assert (event.source_file, event.line_no, event.ts) == (name, 1, "2026-10-06T08:00:02.100")


def test_submodule_header_reads_lines_without_the_source_location(tmp_path):
    # -565: the mentor PC's real Submodule files also carry "[time][PM] message" lines with no
    # "( 408-I-Func_code.cpp )" source-location part.
    # v9 required it, so these lines lost their time and sank to the end of the timeline as "시각 미상".
    path = tmp_path / "FUNC_FNC_PROC_10.log"
    path.write_text(
        "[2026/11/03 10:37:56.907][PM4] Enter AppendArgStr()\n"
        "[2026/11/03 10:37:52.655][PM4] (  408-I-Func_code.cpp      ) start mars\n",
        encoding="utf-8",
    )
    events, _ = parse_file(path, source_root="PM4", source_file=path.name, log_profile=log_type_of(path.name),
                           profile_version=PROFILE.version_id, pm="PM4")
    assert [(e.line_no, e.ts) for e in events] == [(1, "2026-11-03T10:37:56.907"), (2, "2026-11-03T10:37:52.655")]
    # No rule claims either message yet: only the time changes, the read-rate counts do not.
    assert {e.parse_status for e in events} == {ParseStatus.UNPARSED}


def test_sequence_filename_rule_keeps_backups_out_and_preserves_submodules():
    assert all(match_file(rules, "Sequence_08.log.bak") is None for rules in PROFILE.log_types)
    assert log_type_of("SequenceDriver_08.log").log_type == "submodule"
    assert log_type_of("FUNC_FNC_PROC_08.log").log_type == "submodule"


def test_attrs_use_the_fixed_names():
    # BE 2가 실행 열을 이 이름으로 꺼낸다(6.1장). 같은 값을 줄마다 다른 이름으로 뽑으면 못 찾는다
    keys = {}
    for path in sorted((DUMMY / "dummy_logs_success").glob("*/*.log")):
        for event in parse_module_file(path, "dummy_logs_success")[0]:
            keys.setdefault(event.event_type, set()).update(event.attrs)
    assert {"lot", "pj", "recipe", "wafer", "slot"} <= keys[EventType.PROCESS_RUN]
    assert {"step_no", "step_name"} <= keys[EventType.STEP_RUN]
    assert "subfunction" in keys[EventType.SUBFUNCTION_START]
    # 공정의 웨이퍼는 Run 줄 값 하나다(10-29 멘토). Submodule의 `wafer id`를 같은 이름에 넣으면 BE가 conflict로 본다
    assert {"recipe", "wafer_id"} <= keys[EventType.INFO] and "wafer" not in keys[EventType.INFO]


def test_non_utf8_line_is_reported_not_read_as_cp949(tmp_path):
    # 실제 로그는 UTF-8이다(10-29). CP949로 다시 읽으면 깨진 줄이 경고 없이 통과한다
    path = tmp_path / "Submodule1_18.log"
    path.write_bytes(b"[2026/10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) " + "가".encode("cp949") + b"\r\n")
    events, _ = parse_file(path, source_root="Module1", source_file=path.name, log_profile=log_type_of(path.name),
                           profile_version=PROFILE.version_id, pm="Module1")
    assert "decode_error" in events[0].unparsed_reason.split(",")


@pytest.mark.parametrize("name, message, key", [
    ("FUNC_FNC_PROC_18.log", "[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]DUMMYLOT001_PJ2@26100618324312/Module1/RUN/"
     "Process/Module1/Process/TEST/TEST_RCP_03.rcp DUMMYLOT001.A01 DUMMYLOT001 16 mode.", "DUMMYLOT001_PJ2@26100618324312"),
    ("FUNC_FNC_POST_18.log", "[FUNC_FNC_POST] ===> Run PROCESS  [(@RMS@)]PJ2@26100618324312/Module1/RUN/"
     "Process/Module1/Process/TEST/TEST_ISD_01.rcp mode.", "PJ2@26100618324312"),
])
def test_process_start_reads_a_fourteen_digit_value_after_at(tmp_path, name, message, key):
    # -233: 실제 로그의 `@` 뒤는 14자리다(11-06). 뜻은 가정하지 않고 12자리와 같이 공정 시작으로 읽는다
    path = tmp_path / name
    path.write_text(f"[2026/10/06 18:32:43.094][Module1] (  174-I-Func_code.cpp      ) {message}\n", encoding="utf-8")
    (event,), _ = parse_file(path, source_root="Module1", source_file=name, log_profile=log_type_of(name),
                             profile_version=PROFILE.version_id, pm="Module1")
    assert (event.parse_status, event.event_type, event.attrs["job_time"]) == (ParseStatus.OK, EventType.PROCESS_RUN, "26100618324312")
    from api.execution_repository import PROCESS_KEY_PREFIX  # AI 프로파일의 레시피 경로 앞부분에서 공정 ID를 꺼낼 때
    assert PROCESS_KEY_PREFIX.match(message.split("[(@RMS@)]")[1]).group("key") == key


@pytest.mark.parametrize("name", ["Sequence_10.log", "FUNC_FNC_POST_10.log"])
def test_process_start_lines_of_other_shapes_still_open_a_process(tmp_path, name):
    # -571: on the mentor PC (default v9) POST showed 0 processes and 23 "no start" processes were hidden:
    # the End lines were read, but the Run lines did not fit either start rule and were read as a function "PROCESS".
    run_lot_only = ("[FUNC_FNC_POST] ===> Run PROCESS  [(@RMS@)]LP3101_PJ1@26110310375270/PM4/RUN/Process/PM4/"
                    "Process/ISD/ISD_CLEAN.rcp mode.")  # LOT but no wafer columns (11-06 real excerpt)
    path = tmp_path / name
    path.write_text("".join(f"[2026/11/03 10:{m}:00.000][PM4] {message}\n" for m, message in [
        ("40", run_lot_only),
        ("41", "[FUNC_FNC_POST] ===> End  mode [SUCCESS]"),
        ("42", "[FUNC_FNC_PROC] ===> Run PROCESS  MANUAL START mode."),  # any other argument shape
        ("43", "[FUNC_FNC_PROC] ===> End  mode [ABORTED]"),
        ("44", "[FUNC_FNC_PROC] ===> Run PROCESS_CHECK 1 mode."),  # a different function name stays a function
    ]), encoding="utf-8")
    events, _ = parse_file(path, source_root="PM4", source_file=name, log_profile=log_type_of(name),
                           profile_version=PROFILE.version_id, pm="PM4")
    assert [(e.event_type, e.process_type, e.parse_status) for e in events] == [
        (EventType.PROCESS_RUN, "POST", ParseStatus.OK), (EventType.PROCESS_END, "POST", ParseStatus.OK),
        (EventType.PROCESS_RUN, "PROC", ParseStatus.OK), (EventType.PROCESS_END, "PROC", ParseStatus.OK),
        (EventType.FUNCTION_RUN, None, ParseStatus.OK)]
    assert {k: events[0].attrs.get(k) for k in ("lot", "pj", "job_time", "recipe", "wafer")} == dict(
        lot="LP3101", pj="PJ1", job_time="26110310375270", recipe="ISD_CLEAN", wafer=None)
    assert "recipe" not in events[2].attrs  # the catch-all start keeps the process but reads no columns
    from analysis.pairing import pair_runs
    assert [p.status for p in pair_runs(events, complete=True) if p.run and p.run.event_type is EventType.PROCESS_RUN
            ] == ["paired", "paired"]


def test_non_utf8_alarm_line_is_reported_not_read_as_cp949(tmp_path):
    # -233: 알람도 UTF-8로 본다(MQ-19). 예전 기본값(utf-8·cp949)이면 CP949로 다시 읽혀 경고 없이 통과했다
    path = tmp_path / "20261006.log"
    path.write_bytes(b"[2026/10/06 18:03:58.821][PM6] " + "\uac00".encode("cp949") + b"\r\n")
    assert alarm_type().encodings == ["utf-8"]
    events, _ = parse_file(path, source_root="alarm", source_file=path.name, log_profile=alarm_type(),
                           profile_version=PROFILE.version_id)
    assert "decode_error" in events[0].unparsed_reason.split(",")


@pytest.mark.parametrize("dataset", ["dummy_logs_success", "dummy_logs_error"])
def test_every_dummy_line_is_read(dataset):
    files = sorted((DUMMY / dataset).glob("*/*.log"))
    assert files
    for path in files:
        events, stats = parse_module_file(path, dataset)
        assert (stats.partial, stats.unparsed) == (0, 0), (path.name, stats.unparsed_reasons)
        assert stats.ok == path.read_bytes().count(b"\n"), path.name


def test_alarm_format_examples_are_read_and_the_rest_is_kept_as_unparsed():
    events, _ = parse_file(
        ALARM_FORMAT,
        source_root="alarm",
        source_file=ALARM_FORMAT.name,
        log_profile=alarm_type(),
        profile_version=PROFILE.version_id,
    )
    raw_lines = [(n, line) for n, line in enumerate(ALARM_FORMAT.read_text(encoding="utf-8").splitlines(), 1) if line.strip()]
    assert [e.line_no for e in events] == [n for n, _ in raw_lines]  # 빈 줄만 건너뛴다
    for event, (_, raw) in zip(events, raw_lines):
        if raw.startswith("[20"):  # 실제 알람 예시 줄
            assert event.parse_status is ParseStatus.OK and event.pm == "PM6", event.event_id
        else:  # 형식 설명 문장은 버리지 않고 남는다
            assert event.parse_status is ParseStatus.UNPARSED, event.event_id


def test_output_matches_the_published_examples():
    examples = [ParsedEvent.model_validate_json(line) for line in EXAMPLES.read_text(encoding="utf-8").splitlines()]
    parsed = {}
    for example in {(e.source_root, e.source_file) for e in examples}:
        root, source_file = example
        if root == "alarm":
            events, _ = parse_file(
                ALARM_FORMAT, source_root="alarm", source_file=source_file, log_profile=alarm_type(), profile_version=PROFILE.version_id
            )
        else:
            events, _ = parse_module_file(DUMMY / "dummy_logs_error" / source_file, "dummy_logs_error")
        parsed.update({e.event_id: e for e in events})
    for example in examples:
        assert parsed[example.event_id] == example, example.event_id
