"""에러 분류 사전(docs/architecture/DATA_ARCHITECTURE.md 11장). 파싱 프로파일과 따로 둔다.

ERROR 줄은 에러 문장의 모양(템플릿)으로, 알람 발생 줄은 알람 ID로 사전의 패턴에 맞춘다. 사전에 없는 것은
새 패턴으로 묶어 보여 준다. 분류는 로그에 적힌 문장의 종류일 뿐 원인이 아니다. LLM 제안은 사용자가 요청할 때
AI가 새 패턴을 받아 만든다. 분석 중에는 LLM을 부르지 않는다.
"""

from typing import Dict, Iterable, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from parsing.models import EventType, ParsedEvent
from parsing.sampling import NUMBER, PATH
from parsing.validator import EXAMPLES, _fits, _generic, _parts

ID = r"^[a-z][a-z0-9_]*$"


class ErrorPattern(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID)
    category: str
    kind: Literal["error", "alarm"]
    template: Optional[str] = None  # error: 에러 문장 모양. <*>는 바뀌는 자리
    alarm_id: Optional[str] = None  # alarm: 알람 ID. 앞자리 0을 지키도록 문자열

    @model_validator(mode="after")
    def _one_key(self) -> "ErrorPattern":
        if self.kind == "error" and (not self.template or self.alarm_id is not None or _generic(_parts(self.template))):
            raise ValueError(f"{self.id}: error 패턴은 고정 글자가 있는 template만 쓴다")
        if self.kind == "alarm" and (not self.alarm_id or self.template is not None):
            raise ValueError(f"{self.id}: alarm 패턴은 alarm_id만 쓴다")
        return self


class ErrorDictionary(BaseModel):
    """승인·버전 흐름은 파싱 프로파일과 같다. 패턴은 위에서부터 처음 맞은 하나만 쓴다."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    status: Literal["draft", "validated", "approved"]
    categories: Dict[str, str] = Field(min_length=1)  # 카테고리 ID → 설명
    patterns: List[ErrorPattern]

    @property
    def version_id(self) -> str:
        return f"{self.name}-v{self.version}"

    @model_validator(mode="after")
    def _consistent(self) -> "ErrorDictionary":
        ids = [p.id for p in self.patterns]
        alarm_ids = [p.alarm_id for p in self.patterns if p.alarm_id]
        if len(ids) != len(set(ids)) or len(alarm_ids) != len(set(alarm_ids)):
            raise ValueError("패턴 id와 알람 ID는 한 번씩만 쓴다")
        unknown = sorted({p.category for p in self.patterns} - set(self.categories))
        if unknown:
            raise ValueError(f"없는 카테고리: {unknown}")
        return self


class ErrorGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["error", "alarm"]
    key: str  # 사전 패턴 id. 새 패턴이면 템플릿 후보(숫자·경로를 <*>로) 또는 알람 ID
    category: Optional[str] = None  # 새 패턴이면 비어 있다
    count: int  # 원문 줄 수. Sequence·Submodule에 같은 기록이 있으면 둘 다 센다
    text: str  # 첫 줄의 에러 문장 또는 알람 메시지
    event_ids: List[str]  # 근거 줄(앞에서 EXAMPLES개)


class ErrorReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dictionary_version: str
    total: int  # 대상 줄(ERROR, 알람 발생) 수
    known: List[ErrorGroup]
    new: List[ErrorGroup]  # 사전에 없는 것. 사용자가 요청하면 AI가 카테고리를 제안한다


def classify(events: Iterable[ParsedEvent], dictionary: ErrorDictionary) -> ErrorReport:
    """ERROR 줄과 알람 발생(ACT) 줄을 사전의 패턴과 새 패턴으로 묶는다. 알람 처리·수신(CLR·RCV)은 새 에러가 아니라 뺀다.

    ERROR 줄은 `attrs.error`(기본 프로파일의 에러 규칙이 뽑는 이름)에, 없으면 메시지 전체에 템플릿을 맞춘다.
    """
    errors = [(p, _parts(p.template)) for p in dictionary.patterns if p.kind == "error"]
    alarms = {p.alarm_id: p for p in dictionary.patterns if p.kind == "alarm"}
    groups: Dict[tuple, ErrorGroup] = {}
    total = 0
    for event in events:
        if event.event_type is EventType.ERROR:
            text = event.attrs.get("error") or event.message
            pattern = next((p for p, parts in errors if _fits(parts, text)), None)
            key = ("known", pattern.id) if pattern else ("new", "error", _template_of(text))
        elif event.event_type is EventType.ALARM_ACT and event.attrs.get("alarm_id"):
            text, alarm_id = event.attrs.get("alarm_message", ""), event.attrs["alarm_id"]
            pattern = alarms.get(alarm_id)
            key = ("known", pattern.id) if pattern else ("new", "alarm", alarm_id)
        else:
            continue
        total += 1
        group = groups.get(key)
        if group is None:
            group = groups[key] = ErrorGroup(
                kind=pattern.kind if pattern else key[1], key=key[-1], category=pattern.category if pattern else None,
                count=0, text=text, event_ids=[],
            )
        group.count += 1
        if len(group.event_ids) < EXAMPLES:
            group.event_ids.append(event.event_id)
    order = sorted(groups.items(), key=lambda kv: (-kv[1].count, kv[1].key))
    return ErrorReport(
        dictionary_version=dictionary.version_id,
        total=total,
        known=[g for k, g in order if k[0] == "known"],
        new=[g for k, g in order if k[0] == "new"],
    )


def _template_of(text: str) -> str:
    """새 패턴의 템플릿 후보. 숫자·경로를 <*>로 바꿔 값만 다른 문장을 한 묶음으로 센다."""
    return " ".join(NUMBER.sub("<*>", PATH.sub("<*>", text)).split())
