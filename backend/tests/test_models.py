import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from parsing.models import EventType, FileState, ParsedEvent, ParseStats, ParseStatus

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "backend" / "parsing" / "examples" / "parsed_events.sample.jsonl"
# 예시의 source_root가 가리키는 더미 로그 위치(실제 프로그램에서는 분석 설정의 경로)
ROOTS = {
    "Module1": REPO / "dummy log" / "dummy_logs_error",
    "alarm": REPO / "dummy log",
}


def load_examples():
    return [ParsedEvent.model_validate_json(line) for line in EXAMPLES.read_text(encoding="utf-8").splitlines()]


def raw_line(event):
    data = (ROOTS[event.source_root] / event.source_file).read_bytes()
    lines = data.split(b"\n")
    start = sum(len(line) + 1 for line in lines[: event.line_no - 1])
    assert start == event.byte_offset, event.event_id
    return lines[event.line_no - 1].rstrip(b"\r").decode("utf-8")


def test_examples_point_at_real_dummy_lines():
    for event in load_examples():
        raw = raw_line(event)
        assert raw.endswith(event.message), event.event_id
        if event.ts is not None:  # 줄 머리 "[2026/10/06 18:22:41.159]"와 같은 시각
            assert raw[1:24].replace("/", "-").replace(" ", "T") == event.ts, event.event_id


def test_examples_cover_every_event_type_and_unparsed_line():
    events = load_examples()
    assert {e.event_type for e in events if e.event_type} == set(EventType)
    assert any(e.parse_status is ParseStatus.UNPARSED for e in events)


def test_sequence_copy_matches_original_by_ts_and_message():
    # sequence에 다시 찍힌 줄은 (pm, ts, message)로 원본과 짝지을 수 있다. 짝짓기는 BE 몫이다.
    events = {e.event_id: e for e in load_examples()}
    original = events["Module1/20261006/FUNC_FNC_PROC_18.log:1"]
    copy = events["Module1/20261006/sequence_18.log:13"]
    assert (original.pm, original.ts, original.message) == (copy.pm, copy.ts, copy.message)


def base_event(**changes):
    event = {
        "event_id": "Module1/20261006/Submodule13_18.log:1",
        "source_root": "Module1",
        "source_file": "20261006/Submodule13_18.log",
        "line_no": 1,
        "byte_offset": 0,
        "pm": "Module1",
        "log_type": "submodule",
        "event_type": "function_run",
        "level": "INFO",
        "level_source": "rule",
        "message": "[Submodule13] ===> Run FUNCTION138 arg1 mode.",
        "parse_status": "ok",
        "profile_version": "dummy-etch-v1",
    }
    event.update(changes)
    return event


@pytest.mark.parametrize(
    "changes",
    [
        {"event_id": "Module1/other.log:1"},  # event_id와 위치가 다름
        {"source_file": "20261006\\Submodule13_18.log", "event_id": "Module1/20261006\\Submodule13_18.log:1"},
        {"level_source": None},  # level만 있고 출처가 없음
        {"parse_status": "unparsed", "unparsed_reason": "no_rule_matched"},  # unparsed인데 유형·레벨이 붙음
        {"event_type": None},  # ok인데 유형이 없음
        {"parse_status": "partial"},  # partial인데 사유가 없음
        {"unparsed_reason": "no_rule_matched"},  # ok인데 사유가 있음
        {"process_type": "PROC"},  # 공정 이벤트가 아닌데 process_type이 붙음
        {"event_type": "process_run"},  # 공정 이벤트인데 process_type이 없음
        {"ts": "2026/10/06 18:03:58.821"},  # 시각 형식이 다름
        {"unknown_field": 1},  # 약속에 없는 필드
    ],
)
def test_inconsistent_events_are_rejected(changes):
    with pytest.raises(ValidationError):
        ParsedEvent.model_validate(base_event(**changes))


def test_unparsed_event_needs_only_position_message_and_reason():
    event = ParsedEvent.model_validate(
        {
            "event_id": "alarm/20261009.log:3",
            "source_root": "alarm",
            "source_file": "20261009.log",
            "line_no": 3,
            "byte_offset": 34,
            "log_type": "alarm",
            "message": "garbage",
            "parse_status": "unparsed",
            "unparsed_reason": "header_mismatch",
            "profile_version": "dummy-etch-v1",
        }
    )
    assert event.pm is None and event.event_type is None


def test_file_state_rejects_offset_past_size():
    state = {
        "source_root": "Module1",
        "source_file": "20261006/Submodule13_18.log",
        "log_type": "submodule",
        "date": "20261006",
        "hour": 18,
        "size": 100,
        "mtime": 1.0,
        "read_offset": 100,
        "line_count": 3,
        "encoding": "utf-8",
        "profile_version": "dummy-etch-v1",
    }
    FileState.model_validate(state)
    with pytest.raises(ValidationError):
        FileState.model_validate({**state, "read_offset": 101})


def test_parse_stats_total_counts_every_line():
    stats = ParseStats(source_root="Module1", source_file="a.log", ok=5, partial=1, unparsed=2, elapsed_ms=1.5)
    assert stats.total == 8


def test_examples_round_trip_through_json():
    for event in load_examples():
        assert ParsedEvent.model_validate(json.loads(event.model_dump_json())) == event
