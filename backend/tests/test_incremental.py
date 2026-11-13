import os
from pathlib import Path

import pytest

from parsing import engine
from parsing.engine import parse_file, read_incremental
from parsing.models import LogFile, ParseStatus
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json(
    (REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8")
)
SUBMODULE = next(t for t in PROFILE.log_types if t.log_type == "submodule")
HEAD = b"[2026/10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) "
LINES = [
    HEAD + b"[Submodule13] ===> Run FUNCTION138 arg1 mode.\r\n",
    HEAD + b"subfunction1 Start.\r\n",
    HEAD + b"Runtime is 20.89(sec)\r\n",
    HEAD + b"[Submodule13] ===> End FUNCTION138 mode [SUCCESS]\r\n",
]


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "Submodule13_18.log"
    log_file = LogFile(source_root="Module1", source_file="20261006/Submodule13_18.log", date="20261006", hour=18, size=0, mtime=0)
    return path, log_file


def read(path, log_file, state=None, version=PROFILE.version_id):
    return read_incremental(path, log_file, log_profile=SUBMODULE, profile_version=version, state=state, pm="Module1")


def test_appended_lines_are_read_once_and_ids_stay(log):
    path, log_file = log
    path.write_bytes(LINES[0] + LINES[1] + LINES[2][:-12])  # 셋째 줄은 기록 중

    first = read(path, log_file)
    assert first.reset and [e.line_no for e in first.events] == [1, 2, 3]
    # 잘린 줄은 규칙에도 안 맞을 수 있다. 어느 쪽이든 line_incomplete가 붙는다
    assert first.events[2].parse_status is not ParseStatus.OK and "line_incomplete" in first.events[2].unparsed_reason
    assert (first.state.read_offset, first.state.line_count) == (len(LINES[0] + LINES[1]), 2)

    with path.open("ab") as f:
        f.write(LINES[2][-12:] + LINES[3])
    second = read(path, log_file, first.state)
    assert not second.reset
    assert [e.event_id for e in second.events] == [first.events[2].event_id, "Module1/20261006/Submodule13_18.log:4"]
    assert all(e.parse_status is ParseStatus.OK for e in second.events)
    assert (second.state.read_offset, second.state.line_count) == (path.stat().st_size, 4)

    # 증분으로 읽은 결과를 event_id로 덮어쓰면 처음부터 한 번에 읽은 결과와 같다
    merged = {e.event_id: e for e in first.events + second.events}
    full, _ = parse_file(path, source_root="Module1", source_file=log_file.source_file, log_profile=SUBMODULE,
                         profile_version=PROFILE.version_id, pm="Module1")
    assert list(merged.values()) == full


def test_lines_written_between_stat_and_read_are_not_lost(log, monkeypatch):
    path, log_file = log
    path.write_bytes(b"".join(LINES))
    real = os.stat(path)
    early_size = len(LINES[0])  # 크기를 쟀을 때는 첫 줄뿐이었고, 수정 시각도 그때 값이었다고 가정한다

    class EarlyStat:
        st_size, st_mtime = early_size, real.st_mtime - 10

    monkeypatch.setattr(Path, "stat", lambda self, **kw: EarlyStat)
    first = read(path, log_file)
    monkeypatch.undo()
    assert len(first.events) == 4 and (first.state.size, first.state.mtime) == (len(b"".join(LINES)), real.st_mtime)
    again = read(path, log_file, first.state)  # 그 뒤로 멈춘 파일은 바뀐 것으로 보지 않는다
    assert (again.events, again.reset) == ([], False)


def test_unchanged_file_is_not_opened(log, monkeypatch):
    path, log_file = log
    path.write_bytes(b"".join(LINES))
    state = read(path, log_file).state

    def refuse(*args, **kwargs):
        raise AssertionError("바뀌지 않은 파일을 열었다")

    monkeypatch.setattr(Path, "open", refuse)
    again = read(path, log_file, state)
    assert (again.events, again.state, again.reset) == ([], state, False)


def test_shrunk_file_is_read_again_from_the_start(log):
    path, log_file = log
    path.write_bytes(b"".join(LINES))
    state = read(path, log_file).state
    path.write_bytes(LINES[3])
    again = read(path, log_file, state)
    assert again.reset and [e.line_no for e in again.events] == [1]
    assert again.events[0].event_type == "function_end"


def test_same_size_but_newer_file_is_read_again(log):
    path, log_file = log
    path.write_bytes(b"".join(LINES))
    state = read(path, log_file).state
    path.write_bytes(b"".join(reversed(LINES)))
    os.utime(path, (state.mtime + 10, state.mtime + 10))
    again = read(path, log_file, state)
    assert again.reset and again.events[0].event_type == "function_end"


def test_new_profile_version_reads_everything_again(log):
    path, log_file = log
    path.write_bytes(b"".join(LINES))
    state = read(path, log_file).state
    newer = f"{PROFILE.name}-v{PROFILE.version + 1}"
    again = read(path, log_file, state, version=newer)
    assert again.reset and len(again.events) == 4 and all(e.profile_version == newer for e in again.events)


def test_too_large_file_is_refused_before_reading(log, monkeypatch):
    # 이어 붙인 파일·덤프처럼 비정상으로 큰 파일은 통째로 읽지 않는다(-260). 상한을 작게 바꿔 시험한다
    path, log_file = log
    path.write_bytes(b"".join(LINES))
    monkeypatch.setattr(engine, "MAX_FILE_BYTES", len(LINES[0]) + len(LINES[1]))
    with pytest.raises(engine.FileTooLarge):
        read(path, log_file)
    with pytest.raises(engine.FileTooLarge):
        parse_file(path, source_root="Module1", source_file=log_file.source_file, log_profile=SUBMODULE,
                   profile_version=PROFILE.version_id, pm="Module1")
    # A preview may read the first two rows of a larger file, within the same byte budget.
    events, _ = parse_file(path, source_root="Module1", source_file=log_file.source_file, log_profile=SUBMODULE,
                          profile_version=PROFILE.version_id, pm="Module1", max_lines=2)
    assert len(events) == 2
    path.write_bytes(b'x' * (engine.MAX_FILE_BYTES + 1))
    with pytest.raises(engine.FileTooLarge):
        parse_file(path, source_root="Module1", source_file=log_file.source_file, log_profile=SUBMODULE,
                   profile_version=PROFILE.version_id, pm="Module1", max_lines=2)


def test_appended_part_is_checked_not_the_whole_file(log, monkeypatch):
    path, log_file = log
    path.write_bytes(LINES[0] + LINES[1])
    first = read(path, log_file)
    with path.open("ab") as f:
        f.write(LINES[2] + LINES[3])
    monkeypatch.setattr(engine, "MAX_FILE_BYTES", len(LINES[2]) + len(LINES[3]))  # 파일 전체보다 작고 새 부분과 같다
    assert [e.line_no for e in read(path, log_file, first.state).events] == [3, 4]
