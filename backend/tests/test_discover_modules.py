"""모듈 등록 전 로그 루트 탐색(S15P31B107-251): 루트만 고르면 가장 최근 날짜 폴더 N개에서 모듈 후보를 찾는다."""

from pathlib import Path

import pytest

from parsing.catalog import DATE_TOKEN, DISCOVER_FILES, DISCOVER_LINES, DISCOVER_RECENT, discover_modules
from parsing.profile import ParsingProfile

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))


def write_log(path, header, count=3):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"[2026/10/06 10:00:{i % 60:02d}.000][{header}] [Submodule1] ===> Run F{i} mode.\r\n"
                            for i in range(count)), encoding="utf-8")


def make_site(base, layout):
    """layout: {날짜: {폴더(""면 날짜 폴더 바로 아래): 줄 머리 PM 이름}}"""
    for date, modules in layout.items():
        for folder, header in modules.items():
            write_log(base / date / folder / "Submodule1_10.log", header)
    return base


def test_mentor_layout_gives_folder_and_log_names_with_dates_and_evidence(tmp_path):
    base = make_site(tmp_path / "EQLog", {"20261006": {"PM1": "Module1", "PM2": "Module2"}, "20261007": {"PM1": "Module1"}})
    found = discover_modules(str(base), PROFILE)
    assert found["state"] == "found" and found["scanned_dates"] == ["20261006", "20261007"]
    pm1, pm2 = found["modules"]
    assert (pm1["folder"], pm1["path_template"], pm1["first_date"], pm1["last_date"], pm1["date_count"]) == (
        "PM1", str(base / DATE_TOKEN / "PM1"), "20261006", "20261007", 2)
    assert pm2["date_count"] == 1  # 일부 날짜에만 있는 모듈도 빠지지 않고 있는 날이 보인다
    assert pm1["log_names"] == [{"pm": "Module1", "line_count": 3,  # 폴더 이름과 로그 속 이름이 달라도 둘 다 준다
                                 "evidence": [{"source_file": f"20261007/PM1/Submodule1_10.log", "line_no": n} for n in (1, 2, 3)]}]


def test_mentor_dummy_with_files_right_under_the_date_folder_is_one_module_without_a_folder():
    base = REPO / "dummy_logs" / "dummy_logs_success"
    found = discover_modules(str(base), PROFILE)
    assert found["state"] == "found" and len(found["modules"]) == 1
    module = found["modules"][0]
    assert (module["folder"], module["path_template"]) == (None, str(base / DATE_TOKEN))
    assert [name["pm"] for name in module["log_names"]] == ["Module1"]


def test_only_the_newest_date_folders_unless_a_date_is_given(tmp_path):
    # 기간이 아니라 개수다: 날짜 사이가 몇 달 떨어져 있어도 최신 N개면 훑는다
    base = make_site(tmp_path / "EQLog", {"20250101": {"PM9": "Module9"}, "20260101": {"PM8": "Module8"},
                                          "20260601": {"PM1": "Module1"}, "20261006": {"PM1": "Module1"}})
    recent = discover_modules(str(base), PROFILE, recent=2)
    assert recent["scanned_dates"] == ["20260601", "20261006"]
    assert [m["folder"] for m in recent["modules"]] == ["PM1"] and recent["date_count"] == 4
    assert discover_modules(str(base), PROFILE, recent=3)["scanned_dates"] == ["20260101", "20260601", "20261006"]
    assert len(discover_modules(str(base), PROFILE)["scanned_dates"]) == min(4, DISCOVER_RECENT)
    old = discover_modules(str(base), PROFILE, target_date="20250101")  # 다른 날짜는 사용자가 고른다
    assert [m["folder"] for m in old["modules"]] == ["PM9"]


def test_picking_a_date_folder_uses_its_parent_as_the_root(tmp_path):
    base = make_site(tmp_path / "EQLog", {"20261006": {"PM1": "Module1"}, "20261007": {"PM2": "Module2"}})
    found = discover_modules(str(base / "20261006"), PROFILE)
    assert found["root"] == str(base) and found["scanned_dates"] == ["20261006"]
    assert [m["path_template"] for m in found["modules"]] == [str(base / DATE_TOKEN / "PM1")]


def test_states_when_there_is_nothing_to_offer(tmp_path):
    (tmp_path / "empty" / "notes").mkdir(parents=True)
    assert discover_modules(str(tmp_path / "empty"), PROFILE)["state"] == "no_dates"
    (tmp_path / "blank" / "20261006").mkdir(parents=True)
    assert discover_modules(str(tmp_path / "blank"), PROFILE)["state"] == "no_modules"
    assert discover_modules(str(tmp_path / "blank"), PROFILE, target_date="20261001")["state"] == "date_missing"
    with pytest.raises(FileNotFoundError):  # 없는 경로는 "후보 없음"이 아니라 오류다
        discover_modules(str(tmp_path / "missing"), PROFILE)


def test_files_beside_module_folders_are_not_dropped(tmp_path):
    base = make_site(tmp_path / "EQLog", {"20261006": {"": "Module0", "PM1": "Module1"}})
    found = discover_modules(str(base), PROFILE)
    assert [(m["folder"], [n["pm"] for n in m["log_names"]]) for m in found["modules"]] == [(None, ["Module0"]), ("PM1", ["Module1"])]


def test_reads_only_the_head_of_a_few_files(tmp_path):
    base = tmp_path / "EQLog"
    for i in range(DISCOVER_FILES + 3):
        write_log(base / "20261006" / "PM1" / f"Submodule{i + 1}_10.log", "Module1", count=DISCOVER_LINES * 4)
    found = discover_modules(str(base), PROFILE)
    assert found["sampled_files"] == DISCOVER_FILES and found["sampled_lines"] == DISCOVER_FILES * DISCOVER_LINES
    assert found["modules"][0]["log_names"][0]["line_count"] == DISCOVER_FILES * DISCOVER_LINES


def test_a_file_that_cannot_be_opened_is_skipped_not_the_whole_root(tmp_path, monkeypatch):
    # 설비가 지금 쓰는 날의 파일을 공유 없이 잡고 있으면 열기가 PermissionError다. 루트 전체가 '권한 없음'이 되지 않고
    # 다음 파일로 표본 수를 채운다(-265)
    base = tmp_path / "EQLog"
    for hour in range(DISCOVER_FILES + 1):
        write_log(base / "20261006" / "PM1" / f"Submodule1_{hour:02d}.log", "Module1")
    real_open = Path.open

    def locked(self, *args, **kwargs):
        if self.name == "Submodule1_00.log":
            raise PermissionError(13, "locked", str(self))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", locked)
    found = discover_modules(str(base), PROFILE)
    assert (found["state"], found["sampled_files"]) == ("found", DISCOVER_FILES)
    assert [name["pm"] for name in found["modules"][0]["log_names"]] == ["Module1"]
    assert "20261006/PM1/Submodule1_00.log" not in {e["source_file"] for e in found["modules"][0]["log_names"][0]["evidence"]}
