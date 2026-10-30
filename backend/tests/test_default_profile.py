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


def test_profile_is_the_approved_first_version():
    assert (PROFILE.version_id, PROFILE.status) == ("dummy-etch-v6", "approved")
    assert [t.log_type for t in PROFILE.log_types] == ["sequence", "submodule", "alarm"]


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
