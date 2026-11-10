"""파싱 프로파일의 틀. 틀(키 이름)과 출력 어휘만 고정하고, 규칙 내용은 로그를 보고 정한다.

프로파일에는 정규식과 값 매핑만 들어간다. 코드는 들어갈 자리가 없고, 모르는 키는 거부한다.
LLM이 만든 프로파일도 같은 틀로 받는다(docs/architecture/DATA_ARCHITECTURE.md 5장).
"""

import codecs
import json
import re
from pathlib import Path
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from parsing.models import EventType, Level, ProcessType

# 이 이름으로 잡은 그룹은 ParsedEvent의 같은 이름 필드로 간다. 그 밖의 이름은 attrs에 그대로 들어간다.
RESERVED_GROUPS = frozenset({"ts", "module", "submodule", "function", "args", "status", "level"})
# 이 이름으로 잡은 그룹은 params의 한 항목이 된다.
PARAM_GROUPS = frozenset({"param_name", "param_value", "param_unit"})

SCHEMA_PATH = Path(__file__).parent / "schemas" / "parsing_profile.schema.json"


def _compile(pattern: str) -> str:
    try:
        re.compile(pattern)
    except re.error as e:
        raise ValueError(f"정규식이 컴파일되지 않는다: {pattern!r} ({e})") from e
    return pattern


class HeaderRule(BaseModel):
    """줄 머리. 이 정규식이 줄 앞부분에 맞으면 나머지가 message가 된다."""

    model_config = ConfigDict(extra="forbid")

    regex: str
    ts_format: Optional[str] = None  # datetime.strptime 형식. ts 그룹이 있으면 필요하다

    _check_regex = field_validator("regex")(_compile)

    @model_validator(mode="after")
    def _check_ts(self) -> "HeaderRule":
        if "ts" in re.compile(self.regex).groupindex and not self.ts_format:
            raise ValueError("ts 그룹이 있으면 ts_format이 있어야 한다")
        return self


class MessageRule(BaseModel):
    """메시지 규칙 하나. 위에서부터 처음 맞는 규칙 하나를 쓴다."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    regex: str
    template: str  # 변수 자리를 <*>로 쓴 메시지 모양. 공개 로그 채점(PA)과 검증기가 쓴다
    event_type: EventType
    level: Optional[Level] = None  # 없으면 로그 종류의 level_default
    param_name: Optional[str] = None  # param_name 그룹이 없을 때 쓰는 파라미터 이름

    _check_regex = field_validator("regex")(_compile)

    @model_validator(mode="after")
    def _check_param_name(self) -> "MessageRule":
        groups = re.compile(self.regex).groupindex
        if "param_value" in groups and "param_name" not in groups and not self.param_name:
            raise ValueError(f"{self.id}: param_value를 잡으면 param_name 그룹이나 param_name 값이 있어야 한다")
        return self


class LogTypeProfile(BaseModel):
    """로그 종류 하나(Sequence, Submodule, Alarm 또는 이름 붙인 범용 종류)의 규칙 세트."""

    model_config = ConfigDict(extra="forbid")

    log_type: str = Field(min_length=1)
    file_patterns: List[str] = Field(min_length=1)  # 파일 이름 정규식. hour·date 그룹으로 시각·날짜를 뽑는다
    process_file_patterns: List[str] = []  # 공정 줄이 있는 파일. 실행 색인은 이 파일만 읽는다
    encodings: List[str] = Field(default=["utf-8", "cp949"], min_length=1)  # 앞에서부터 시도한다
    header: HeaderRule
    rules: List[MessageRule] = Field(min_length=1)
    level_group: Optional[str] = None  # 로그에 레벨 글자가 있으면 그 글자를 잡는 그룹 이름
    level_map: Dict[str, Level] = {}  # level_group 글자 → 레벨
    level_default: Level = Level.INFO
    continuation: bool = False  # 줄 머리 없는 줄을 앞 기록에 붙일지
    process_type_map: Dict[str, ProcessType] = {}  # 공정 표기(submodule 그룹 값) → PROC/POST

    @field_validator("file_patterns", "process_file_patterns")
    @classmethod
    def _check_patterns(cls, patterns: List[str]) -> List[str]:
        return [_compile(p) for p in patterns]

    @field_validator("encodings")
    @classmethod
    def _check_encodings(cls, encodings: List[str]) -> List[str]:
        for name in encodings:
            try:
                codecs.lookup(name)
            except LookupError as e:
                raise ValueError(f"모르는 인코딩: {name}") from e
        return encodings

    @model_validator(mode="after")
    def _check(self) -> "LogTypeProfile":
        ids = [rule.id for rule in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.log_type}: 규칙 id가 겹친다")
        if self.level_group and not self.level_map:
            raise ValueError(f"{self.log_type}: level_group을 쓰면 level_map이 있어야 한다")
        # 엔진은 레벨 글자를 level_group으로만 읽는다. 아니면 잡은 값이 어디에도 남지 않는다(-264)
        # 엔진은 파일 이름 그룹도 줄의 기본값으로 쓴다
        regexes = [self.header.regex, *(rule.regex for rule in self.rules), *self.file_patterns, *self.process_file_patterns]
        groups = {g for rx in regexes for g in re.compile(rx).groupindex}
        if "level" in groups and self.level_group != "level":
            raise ValueError(f"{self.log_type}: level 그룹을 잡으면 level_group을 \"level\"로 두고 level_map을 둔다")
        if self.level_group and self.level_group not in groups:
            raise ValueError(f"{self.log_type}: level_group {self.level_group!r} 그룹이 줄 머리·메시지 규칙 어디에도 없다")
        return self


class ParsingProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    status: Literal["draft", "validated", "approved"]
    source: Literal["manual", "llm"]  # llm: LLM 후보를 사람이 검토·수정한 것 포함
    description: Optional[str] = None
    log_types: List[LogTypeProfile] = Field(min_length=1)

    @property
    def version_id(self) -> str:
        """ParsedEvent.profile_version에 들어가는 값."""
        return f"{self.name}-v{self.version}"

    @model_validator(mode="after")
    def _check_unique_log_types(self) -> "ParsingProfile":
        names = [t.log_type for t in self.log_types]
        if len(names) != len(set(names)):
            raise ValueError("log_type이 겹친다")
        return self


def schema_json() -> str:
    """LLM 출력 검사에 쓰는 JSON Schema."""
    return json.dumps(ParsingProfile.model_json_schema(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    # 모델을 고친 뒤 schemas/parsing_profile.schema.json을 다시 만든다: python -m parsing.profile
    SCHEMA_PATH.write_text(schema_json(), encoding="utf-8")
