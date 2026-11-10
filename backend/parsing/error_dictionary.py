"""에러 분류 사전(docs/architecture/ERROR_DICTIONARY.md, DATA_ARCHITECTURE.md 11장). 파싱 프로파일과 따로 둔다.

ERROR 줄은 에러 문장의 모양(템플릿)으로, 알람 발생 줄은 알람 ID로 사전의 패턴에 맞춘다. 사전에 없는 것은
새 패턴으로 묶어 보여 준다. 분류는 로그에 적힌 문장의 종류일 뿐 원인이 아니다. LLM 제안은 사용자가 요청할 때
AI가 새 패턴을 받아 만든다. 분석 중에는 LLM을 부르지 않는다.
어느 오류 규칙에도 안 걸렸지만 오류로 보이는 줄은 분류하지 않고 오류 후보로 따로 보인다(-210).
"""

import json
import re
from pathlib import Path
from typing import Dict, Iterable, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from parsing.models import EventType, Level, LevelSource, ParsedEvent, ParseStatus
from parsing.sampling import NUMBER, PATH
from parsing.validator import EXAMPLES, _fits, _generic, _parts

ID = r"^[a-z][a-z0-9_]*$"
SCHEMA_PATH = Path(__file__).parent / "schemas" / "error_dictionary.schema.json"
# 못 읽은 줄 중 오류 후보로 볼 낱말. 프로파일이 오류로 읽지 못한 새 형태의 오류(FATAL :, Exception …)를 드러낸다
ERROR_WORDS = re.compile(r"\b(?:error|fatal|fail(?:ed|ure)?|exception|abort(?:ed)?|fault)\b|오류|에러|실패|고장", re.IGNORECASE)


class ErrorCategory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID)
    name: str = Field(min_length=1)  # 화면에 보일 이름
    description: str = ""  # 어떤 문장을 이 분류로 묶는지


class ErrorPattern(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID)
    category: str
    kind: Literal["error", "alarm"]
    template: Optional[str] = None  # error: 에러 문장 모양. <*>는 바뀌는 자리
    alarm_id: Optional[str] = None  # alarm: 알람 ID. 앞자리 0을 지키도록 문자열
    source: Literal["manual", "llm"] = "manual"  # 사람이 넣었는지, AI 제안을 사람이 승인해 넣었는지
    note: Optional[str] = None  # 넣은 이유(AI 제안이면 그 이유)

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
    categories: List[ErrorCategory] = Field(min_length=1)
    patterns: List[ErrorPattern]

    @property
    def version_id(self) -> str:
        return f"{self.name}-v{self.version}"

    @model_validator(mode="after")
    def _consistent(self) -> "ErrorDictionary":
        ids = [p.id for p in self.patterns]
        alarm_ids = [p.alarm_id for p in self.patterns if p.alarm_id]
        category_ids = [c.id for c in self.categories]
        if len(ids) != len(set(ids)) or len(alarm_ids) != len(set(alarm_ids)) or len(category_ids) != len(set(category_ids)):
            raise ValueError("카테고리 id, 패턴 id, 알람 ID는 한 번씩만 쓴다")
        unknown = sorted({p.category for p in self.patterns} - set(category_ids))
        if unknown:
            raise ValueError(f"없는 카테고리: {unknown}")
        return self


class ErrorGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["error", "alarm"]
    key: str  # 사전 패턴 id. 새 패턴·오류 후보면 템플릿 후보(숫자·경로를 <*>로) 또는 알람 ID
    category: Optional[str] = None  # 새 패턴·오류 후보면 비어 있다
    reason: Optional[Literal["unparsed", "log_level", "error_marker"]] = None  # 미해석 / 승인 헤더 레벨 / 다른 유형 안의 명시적 오류 표식
    count: int  # 원문 줄 수. Sequence·Submodule에 같은 기록이 있으면 둘 다 센다
    text: str  # 첫 줄의 에러 문장 또는 알람 메시지
    event_ids: List[str]  # 근거 줄(앞에서 EXAMPLES개)


class ErrorReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dictionary_version: str
    total: int  # 대상 줄(ERROR, 알람 발생) 수
    known: List[ErrorGroup]
    new: List[ErrorGroup]  # 사전에 없는 것. 사용자가 요청하면 AI가 카테고리를 제안한다
    # 오류로 읽히지 않았지만 오류로 보이는 줄(total에 안 든다). 분류 대상이 아니라 프로파일 규칙을 고칠 신호다(-210)
    candidates: List[ErrorGroup] = []


def classify(events: Iterable[ParsedEvent], dictionary: ErrorDictionary) -> ErrorReport:
    """ERROR 줄과 알람 발생(ACT) 줄을 사전의 패턴과 새 패턴으로 묶는다. 알람 처리·수신(CLR·RCV)은 새 에러가 아니라 뺀다.

    ERROR 줄은 `attrs.error`(기본 프로파일의 에러 규칙이 뽑는 이름)에, 없으면 메시지 전체에 템플릿을 맞춘다.
    어느 규칙에도 안 걸린 줄 중 오류 낱말(ERROR_WORDS) 또는 헤더의 ERROR 레벨이 있는 줄과, 로그에 적힌 레벨이 ERROR인데 info로 읽힌 줄은
    오류 후보로 따로 묶는다. 이벤트 유형만 보면 프로파일이 모르는 새 형태의 오류가 보이지 않기 때문이다.
    """
    from parsing.error_signals import error_signal
    errors = [(p, _parts(p.template)) for p in dictionary.patterns if p.kind == "error"]
    alarms = {p.alarm_id: p for p in dictionary.patterns if p.kind == "alarm"}
    groups: Dict[tuple, ErrorGroup] = {}
    total = 0
    for event in events:
        pattern, reason = None, None
        if event.event_type is EventType.ERROR:
            text = event.attrs.get("error") or event.message
            pattern = next((p for p, parts in errors if _fits(parts, text)), None)
            key = ("known", pattern.id) if pattern else ("new", "error", _template_of(text))
        elif event.event_type is EventType.ALARM_ACT and event.attrs.get("alarm_id"):
            text, alarm_id = event.attrs.get("alarm_message", ""), event.attrs["alarm_id"]
            pattern = alarms.get(alarm_id)
            key = ("known", pattern.id) if pattern else ("new", "alarm", alarm_id)
        elif event.parse_status is ParseStatus.UNPARSED and (
                ERROR_WORDS.search(event.message) or event.attrs.get('observed_header_level') == Level.ERROR.value):
            text = event.message
            reason = 'unparsed' if ERROR_WORDS.search(event.message) else 'log_level'
        elif event.event_type is EventType.INFO and event.level is Level.ERROR and event.level_source is LevelSource.LOG:
            text, reason = event.message, "log_level"
        elif error_signal(event.message, event_type=event.event_type, attrs=event.attrs):
            text, reason = event.message, 'log_level' if event.attrs.get('observed_header_level') == 'ERROR' else 'error_marker'
        else:
            continue
        if reason:
            key = ("candidate", reason, _template_of(text))
        else:
            total += 1
        group = groups.get(key)
        if group is None:
            group = groups[key] = ErrorGroup(
                kind=pattern.kind if pattern else ("error" if reason else key[1]), key=key[-1],
                category=pattern.category if pattern else None, reason=reason, count=0, text=text, event_ids=[],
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
        candidates=[g for k, g in order if k[0] == "candidate"],
    )


def _template_of(text: str) -> str:
    """새 패턴의 템플릿 후보. 숫자·경로를 <*>로 바꿔 값만 다른 문장을 한 묶음으로 센다."""
    return " ".join(NUMBER.sub("<*>", PATH.sub("<*>", text)).split())


def schema_json() -> str:
    """사전 파일과 AI 제안 출력 검사에 쓰는 JSON Schema."""
    return json.dumps(ErrorDictionary.model_json_schema(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    # 모델을 고친 뒤 schemas/error_dictionary.schema.json을 다시 만든다: python -m parsing.error_dictionary
    SCHEMA_PATH.write_text(schema_json(), encoding="utf-8")
