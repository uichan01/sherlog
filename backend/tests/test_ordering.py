import json
import random
import sqlite3
from itertools import chain
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis.ordering import (
    StreamFile,
    elapsed_us,
    inversions,
    segments,
    stream_file,
    timeline_key,
    ts_micros,
)
from parsing.models import LogFile, ParsedEvent, make_event_id
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json(
    (REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8")
)
# docs/architecture/QUERY_RULES.md 1장의 비교 키. 타임라인 API가 쓰는 식과 같아야 한다
SQL_TIME_KEY = "substr(ts, 1, 19) || '.' || substr(substr(ts, 21) || '000000', 1, 6)"


def event(source_file, line_no, ts, byte_offset=None):
    return ParsedEvent(
        event_id=make_event_id("PM1", source_file, line_no),
        source_root="PM1",
        source_file=source_file,
        line_no=line_no,
        byte_offset=(line_no - 1) * 80 if byte_offset is None else byte_offset,
        log_type="submodule",
        ts=ts,
        message="line",
        parse_status="unparsed",
        unparsed_reason="no_rule_matched",
        profile_version="test-v1",
    )


def ordered(pairs):
    """(file_id, event) 목록을 타임라인 순서로."""
    return sorted(pairs, key=lambda p: timeline_key(p[1].ts, p[0], p[1].byte_offset, p[1].event_id))


def test_fraction_spellings_compare_equal():
    assert ts_micros("2026-10-27T10:00:00.5") == ts_micros("2026-10-27T10:00:00.500000")
    assert ts_micros("2026-10-27T10:00:00") == ts_micros("2026-10-27T10:00:00.0") == ts_micros("2026-10-27T10:00:00.000000")
    assert ts_micros("2026-10-27T10:00:00.000001") - ts_micros("2026-10-27T10:00:00") == 1


@pytest.mark.parametrize("ts", [None, "", "2026-10-27 10:00:00", "2026/10/27T10:00:00", "2026-02-30T00:00:00", "2026-10-27T10:00:00.1234567"])
def test_missing_or_malformed_time_is_unknown(ts):
    assert ts_micros(ts) is None


@pytest.mark.parametrize(
    "start, end, expected",
    [
        ("2026-10-27T10:00:00.5", "2026-10-27T10:00:00.500000", (0, None)),
        ("2026-10-27T23:59:59.999999", "2026-10-28T00:00:00.000001", (2, None)),
        ("2026-12-31T23:59:59", "2027-01-01T00:00:00", (1_000_000, None)),
        ("2026-10-27T10:00:02", "2026-10-27T10:00:01", (None, "negative_duration")),
        ("2026-10-27T10:00:00", None, (None, "unknown_time")),
    ],
)
def test_elapsed_never_invents_a_duration(start, end, expected):
    assert elapsed_us(start, end) == expected


def test_reference_order_cases():
    """-22에서 확정한 D01 정답 예제(kind=order)를 그대로 통과한다. 예제의 공백 구분자는 DATA 형식(T)으로 바꾼다."""
    packet = json.loads((REPO / "docs" / "requirements" / "DOMAIN_REVIEW_CASES.json").read_text(encoding="utf-8"))
    cases = [c for c in packet["cases"] if c["kind"] == "order"]
    assert cases
    for case in cases:
        events = [{**e, "ts": e["ts"].replace(" ", "T")} for e in case["input"]["events"]]
        source = sorted(events, key=lambda e: (e["file_id"], e["byte_offset"], e["event_id"]))
        timeline = sorted(events, key=lambda e: timeline_key(e["ts"], e["file_id"], e["byte_offset"], e["event_id"]))
        found = []
        for file_id in sorted({e["file_id"] for e in events}):
            in_file = [SimpleNamespace(**e) for e in source if e["file_id"] == file_id]
            found += [i.event_id for i in inversions(in_file)]
        assert [e["event_id"] for e in source] == case["expected"]["source_ids"], case["id"]
        assert [e["event_id"] for e in timeline] == case["expected"]["timeline_ids"], case["id"]
        assert found == case["expected"]["inversion_ids"], case["id"]


def test_timeline_matches_the_sql_order():
    rows = [
        ("f9", event("Submodule1_10.log", 1, "2026-10-27T10:00:00.5")),
        ("f10", event("Submodule2_10.log", 1, "2026-10-27T10:00:00.500000")),
        ("f10", event("Submodule2_10.log", 2, "2026-10-27T10:00:00")),
        ("f9", event("Submodule1_10.log", 2, None)),
        ("f9", event("Submodule1_10.log", 3, "2026-10-27T09:59:59.999999")),
        ("f10", event("Submodule2_10.log", 3, None)),
        ("f2", event("Submodule3_00.log", 1, "2026-10-28T00:00:00.000")),
        ("f2", event("Submodule3_00.log", 2, "2026-10-27T10:00:00.000001")),
    ]
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE parsed_event (event_id TEXT, file_id TEXT, byte_offset INTEGER, ts TEXT)")
    db.executemany("INSERT INTO parsed_event VALUES (?, ?, ?, ?)", [(e.event_id, f, e.byte_offset, e.ts) for f, e in rows])
    sql = [r[0] for r in db.execute(f"SELECT event_id FROM parsed_event ORDER BY ts IS NULL, {SQL_TIME_KEY}, file_id, byte_offset, event_id")]
    assert [e.event_id for _, e in ordered(rows)] == sql


def test_timeline_keeps_every_event_and_raw_values():
    rows = [(f"f{n % 3}", event(f"Submodule{n % 3}_10.log", n, f"2026-10-27T10:00:{n % 7:02d}.{n % 2}")) for n in range(1, 40)]
    rows += [("f0", event("Submodule0_10.log", 40, None))]
    raw = {e.event_id: (e.ts, e.byte_offset) for _, e in rows}
    shuffled = rows[:]
    random.Random(18).shuffle(shuffled)
    first, second = ordered(rows), ordered(shuffled)
    assert first == second
    assert len(first) == len(rows) and {e.event_id for _, e in first} == set(raw)
    assert {e.event_id: (e.ts, e.byte_offset) for _, e in first} == raw
    assert first[-1][1].ts is None


def log_file(source_file, date, hour, log_type="submodule", source_root="PM1"):
    return LogFile(source_root=source_root, source_file=source_file, date=date, hour=hour, log_type=log_type, size=0, mtime=0)


def test_stream_is_root_log_type_and_name_groups():
    a = stream_file("1", log_file("Submodule10_23.log", "20261006", 23), PROFILE)
    b = stream_file("2", log_file("Submodule10_22.log", "20261006", 22), PROFILE)
    c = stream_file("3", log_file("Submodule11_23.log", "20261006", 23), PROFILE)
    d = stream_file("4", log_file("Submodule10_23.log", "20261006", 23, source_root="PM2"), PROFILE)
    seq = stream_file("5", log_file("sequence_23.log", "20261006", 23, log_type="sequence"), PROFILE)
    alarm = stream_file("6", log_file("20261006.log", "20261006", None, log_type="alarm", source_root="alarm"), PROFILE)
    assert a.stream == b.stream
    assert len({a.stream, c.stream, d.stream, seq.stream, alarm.stream}) == 5
    with pytest.raises(ValueError):
        stream_file("7", log_file("unknown.txt", "20261006", None, log_type=None), PROFILE)


def hourly(file_id, date, hour, stream=("PM1", "submodule", (("submodule", "Submodule10"),))):
    return StreamFile(file_id, stream, date, hour)


def ids(groups):
    return [[f.file_id for f in g] for g in groups]


@pytest.mark.parametrize(
    "files, expected",
    [
        ([hourly("a", "20261027", 23), hourly("b", "20261028", 0)], [["a", "b"]]),  # 자정
        ([hourly("a", "20261031", 23), hourly("b", "20261101", 0)], [["a", "b"]]),  # 월말
        ([hourly("a", "20261231", 23), hourly("b", "20270101", 0)], [["a", "b"]]),  # 연말
        ([hourly("a", "20261027", 10), hourly("b", "20261027", 12)], [["a"], ["b"]]),  # 빠진 시간 파일
        ([hourly("a", "20261027", 10), hourly("b", "20261027", 10)], [["a"], ["b"]]),  # 같은 시간 두 파일은 잇지 않는다
        ([hourly("a", "20261031", None), hourly("b", "20261101", None), hourly("c", "20261103", None)], [["a", "b"], ["c"]]),  # 날짜별
    ],
)
def test_segments_link_only_proven_continuation(files, expected):
    assert ids(segments(files)) == expected
    assert ids(segments(reversed(files))) == expected


def test_segments_keep_streams_apart():
    other = ("PM1", "submodule", (("submodule", "Submodule11"),))
    files = [hourly("a", "20261027", 10), hourly("x", "20261027", 11, other), hourly("b", "20261027", 11)]
    assert sorted(ids(segments(files))) == [["a", "b"], ["x"]]


def test_inversion_marks_only_the_jump_back():
    events = [
        event("Submodule10_10.log", 1, "2026-10-27T10:00:02"),
        event("Submodule10_10.log", 2, "2026-10-27T10:00:01"),
        event("Submodule10_10.log", 3, None),
        event("Submodule10_10.log", 4, "2026-10-27T10:00:01.5"),
        event("Submodule10_10.log", 5, "2026-10-27T10:00:01.2"),
        event("Submodule10_10.log", 6, "2026-10-27T10:00:03"),
    ]
    found = list(inversions(events))
    assert [(i.event_id, i.previous_event_id, i.back_us) for i in found] == [
        (events[1].event_id, events[0].event_id, 1_000_000),
        (events[4].event_id, events[3].event_id, 300_000),
    ]
    assert [e.line_no for e in events] == [1, 2, 3, 4, 5, 6]  # 순서는 그대로


def test_inversion_across_hour_files_in_one_segment():
    by_file = {
        "a": [event("Submodule10_10.log", 1, "2026-10-27T10:59:59"), event("Submodule10_10.log", 2, "2026-10-27T11:00:01")],
        "b": [event("Submodule10_11.log", 1, "2026-10-27T11:00:00")],
    }
    (segment,) = segments([hourly("b", "20261027", 11), hourly("a", "20261027", 10)])
    found = list(inversions(chain.from_iterable(by_file[f.file_id] for f in segment)))
    assert [(i.event_id, i.previous_event_id) for i in found] == [(by_file["b"][0].event_id, by_file["a"][1].event_id)]
