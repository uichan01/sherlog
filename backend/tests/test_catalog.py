import os
import shutil
import stat
import time
from datetime import datetime
from pathlib import Path

import pytest
from parsing import catalog

from parsing.catalog import (QUICK_MAX_FILES, files_in_range, index_day, index_processes, list_dates, list_files,
                             os_path, plain_path, quick_check_files, root_dir, summarize_day)
from parsing.models import PROCESS_EVENTS, EventType, LogFile
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json(
    (REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8")
)
TEMPLATE = str(REPO / "dummy_logs" / "dummy_logs_error" / "{날짜}")


@pytest.fixture
def no_content_reads(monkeypatch):
    """파일 내용을 읽으려 하면 실패하게 만든다."""

    def refuse(*args, **kwargs):
        raise AssertionError("목록 단계에서 파일 내용을 읽었다")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    monkeypatch.setattr(Path, "read_text", refuse)
    monkeypatch.setattr(Path, "open", refuse)


def test_dates_come_from_folder_names():
    assert list_dates(TEMPLATE) == ["20261006", "20261007"]


def test_template_needs_the_date_slot():
    with pytest.raises(ValueError):
        list_dates(str(REPO / "dummy_logs"))


def test_listing_reads_names_only(no_content_reads):
    files = list_files(TEMPLATE, "20261006", PROFILE, "Module1")
    by_name = {Path(f.source_file).name: f for f in files}
    assert len(files) == len(list((REPO / "dummy_logs" / "dummy_logs_error" / "20261006").iterdir()))
    proc = by_name["FUNC_FNC_PROC_18.log"]
    assert (proc.source_file, proc.log_type, proc.is_process_file, proc.hour) == ("20261006/FUNC_FNC_PROC_18.log", "submodule", True, 18)
    sub = by_name["Submodule13_18.log"]
    assert (sub.log_type, sub.is_process_file) == ("submodule", False)
    assert by_name["sequence_18.log"].log_type == "sequence"
    assert all(f.log_type is not None for f in files)


def test_alarm_template_points_at_one_file_per_day(tmp_path):
    (tmp_path / "Alarm").mkdir()
    (tmp_path / "Alarm" / "20261009.log").write_bytes(b"x\r\n")
    (tmp_path / "Alarm" / "readme.txt").write_bytes(b"x")
    template = str(tmp_path / "Alarm" / "{날짜}.log")
    assert list_dates(template) == ["20261009"]
    (f,) = list_files(template, "20261009", PROFILE, "alarm")
    assert (f.source_file, f.log_type, f.hour, f.is_process_file) == ("20261009.log", "alarm", None, False)


def test_unreachable_root_is_an_error_not_an_empty_day(tmp_path):
    # 없는 드라이브·끊긴 공유 폴더를 "로그 없음"으로 보이면 안 된다. 그날 폴더만 없는 것은 로그가 없는 날이다
    (tmp_path / "20261006").mkdir()
    assert list_files(str(tmp_path / "{날짜}"), "20261007", PROFILE, "Module1") == []
    missing = str(tmp_path / "gone" / "{날짜}")
    with pytest.raises(FileNotFoundError):
        list_dates(missing)
    with pytest.raises(FileNotFoundError):
        list_files(missing, "20261006", PROFILE, "Module1")


@pytest.mark.parametrize("error, listed", [(FileNotFoundError, ["20261006/Submodule1_10.log"]), (PermissionError, None)])
def test_file_that_vanishes_while_listing_is_skipped(tmp_path, monkeypatch, error, listed):
    # 열거한 뒤 stat 전에 지워진 파일(로그 정리·이동, 끊긴 링크) 하나로 그날 목록 전체가 "경로 없음"이 되면 안 된다.
    # 사라진 것이 아닌 오류는 그대로 올린다. 부분 목록을 성공처럼 보이면 근거 파일이 경고 없이 빠진다
    day = tmp_path / "20261006"
    day.mkdir()
    for name in ("Submodule1_10.log", "Submodule2_10.log"):
        (day / name).write_bytes(b"x\r\n")

    def answer(entry, follow_symlinks):
        if entry.name == "Submodule2_10.log":
            raise error(entry.path)
        return entry.stat(follow_symlinks=follow_symlinks)

    _entries_answer(monkeypatch, answer)
    if listed is None:
        with pytest.raises(error):
            list_files(str(tmp_path / "{날짜}"), "20261006", PROFILE, "Module1")
    else:
        assert [f.source_file for f in list_files(str(tmp_path / "{날짜}"), "20261006", PROFILE, "Module1")] == listed


def test_month_calendar_checks_only_that_months_dates(tmp_path, monkeypatch):
    # -549: 공유 경로에서는 날짜 폴더 stat 하나가 수~수십 ms다. 한 달 달력이 2년 치 날짜를 모두 stat하면 5초를 넘는다
    for date in ("20261006", "20261031", "20261101", "20251006"):
        (tmp_path / date / "PM1").mkdir(parents=True)
    template = str(tmp_path / "{날짜}" / "PM1")
    checked = []
    real_stat = Path.stat

    def counted(self, *args, **kwargs):
        checked.append(self.parent.name)
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", counted)
    assert list_dates(template, "202610") == ["20261006", "20261031"]
    assert set(checked) - {tmp_path.name, tmp_path.parent.name} <= {"20261006", "20261031"}
    assert list_dates(template) == ["20251006", "20261006", "20261031", "20261101"]


def test_only_recently_written_files_are_asked_for_their_size(tmp_path, monkeypatch):
    # -510·-550: Windows 폴더 목록은 설비가 열어 둔 파일의 크기를 닫힐 때까지 옛 값으로 준다(실측 51,000 → 실제 58,000).
    # 그 값이면 읽을 때 SOURCE_CHANGED로 작업이 실패한다. 날짜와 상관없이 최근 2시간 안에 바뀐 파일만 따로 묻는다.
    # 어제 폴더 전체를 묻던 때는 Wi-Fi 공유에서 2천 개에 15초~2분이 걸렸다
    day = tmp_path / datetime.now().strftime("%Y%m%d")
    day.mkdir()
    for name in ("Submodule1_10.log", "Submodule2_10.log"):
        (day / name).write_bytes(b"x" * 100)
    old = time.time() - catalog.RECENT_WRITE_S - 60
    os.utime(day / "Submodule1_10.log", (old, old))

    def stale(entry, follow_symlinks):  # 폴더 목록이 옛 크기 1을 준다고 친다(수정 시각은 그대로)
        real = entry.stat(follow_symlinks=follow_symlinks)
        return os.stat_result((stat.S_IFREG | 0o644, 0, 0, 1, 0, 0, 1, int(real.st_atime), int(real.st_mtime), int(real.st_ctime)))

    _entries_answer(monkeypatch, stale)
    sizes = {f.source_file.split("/")[-1]: f.size for f in list_files(str(tmp_path / "{날짜}"), day.name, PROFILE, "Module1")}
    assert sizes == {"Submodule1_10.log": 1, "Submodule2_10.log": 100}  # 오래된 파일은 폴더 목록 값, 최근 파일은 실제 크기


def _entries_answer(monkeypatch, answer):
    """목록이 폴더 항목(DirEntry)에서 받는 stat을 answer(진짜 항목, follow_symlinks)의 값으로 바꾼다(-510)."""
    real_scandir = os.scandir

    class Entry:
        def __init__(self, entry):
            self.name, self.path, self._entry = entry.name, entry.path, entry

        def is_symlink(self):
            return False

        def stat(self, *, follow_symlinks=True):
            return answer(self._entry, follow_symlinks)

    class Scan:
        def __init__(self, path):
            self.inner = real_scandir(path)

        def __enter__(self):
            return (Entry(e) for e in self.inner)

        def __exit__(self, *exc):
            self.inner.close()

    monkeypatch.setattr(catalog.os, "scandir", Scan)


def test_link_pointing_outside_the_root_is_refused(tmp_path):
    # -510: 파일마다 resolve하지 않는 대신 링크 파일만 따라간다. 기준 폴더 밖을 가리키면 목록 전체를 거부한다
    root, outside = tmp_path / "logs", tmp_path / "secret"
    (root / "20261006").mkdir(parents=True)
    outside.mkdir()
    (outside / "Submodule1_10.log").write_bytes(b"x\r\n")
    (root / "20261006" / "Submodule2_10.log").write_bytes(b"x\r\n")
    try:
        os.symlink(outside / "Submodule1_10.log", root / "20261006" / "Submodule1_10.log")
    except (OSError, NotImplementedError):
        pytest.skip("이 환경은 심볼릭 링크를 만들 수 없다")
    with pytest.raises(PermissionError):
        list_files(str(root / "{날짜}"), "20261006", PROFILE, "Module1")
    inside = root / "20261006" / "Submodule3_10.log"
    os.symlink(root / "20261006" / "Submodule2_10.log", inside)
    (root / "20261006" / "Submodule1_10.log").unlink()
    assert [f.source_file for f in list_files(str(root / "{날짜}"), "20261006", PROFILE, "Module1")] == [
        "20261006/Submodule2_10.log", "20261006/Submodule3_10.log"]


def test_file_name_with_an_hour_outside_the_day_is_an_unknown_file(tmp_path):
    # 기본 submodule 이름 규칙은 대문자로 시작해 _두자리.log로 끝나는 모든 파일에 맞는다. Heater_32.log 하나로 그날 목록 전체가
    # ValidationError로 끝나면 안 된다. 종류 모름으로 남아 날짜 요약·검증 보고서에 이름이 보인다(-265)
    day = tmp_path / "20261006"
    day.mkdir()
    for name in ("sequence_09.log", "Heater_32.log", "Heater_09.log"):
        (day / name).write_bytes(b"x\r\n")
    files = list_files(str(tmp_path / "{날짜}"), "20261006", PROFILE, "Module1")
    assert [(f.source_file, f.log_type, f.hour) for f in files] == [
        ("20261006/Heater_09.log", "submodule", 9), ("20261006/Heater_32.log", None, None), ("20261006/sequence_09.log", "sequence", 9)]


def test_date_slot_inside_a_folder_name(tmp_path):
    for name in ["log_20261006", "log_20261007", "log_x", "other_20261008"]:
        (tmp_path / name / "PM1").mkdir(parents=True)
    template = str(tmp_path / "log_{날짜}" / "PM1")
    assert list_dates(template) == ["20261006", "20261007"]
    assert plain_path(root_dir(template)) == tmp_path


@pytest.mark.skipif(os.name != "nt", reason="Windows 경로 길이 한도(MAX_PATH 260자)에만 있는 문제다")
def test_files_past_the_windows_path_limit_are_listed_and_read(tmp_path):
    # -475: 설비 PC는 긴 경로 설정이 꺼져 있다. 접두사 없이 stat하면 260자를 넘는 파일이 지워진 파일처럼 목록에서 경고 없이 빠졌다
    root = tmp_path / ("a" * 100) / ("b" * 100)
    day = os_path(str(root / "20261006"))
    day.mkdir(parents=True)
    (day / "sequence_09.log").write_bytes(b"x\r\n")
    template = str(root / "{날짜}")
    try:
        assert len(str(root / "20261006" / "sequence_09.log")) > 260
        assert list_dates(template) == ["20261006"]
        (f,) = list_files(template, "20261006", PROFILE, "Module1")
        assert (f.source_file, f.log_type) == ("20261006/sequence_09.log", "sequence")
        assert (root_dir(template) / f.source_file).read_bytes() == b"x\r\n"
    finally:
        shutil.rmtree(os_path(str(tmp_path / ("a" * 100))))  # pytest 정리는 접두사 없이 지우다 긴 경로에서 실패한다


def test_index_reads_only_process_files(monkeypatch):
    files = list_files(TEMPLATE, "20261006", PROFILE, "Module1")
    read = []
    original = Path.open

    def recording(self, *args, **kwargs):
        read.append(self.name)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", recording)
    events = [e for r in index_processes(TEMPLATE, files, PROFILE, pm="Module1") for e in r.events]
    assert read and all(name.startswith("FUNC_FNC_") for name in read)
    assert events and all(e.event_type in PROCESS_EVENTS for e in events)


def test_index_keeps_state_and_stats_of_the_whole_file():
    # process_index 작업도 log_file을 ③과 똑같이 채운다(ERD 테이블 정의서 4장)
    files = [f for f in list_files(TEMPLATE, "20261006", PROFILE, "Module1") if f.is_process_file]
    reads = index_processes(TEMPLATE, files, PROFILE, pm="Module1")
    assert [r.state.source_file for r in reads] == [f.source_file for f in files] and reads
    for r, f in zip(reads, files):
        lines = (root_dir(TEMPLATE) / f.source_file).read_bytes().count(b"\n")
        assert r.stats.total == r.state.line_count == lines > len(r.events)
        assert (r.state.size, r.state.read_offset, r.state.pm) == (f.size, f.size, "Module1")


def test_day_summary_has_file_count_period_and_recipes():
    files = list_files(TEMPLATE, "20261006", PROFILE, "Module1")
    events = [e for r in index_processes(TEMPLATE, files, PROFILE, pm="Module1") for e in r.events]
    summary = summarize_day("20261006", files, events)
    runs = [e for e in events if e.event_type is EventType.PROCESS_RUN]
    assert summary.file_count == len(files) and summary.unknown_files == []
    assert summary.recipes == sorted({e.attrs["recipe"] for e in runs}) and summary.recipes
    assert (summary.first_ts, summary.last_ts) == (min(e.ts for e in events), max(e.ts for e in events))


RUN = ("[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]DUMMYLOT002_PJ3@261006234000/Module1/RUN/Process/Module1/Process/"
       "TEST/{}.rcp DUMMYLOT002.B01 DUMMYLOT002 5 mode.")
STEP = "===> [FUNC_FNC_PROC] Run 1 Step [Etch] Process."
END = "[FUNC_FNC_PROC] ===> End  mode [SUCCESS]"


@pytest.fixture
def midnight(tmp_path):
    """23:40에 시작해 다음 날 00:20에 끝나는 공정과, 다음 날 00:30에 시작한 공정. 경로 틀을 돌려준다."""
    lines = {
        "20261006/FUNC_FNC_PROC_23.log": [("2026/10/06 23:40:00.000", RUN.format("NIGHT_RCP")), ("2026/10/06 23:41:00.000", STEP)],
        "20261007/FUNC_FNC_PROC_00.log": [("2026/10/07 00:20:00.000", END), ("2026/10/07 00:30:00.000", RUN.format("NEXT_RCP")),
                                          ("2026/10/07 00:35:00.000", END)],
        "20261006/Submodule1_22.log": [], "20261006/Submodule1_23.log": [],
        "20261007/Submodule1_00.log": [], "20261007/Submodule1_01.log": [], "20261007/notes.txt": [],
        "Alarm/20261006.log": [], "Alarm/20261007.log": [], "Alarm/20261008.log": [],
    }
    for name, rows in lines.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(f"[{ts}][Module1] (  991-I-Func_code.cpp      ) {msg}\r\n" for ts, msg in rows), encoding="utf-8")
    return str(tmp_path / "{날짜}")


def test_day_index_keeps_only_processes_that_start_that_day(midnight):
    reads = index_day(midnight, "20261006", PROFILE, "Module1", pm="Module1")
    events = [(e.ts, e.event_type) for r in reads for e in r.events]
    # 자정을 넘긴 공정의 End는 다음 날 파일에서 가져오고, 다음 날 시작한 공정은 넣지 않는다
    assert events == [("2026-10-06T23:40:00.000", EventType.PROCESS_RUN), ("2026-10-06T23:41:00.000", EventType.STEP_RUN),
                      ("2026-10-07T00:20:00.000", EventType.PROCESS_END)]
    assert [r.state.source_file for r in reads] == ["20261006/FUNC_FNC_PROC_23.log", "20261007/FUNC_FNC_PROC_00.log"]
    summary = summarize_day("20261006", [], [e for r in reads for e in r.events])
    assert (summary.recipes, summary.last_ts) == (["NIGHT_RCP"], "2026-10-07T00:20:00.000")
    # 다음 날 색인에서는 앞 공정의 End가 빠진다
    assert [e.ts for r in index_day(midnight, "20261007", PROFILE, "Module1", pm="Module1") for e in r.events] == [
        "2026-10-07T00:30:00.000", "2026-10-07T00:35:00.000"]


def test_range_files_cross_midnight_and_include_each_days_alarm(midnight):
    names = lambda files: [f.source_file for f in files]
    start, end = "2026-10-06T23:40:00.000", "2026-10-07T00:20:00.000"
    # 종류를 모르는 파일(notes.txt)은 시간을 모르므로 날짜로 넣는다. ③은 읽지 않고 실패로 알린다
    assert names(files_in_range(midnight, start, end, PROFILE, "Module1")) == [
        "20261006/FUNC_FNC_PROC_23.log", "20261006/Submodule1_23.log", "20261007/FUNC_FNC_PROC_00.log", "20261007/Submodule1_00.log",
        "20261007/notes.txt"]
    assert summarize_day("20261007", list_files(midnight, "20261007", PROFILE, "Module1"), []).unknown_files == ["20261007/notes.txt"]
    alarm = midnight.replace("{날짜}", "Alarm/{날짜}.log")
    assert names(files_in_range(alarm, start, end, PROFILE, "alarm")) == ["20261006.log", "20261007.log"]
    # 끝이 정시에 걸리면 그 시간 파일도 넣는다
    assert "20261007/Submodule1_00.log" in names(files_in_range(midnight, start, "2026-10-07T00:00:00.000", PROFILE, "Module1"))
    with pytest.raises(ValueError):
        files_in_range(midnight, end, start, PROFILE, "Module1")


def quick_file(name, size, log_type="submodule"):
    return LogFile(source_root="Module1", source_file=f"20261006/{name}", date="20261006", log_type=log_type, size=size, mtime=0)


def test_quick_check_takes_the_largest_file_of_each_name_group():
    files = [quick_file("FUNC_FNC_PROC_18.log", 10), quick_file("Submodule1_16.log", 5), quick_file("Submodule2_16.log", 9),
             quick_file("sequence_16.log", 3, "sequence"), quick_file("notes.txt", 1, None), quick_file("sequence_17.log", 3, "sequence")]
    picked = [f.source_file.removeprefix("20261006/") for f in quick_check_files(files)]
    # 공정 파일과 Submodule 묶음의 가장 큰 파일, 같은 크기면 앞선 파일, 종류를 모르는 파일은 모두(목록 순서 그대로)
    assert picked == ["FUNC_FNC_PROC_18.log", "Submodule2_16.log", "sequence_16.log", "notes.txt"]


def test_quick_check_caps_files_per_type_taking_the_biggest_groups():
    files = [quick_file(f"Name{chr(65 + i)}_10.log", 1) for i in range(QUICK_MAX_FILES + 5)]  # 숫자를 떼도 다른 이름 묶음들
    files += [quick_file(f"Busy_{h:02d}.log", 1) for h in range(3)]  # 파일이 가장 많은 묶음은 꼭 들어간다
    picked = quick_check_files(files)
    assert len(picked) == QUICK_MAX_FILES and any(f.source_file.endswith("Busy_00.log") for f in picked)
