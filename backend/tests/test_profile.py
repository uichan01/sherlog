import copy

import pytest
from pydantic import ValidationError

from parsing.profile import SCHEMA_PATH, ParsingProfile, schema_json

# 더미 Submodule 로그 줄 머리와 규칙 두 개만 담은 작은 프로파일
VALID = {
    "name": "dummy-etch",
    "version": 1,
    "status": "draft",
    "source": "manual",
    "log_types": [
        {
            "log_type": "submodule",
            "file_patterns": [r"^Submodule\d+_(?P<hour>\d{2})\.log$", r"^FUNC_FNC_(?:PROC|POST)_(?P<hour>\d{2})\.log$"],
            "process_file_patterns": [r"^FUNC_FNC_(?:PROC|POST)_(?P<hour>\d{2})\.log$"],
            "header": {
                "regex": r"^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\]\s+\(\s*(?P<src>[^)]+?)\s*\)\s+",
                "ts_format": "%Y/%m/%d %H:%M:%S.%f",
            },
            "rules": [
                {
                    "id": "runtime",
                    "regex": r"^Runtime is (?P<param_value>[\d.]+)\((?P<param_unit>\w+)\)$",
                    "template": "Runtime is <*>(<*>)",
                    "event_type": "runtime",
                    "level": "DEBUG",
                    "param_name": "runtime",
                },
                {
                    "id": "function_end",
                    "regex": r"^\[(?P<submodule>\w+)\] ===> End (?P<function>\w+) mode \[(?P<status>\w+)\]$",
                    "template": "[<*>] ===> End <*> mode [<*>]",
                    "event_type": "function_end",
                },
            ],
            "process_type_map": {"FUNC_FNC_PROC": "PROC", "FUNC_FNC_POST": "POST"},
        }
    ],
}


def changed(path, value):
    """VALID를 복사해 path 위치의 값을 바꾼다. value가 None이면 그 키를 지운다."""
    profile = copy.deepcopy(VALID)
    target = profile
    for key in path[:-1]:
        target = target[key]
    if value is None:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return profile


def test_valid_profile_passes_and_names_its_version():
    profile = ParsingProfile.model_validate(VALID)
    assert profile.version_id == "dummy-etch-v1"
    assert profile.log_types[0].encodings == ["utf-8", "cp949"]


@pytest.mark.parametrize(
    "path, value",
    [
        (["log_types", 0, "rules", 0, "regex"], r"^Runtime is ([\d.]+"),  # 정규식 컴파일 실패
        (["log_types", 0, "header", "regex"], r"^\[(?P<ts>[^\]]+"),
        (["log_types", 0, "file_patterns"], [r"^Submodule(\d+_.log$"]),
        (["log_types", 0, "rules", 0, "event_type"], "shell_command"),  # 목록에 없는 이벤트 유형
        (["log_types", 0, "rules", 0, "level"], "FATAL"),
        (["log_types", 0, "rules", 0, "python"], "import os; os.system('del *')"),  # 코드를 넣으려는 키
        (["log_types", 0, "script"], "rm -rf /"),
        (["log_types", 0, "rules", 1, "id"], "runtime"),  # 규칙 id 겹침
        (["log_types", 0, "header", "ts_format"], None),  # ts 그룹이 있는데 시각 형식이 없음
        (["log_types", 0, "rules"], []),
        (["log_types", 0, "rules", 0, "template"], None),  # 템플릿 없음
        (["log_types", 0, "level_group"], "lvl"),  # level_map 없이 level_group만 있음
        (["log_types", 0, "encodings"], ["utf-8", "euc-kr2"]),  # 없는 인코딩 이름
        (["log_types", 0, "rules", 0, "param_name"], None),  # 값은 잡는데 파라미터 이름이 없음
        (["status"], "approved_by_llm"),
        (["version"], 0),
    ],
)
def test_broken_profiles_are_rejected(path, value):
    with pytest.raises(ValidationError):
        ParsingProfile.model_validate(changed(path, value))


@pytest.mark.parametrize("group, level_group, ok", [
    ("level", "level", True),
    ("level", None, False),  # level 그룹만 잡으면 엔진이 읽지 않아 값이 어디에도 남지 않는다(-264)
    ("level", "src", False),  # 다른 그룹을 level_group으로 두어도 level 값은 버려진다
    ("lv", "lvl", False),  # level_group이 정규식에 없는 이름이면 모든 줄이 규칙 레벨이 된다
])
def test_level_values_that_would_be_dropped_are_rejected(group, level_group, ok):
    profile = changed(["log_types", 0, "header", "regex"], rf"^\[(?P<ts>[^\]]+)\]\[(?P<{group}>[A-Z])\]\s+(?P<src>\S+)\s+")
    profile["log_types"][0].update(level_group=level_group, level_map={"E": "ERROR"})
    if ok:
        ParsingProfile.model_validate(profile)
    else:
        with pytest.raises(ValidationError):
            ParsingProfile.model_validate(profile)


def test_duplicate_log_types_are_rejected():
    profile = copy.deepcopy(VALID)
    profile["log_types"].append(copy.deepcopy(profile["log_types"][0]))
    with pytest.raises(ValidationError):
        ParsingProfile.model_validate(profile)


def test_committed_schema_matches_model():
    # 다르면 backend에서 `python -m parsing.profile`로 다시 만든다
    assert SCHEMA_PATH.read_text(encoding="utf-8") == schema_json()
