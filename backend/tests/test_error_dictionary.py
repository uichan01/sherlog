from pathlib import Path

import pytest
from pydantic import ValidationError

from parsing.catalog import list_dates, list_files, root_dir
from parsing.error_dictionary import SCHEMA_PATH, ErrorDictionary, classify, schema_json
from parsing.models import EventType, Level, LevelSource, LogFile, ParsedEvent, ParseStatus
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, parse_files

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json((REPO / "backend/parsing/profiles/dummy_etch.json").read_text(encoding="utf-8"))
DICTIONARY_PATH = REPO / "backend/parsing/dictionaries/dummy_errors.json"
DICTIONARY = ErrorDictionary.model_validate_json(DICTIONARY_PATH.read_text(encoding="utf-8"))
ALARM = REPO / "dummy_logs" / "Alarm log format.txt"
HEAD = b"[2026/10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) "


def events_of(jobs):
    events = []
    for result in parse_files(jobs, PROFILE):
        assert result.error is None, result.error
        events += result.read.events
    return events


def dummy_jobs():
    jobs = []
    for folder in ("dummy_logs_success", "dummy_logs_error"):
        template = str(REPO / "dummy_logs" / folder / "{날짜}")
        for date in list_dates(template):
            jobs += [FileJob(root_dir(template) / f.source_file, f, pm="Module1")
                     for f in list_files(template, date, PROFILE, "Module1") if f.log_type]
    return jobs


def test_starter_dictionary_knows_every_dummy_error_and_scams_alarm():
    alarm = FileJob(ALARM, LogFile(source_root="alarm", source_file=ALARM.name, date="20261009", log_type="alarm", size=0, mtime=0))
    report = classify(events_of(dummy_jobs() + [alarm]), DICTIONARY)
    assert report.dictionary_version == "dummy-errors-v1"
    assert not [g for g in report.new if g.kind == "error"]  # ERROR 문장은 모두 사전에 있다
    assert {g.key for g in report.known if g.kind == "alarm"} == {
        "submodule_warning", "leak_rate_warning", "rf_hardware_interlock", "dechuck_confirm"}
    # 멘토 생성기는 로그 안 알람 ID를 발생마다 난수로 만든다(log_gen.py:448). 실제 SCAMS처럼 같은 알람이 같은 ID가 아니라 모두 새 패턴이다
    in_log = [g for g in report.new if g.kind == "alarm"]
    assert len(in_log) == 19 and all(g.count == 1 for g in in_log)
    assert sum(g.count for g in report.known + report.new) == report.total
    timeout = next(g for g in report.known if g.key == "timeout_occurred")
    assert timeout.category == "timeout" and timeout.text.startswith("Timeout occurred (") and len(timeout.event_ids) == 3


def test_unseen_error_and_alarm_become_new_patterns(tmp_path):
    path = tmp_path / "Submodule98_18.log"
    lines = [b"ERROR : Pump Overload (code 17)", b"ERROR : Pump Overload (code 23)", b"ERROR : Timeout Error",
             b"ALARM OCCURRED : [5201] Value Interlock"]
    path.write_bytes(b"".join(HEAD + line + b"\r\n" for line in lines))
    job = FileJob(path, LogFile(source_root="Module1", source_file=f"20261006/{path.name}", date="20261006", hour=18,
                                log_type="submodule", size=0, mtime=0), pm="Module1")
    report = classify(events_of([job]), DICTIONARY)
    assert [(g.key, g.category, g.count) for g in report.known] == [("timeout_error", "timeout", 1)]
    assert [(g.kind, g.key, g.category, g.count, g.text) for g in report.new] == [
        ("error", "Pump Overload (code <*>)", None, 2, "Pump Overload (code 17)"),  # 값만 다른 문장은 한 묶음
        ("alarm", "5201", None, 1, "Value Interlock"),
    ]
    assert report.new[0].event_ids == ["Module1/20261006/Submodule98_18.log:1", "Module1/20261006/Submodule98_18.log:2"]


@pytest.mark.parametrize("change", [
    lambda d: d["patterns"].append(dict(d["patterns"][0])),  # 같은 id
    lambda d: d["patterns"][0].update(category="nowhere"),
    lambda d: d["patterns"][0].update(template="<*>"),  # 아무 문장에나 맞는다
    lambda d: d["patterns"][-1].update(template="x"),  # 알람에 템플릿
    lambda d: d["categories"].append(dict(d["categories"][0])),  # 같은 카테고리 id
    lambda d: d["categories"][0].update(name=""),  # 화면에 보일 이름이 없다
])
def test_inconsistent_dictionary_is_rejected(change):
    import json
    data = json.loads(DICTIONARY_PATH.read_text(encoding="utf-8"))
    change(data)
    with pytest.raises(ValidationError):
        ErrorDictionary.model_validate(data)


def test_error_like_lines_the_profile_does_not_read_become_candidates(tmp_path):
    # 규칙에 안 걸린 새 형태의 오류는 오류 이벤트가 아니어서 사전이 보지 못했다. 분류하지 않고 오류 후보로 드러낸다(-210)
    path = tmp_path / "Submodule98_18.log"
    lines = [b"ERROR : Sensor Read Error", b"FATAL : Chamber Door Open", b"FATAL : Chamber Door Open",
             b"Exception occurred while reading flow 12", b"chamber idle for 30 s"]
    path.write_bytes(b"".join(HEAD + line + b"\r\n" for line in lines))
    job = FileJob(path, LogFile(source_root="Module1", source_file=f"20261006/{path.name}", date="20261006", hour=18,
                                log_type="submodule", size=0, mtime=0), pm="Module1")
    report = classify(events_of([job]), DICTIONARY)
    assert report.total == 1 and [g.key for g in report.known] == ["sensor_read_error"] and report.new == []
    assert [(g.key, g.reason, g.count) for g in report.candidates] == [
        ("FATAL : Chamber Door Open", "unparsed", 2),
        ("Exception occurred while reading flow <*>", "unparsed", 1),
    ]  # 오류 낱말이 없는 못 읽은 줄(chamber idle …)은 후보가 아니다


def test_info_line_logged_as_error_is_a_candidate():
    # 레벨 글자가 있는 로그에서 ERROR로 찍혔는데 일반 규칙이 info로 읽은 줄
    def event(level, source, line):
        return ParsedEvent(event_id=f"app/a.log:{line}", source_root="app", source_file="a.log", line_no=line,
                           byte_offset=0, log_type="app", event_type=EventType.INFO, level=level, level_source=source,
                           message="disk quota exceeded 91", parse_status=ParseStatus.OK, profile_version="p-v1")
    report = classify([event(Level.ERROR, LevelSource.LOG, 1), event(Level.ERROR, LevelSource.RULE, 2),
                       event(Level.INFO, LevelSource.LOG, 3)], DICTIONARY)
    assert [(g.key, g.reason, g.event_ids) for g in report.candidates] == [("disk quota exceeded <*>", "log_level", ["app/a.log:1"])]
    assert report.total == 0


def test_committed_schema_matches_model():
    assert SCHEMA_PATH.read_text(encoding="utf-8") == schema_json()
