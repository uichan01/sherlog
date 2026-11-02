"""BE 2 진입 함수: 흐름 구간(segment)별 경량 이벤트 → 계층 → 사건(S15P31B107-180).

실행기(-84)는 파일을 저장한 뒤(-252, execution_id는 NULL) 파일별 읽기 함수로 이 모듈을 부른다.
- read_segments: 같은 흐름의 파일을 시간순으로 잇고, 저장된 행을 경량 이벤트로 바꾼다.
  ParsedEvent·params·args는 복원하지 않는다. 하루치 ParsedEvent를 들면 206만 줄에 8.9GB였다(-188).
- analyze: 계층(실행·귀속·링크)과 사건 후보를 돌려준다. execution_id 갱신·사건 저장은 실행기 몫이다.
"""

import json
import sys
from itertools import chain
from typing import Callable, Iterable, Iterator, List, NamedTuple, Optional

from analysis.hierarchy import Hierarchy, Segment, build_hierarchy
from analysis.incidents import Incident, build_incidents
from analysis.ordering import StreamFile, segments
from parsing.models import ParsedEvent

# BE 2가 읽는 attrs 키. 나머지는 버린다(근거 원문은 DB에서 다시 읽는다)
ATTR_KEYS = ("lot", "pj", "recipe", "wafer", "slot", "step_no", "step_name", "subfunction", "alarm_id",
             "error", "target_function", "target_submodule")
# event_batches(file_id, fields=FIELDS)로 읽을 열. log_type은 파일 쪽 값이라 흐름에서 채운다
FIELDS = ("event_id", "pm", "ts", "submodule", "function", "status", "event_type", "process_type", "level",
          "message", "attrs_json")
_NO_ATTRS: dict = {}  # 읽기 전용으로 공유한다


class Event(NamedTuple):
    """BE 2가 쓰는 필드만 담은 이벤트. ParsedEvent와 같은 이름이라 분석 코드가 그대로 읽는다."""

    event_id: str
    log_type: str
    pm: Optional[str]
    ts: Optional[str]
    submodule: Optional[str]
    function: Optional[str]
    status: Optional[str]
    event_type: Optional[str]
    process_type: Optional[str]
    level: Optional[str]
    message: str
    attrs: dict


def _intern(s) -> Optional[str]:
    """반복되는 값은 하나만 둔다. DATA의 str Enum(EventType 등)은 값 문자열로 바꾼다."""
    return None if s is None else sys.intern(getattr(s, "value", s))


def _make(event_id, log_type, pm, ts, submodule, function, status, event_type, process_type, level, message,
          attrs) -> Event:
    kept = {k: attrs[k] for k in ATTR_KEYS if attrs.get(k) is not None} if attrs else None
    return Event(event_id, sys.intern(log_type), _intern(pm), ts, _intern(submodule), _intern(function),
                 _intern(status), _intern(event_type), _intern(process_type), _intern(level), message,
                 kept or _NO_ATTRS)


def from_row(row: dict, log_type: str) -> Event:
    """event_batches의 행(FIELDS) 하나."""
    attrs = json.loads(row["attrs_json"]) if row["attrs_json"] else None
    return _make(row["event_id"], log_type, row["pm"], row["ts"], row["submodule"], row["function"], row["status"],
                 row["event_type"], row["process_type"], row["level"], row["message"], attrs)


def from_parsed(e: ParsedEvent) -> Event:
    """DATA 결과를 바로 넘길 때(테스트·측정)."""
    return _make(e.event_id, e.log_type, e.pm, e.ts, e.submodule, e.function, e.status, e.event_type,
                 e.process_type, e.level, e.message, e.attrs)


def read_segments(files: Iterable[StreamFile], batches: Callable[[str], Iterable[List[dict]]], *,
                  complete: Callable[[List[StreamFile]], bool]) -> Iterator[Segment]:
    """흐름 구간 하나씩 읽는다. batches(file_id)는 저장 행을 물리 행 순서로 주는 함수(-252 event_batches).

    complete(구간 파일): 이 구간 뒤로 잘린 데가 없는가(pair_runs). 선택 범위 끝·실패 파일에서 끊긴 구간은 False.
    """
    for group in segments(files):
        rows = chain.from_iterable(batches(f.file_id) for f in group)
        log_type = group[0].stream[1]
        yield Segment([from_row(r, log_type) for page in rows for r in page], complete(group))


class Analysis(NamedTuple):
    hierarchy: Hierarchy
    incidents: List[Incident]


def analyze(segs: Iterable[Segment], *, rules_version: str, alarm_observed: bool,
            missing_end_minutes: float = 10) -> Analysis:
    """계층 → 사건. 사건이 흐름을 넘는 근거(호출·알람·중복)를 보므로 구간은 모두 받은 뒤 계산한다."""
    segs = list(segs)
    hierarchy = build_hierarchy(segs, missing_end_minutes=missing_end_minutes)
    return Analysis(hierarchy, build_incidents(segs, hierarchy, rules_version=rules_version,
                                               alarm_observed=alarm_observed))
