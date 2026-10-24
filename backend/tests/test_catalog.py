from pathlib import Path

import pytest

from parsing.catalog import index_processes, list_dates, list_files, root_dir, summarize_day
from parsing.models import PROCESS_EVENTS, EventType
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json(
    (REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8")
)
TEMPLATE = str(REPO / "dummy log" / "dummy_logs_error" / "{날짜}")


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
        list_dates(str(REPO / "dummy log"))


def test_listing_reads_names_only(no_content_reads):
    files = list_files(TEMPLATE, "20261006", PROFILE, "Module1")
    by_name = {Path(f.source_file).name: f for f in files}
    assert len(files) == len(list((REPO / "dummy log" / "dummy_logs_error" / "20261006").iterdir()))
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


def test_date_slot_inside_a_folder_name(tmp_path):
    for name in ["log_20261006", "log_20261007", "log_x", "other_20261008"]:
        (tmp_path / name / "PM1").mkdir(parents=True)
    template = str(tmp_path / "log_{날짜}" / "PM1")
    assert list_dates(template) == ["20261006", "20261007"]
    assert root_dir(template) == tmp_path


def test_index_reads_only_process_files(monkeypatch):
    files = list_files(TEMPLATE, "20261006", PROFILE, "Module1")
    read = []
    original = Path.open

    def recording(self, *args, **kwargs):
        read.append(self.name)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", recording)
    events = index_processes(TEMPLATE, files, PROFILE, pm="Module1")
    assert read and all(name.startswith("FUNC_FNC_") for name in read)
    assert events and all(e.event_type in PROCESS_EVENTS for e in events)
    assert [e.ts for e in events] == sorted(e.ts for e in events)


def test_day_summary_has_file_count_period_and_recipes():
    files = list_files(TEMPLATE, "20261006", PROFILE, "Module1")
    events = index_processes(TEMPLATE, files, PROFILE, pm="Module1")
    summary = summarize_day("20261006", files, events)
    runs = [e for e in events if e.event_type is EventType.PROCESS_RUN]
    assert summary.file_count == len(files)
    assert summary.recipes == sorted({e.attrs["recipe"] for e in runs}) and summary.recipes
    assert summary.first_ts == events[0].ts and summary.last_ts == events[-1].ts
