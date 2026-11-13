"""DATA 출력 형식. BE·AI는 이 모델만 보고 동작한다(docs/architecture/DATA_ARCHITECTURE.md 6장)."""

from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 로그에 찍힌 그대로의 현지 시각. 시간대를 붙이지 않는다.
TS_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?$"


class EventType(str, Enum):
    PROCESS_RUN = "process_run"
    PROCESS_END = "process_end"
    PROCESS_RESULT = "process_result"
    PROCESS_NOTE = "process_note"
    STEP_RUN = "step_run"
    FUNCTION_RUN = "function_run"
    FUNCTION_END = "function_end"
    SUBFUNCTION_START = "subfunction_start"
    SUBFUNCTION_END = "subfunction_end"
    RUNTIME = "runtime"
    PARAM = "param"
    ERROR = "error"
    ALARM_ACT = "alarm_act"
    ALARM_CLR = "alarm_clr"
    ALARM_RCV = "alarm_rcv"
    INFO = "info"


# process_type은 이 유형에만 붙는다.
PROCESS_EVENTS = frozenset(
    {
        EventType.PROCESS_RUN,
        EventType.PROCESS_END,
        EventType.PROCESS_RESULT,
        EventType.PROCESS_NOTE,
        EventType.STEP_RUN,
    }
)


class ProcessType(str, Enum):
    PROC = "PROC"
    POST = "POST"


class Level(str, Enum):
    ERROR = "ERROR"
    WARN = "WARN"
    INFO = "INFO"
    DEBUG = "DEBUG"


class LevelSource(str, Enum):
    RULE = "rule"  # 프로파일 규칙으로 붙였다
    LOG = "log"  # 로그에 찍혀 있었다


class ParseStatus(str, Enum):
    OK = "ok"
    PARTIAL = "partial"  # 규칙에는 걸렸지만 일부 값을 못 뽑았다
    UNPARSED = "unparsed"  # 어느 규칙에도 걸리지 않았다. 원문은 message에 그대로 남긴다


def make_event_id(source_root: str, source_file: str, line_no: int) -> str:
    return f"{source_root}/{source_file}:{line_no}"


class Param(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    value: Union[float, str]  # 숫자로 읽히면 숫자, 아니면 원문 그대로
    unit: Optional[str] = None
    kind: Literal["unknown"] = "unknown"  # 설정값·측정값은 판단하지 않는다


class ParsedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    source_root: str  # 로그 루트. 모듈 로그는 모듈 이름, 알람 로그는 "alarm"
    source_file: str  # 루트 기준 상대 경로, 구분자는 "/"
    line_no: int = Field(ge=1)
    byte_offset: int = Field(ge=0)  # 줄이 시작하는 바이트 위치
    pm: Optional[str] = None  # PM 이름 매핑을 거친 대표 이름. 못 읽은 알람 줄은 비어 있다
    log_type: str  # sequence / submodule / alarm, 공개 로그는 이름 붙인 범용 종류
    ts: Optional[str] = Field(default=None, pattern=TS_PATTERN)
    submodule: Optional[str] = None
    function: Optional[str] = None  # 메시지에 함수 이름이 있는 줄에만 채운다
    args: List[str] = []
    status: Optional[str] = None
    event_type: Optional[EventType] = None
    process_type: Optional[ProcessType] = None
    level: Optional[Level] = None
    level_source: Optional[LevelSource] = None
    message: str  # 줄 머리를 뺀 원문. 줄 머리를 못 읽은 줄은 줄 전체
    params: List[Param] = []
    attrs: Dict[str, Any] = {}
    parse_status: ParseStatus
    # 쉼표로 여러 개: header_mismatch, no_rule_matched(unparsed) / decode_error, pm_mismatch,
    # ts_format_mismatch(원래 값은 attrs.ts_raw), ts_truncated(시각 뒤 숫자를 버림), level_unmapped, process_type_unknown, param_name_empty(partial, decode_error는 unparsed에도),
    # line_incomplete(증분 읽기에서 줄바꿈 없는 마지막 줄, 어느 쪽에나), nul_bytes(줄에 NUL이 있었다, 어느 쪽에나)
    unparsed_reason: Optional[str] = None
    profile_version: str

    @model_validator(mode="after")
    def _check_consistency(self) -> "ParsedEvent":
        if "\\" in self.source_file:
            raise ValueError("source_file은 '/' 구분자를 쓴다")
        if self.event_id != make_event_id(self.source_root, self.source_file, self.line_no):
            raise ValueError("event_id는 source_root/source_file:line_no 이어야 한다")
        if (self.level is None) != (self.level_source is None):
            raise ValueError("level과 level_source는 함께 있어야 한다")
        if self.parse_status is ParseStatus.UNPARSED:
            if self.event_type is not None or self.level is not None:
                raise ValueError("unparsed 줄에는 event_type·level을 붙이지 않는다")
        elif self.event_type is None:
            raise ValueError("ok·partial 줄에는 event_type이 있어야 한다")
        if (self.parse_status is ParseStatus.OK) == (self.unparsed_reason is not None):
            raise ValueError("unparsed_reason은 partial·unparsed 줄에만, 반드시 있어야 한다")
        if self.process_type is not None and self.event_type not in PROCESS_EVENTS:
            raise ValueError("process_type은 공정 이벤트에만 붙는다")
        # 공정 표기를 process_type_map에서 못 찾은 줄은 partial로 남는다
        if self.event_type in PROCESS_EVENTS and self.process_type is None and self.parse_status is not ParseStatus.PARTIAL:
            raise ValueError("공정 이벤트에는 process_type이 있어야 한다")
        return self


class LogFile(BaseModel):
    """① 목록의 한 항목. 파일 내용은 읽지 않고 이름·크기·수정 시각만 본다(4장)."""

    model_config = ConfigDict(extra="forbid")

    source_root: str
    source_file: str  # 경로 틀에서 {날짜} 앞부분 폴더 기준 상대 경로, 구분자는 "/"
    date: str = Field(pattern=r"^\d{8}$")
    hour: Optional[int] = Field(default=None, ge=0, le=23)
    log_type: Optional[str] = None  # 프로파일의 어느 파일 이름 규칙에도 안 맞으면 비어 있다
    is_process_file: bool = False  # ② 실행 색인이 읽는 파일
    size: int = Field(ge=0)
    mtime: float


class DaySummary(BaseModel):
    """날짜 선택 화면의 "찾은 로그"(FR-02). 공정 시각과 레시피는 ② 실행 색인에서 나온다."""

    model_config = ConfigDict(extra="forbid")

    date: str = Field(pattern=r"^\d{8}$")
    file_count: int = Field(ge=0)
    first_ts: Optional[str] = None
    last_ts: Optional[str] = None
    recipes: List[str] = []
    unknown_files: List[str] = []  # 프로파일의 어느 파일 이름 규칙에도 안 맞아 읽지 못하는 파일(source_file)


class FileState(BaseModel):
    """파일 하나를 어디까지 읽었는지. BE가 log_file에 저장한다. 지금은 작업마다 처음부터 읽어 다음 호출에 넘기지 않는다(4.1장, 작업 사이 캐시용)."""

    model_config = ConfigDict(extra="forbid")

    source_root: str
    source_file: str
    pm: Optional[str] = None
    log_type: str
    date: Optional[str] = Field(default=None, pattern=r"^\d{8}$")  # YYYYMMDD
    hour: Optional[int] = Field(default=None, ge=0, le=23)  # 날짜별 알람 파일은 비어 있다
    size: int = Field(ge=0)
    mtime: float  # os.stat의 st_mtime
    read_offset: int = Field(ge=0)  # 줄바꿈으로 끝난 마지막 줄 다음 위치
    line_count: int = Field(ge=0)  # 줄바꿈으로 끝난 줄 수
    profile_version: str

    @model_validator(mode="after")
    def _check_offset(self) -> "FileState":
        if self.read_offset > self.size:
            raise ValueError("read_offset은 size를 넘을 수 없다")
        return self


class ParseStats(BaseModel):
    """파일 하나의 파싱 통계. 진행 화면과 검증기가 쓴다."""

    model_config = ConfigDict(extra="forbid")

    source_root: str
    source_file: str
    ok: int = Field(ge=0)
    partial: int = Field(ge=0)
    unparsed: int = Field(ge=0)
    continued: int = Field(default=0, ge=0)  # continuation으로 앞 기록에 붙인 줄. 줄 머리가 조금 다른 줄도 여기에 숨을 수 있다
    blank: int = Field(default=0, ge=0)  # 이벤트를 만들지 않은 빈 줄(공백뿐인 줄 포함). total + blank = 읽은 원문 줄 수(-231)
    # 부분 해석·미해석 줄 중 오류처럼 보이는 줄(ERROR 유형·오류 낱말·헤더 ERROR 레벨). 오류를 놓쳤을 수 있어 웨이퍼 판정을 막는다(-568)
    incomplete_errors: int = Field(default=0, ge=0)
    unparsed_reasons: Dict[str, int] = {}
    rule_hits: Dict[str, int] = {}
    elapsed_ms: float = Field(ge=0)

    @property
    def total(self) -> int:
        """빈 줄을 뺀 전체 줄 수. 앞 기록에 붙인 줄도 센다(-146부터 빈 줄은 이벤트를 만들지 않고, -231부터 blank로만 센다)."""
        return self.ok + self.partial + self.unparsed + self.continued
