"""BE 2 진입 함수: 흐름 구간(segment)별 경량 이벤트 → 계층 → 사건(S15P31B107-180).

실행기(-84)는 파일을 저장한 뒤(-252, execution_id는 NULL) 파일별 읽기 함수로 이 모듈을 부른다.
- read_segments: 같은 흐름의 파일을 시간순으로 잇고, 저장된 행을 경량 이벤트로 바꾼다.
  ParsedEvent·params·args는 복원하지 않는다. 하루치 ParsedEvent를 들면 206만 줄에 8.9GB였다(-188).
- analyze: 계층(실행·귀속·링크)과 사건 후보를 돌려준다. execution_id 갱신·사건 저장은 실행기 몫이다.
  읽기·계산 동안 순환 GC를 멈춘다(gc_paused).
"""

import gc
import json
import threading
from contextlib import contextmanager
from itertools import chain
from typing import Callable, Iterable, Iterator, List, NamedTuple, Optional

from analysis.baseline import deviation_incidents
from analysis.hierarchy import Hierarchy, Segment, build_hierarchy
from analysis.incidents import Incident, build_incidents
from analysis.ordering import StreamFile, segments

# BE 2가 읽는 attrs 키. 나머지는 버린다(근거 원문은 DB에서 다시 읽는다)
ATTR_KEYS = ("lot", "pj", "recipe", "wafer", "slot", "step_no", "step_name", "subfunction", "alarm_id",
             "error", "target_function", "target_submodule", "owner", "observed_header_level")
# event_batches(file_id, fields=FIELDS)로 읽을 열. log_type은 파일 쪽 값이라 흐름에서 채운다
FIELDS = ("event_id", "pm", "ts", "submodule", "function", "status", "event_type", "process_type", "level",
          "message", "attrs_json", "params_json", "parse_status")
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
    params: tuple = ()  # param 줄만 (이름, 값, 단위). 나머지 줄은 풀지 않는다(-186)
    parse_status: str = 'ok'


def _events(rows: Iterable[dict], log_type: str, pool: dict) -> List[Event]:
    """저장 행(FIELDS) → Event. 하루 200만 줄이라 줄마다 도는 일을 줄인다(-188).

    pool: 종류가 적은 값(pm·submodule·function·상태·종류)을 같은 문자열 하나로 쓴다. 메모리를 줄이는 몫이다.
    attrs가 비면 JSON을 풀지 않는다.
    """
    same = pool.setdefault
    out = []
    for r in rows:
        raw, attrs = r["attrs_json"], _NO_ATTRS
        if raw and raw != "{}":
            found = json.loads(raw)
            attrs = {k: found[k] for k in ATTR_KEYS if found.get(k) is not None} or _NO_ATTRS
        pm, sub, fn, st, et, pt, lv = (r["pm"], r["submodule"], r["function"], r["status"], r["event_type"],
                                       r["process_type"], r["level"])
        params = (tuple((v["name"], v["value"], v.get("unit")) for v in json.loads(r["params_json"]))
                  if et == "param" and r["params_json"] not in (None, "[]") else ())
        out.append(Event(r["event_id"], log_type, same(pm, pm), r["ts"], same(sub, sub), same(fn, fn), same(st, st),
                         same(et, et), same(pt, pt), same(lv, lv), r["message"], attrs, params,
                         r.get('parse_status', 'ok')))
    return out


def read_segments(files: Iterable[StreamFile], batches: Callable[[str], Iterable[List[dict]]], *,
                  complete: Callable[[List[StreamFile]], bool]) -> Iterator[Segment]:
    """흐름 구간 하나씩 읽는다. batches(file_id)는 저장 행을 물리 행 순서로 주는 함수(-252 event_batches).

    complete(구간 파일): 이 구간 뒤로 잘린 데가 없는가(pair_runs). 선택 범위 끝·실패 파일에서 끊긴 구간은 False.
    """
    pool = {}
    for group in segments(files):
        pages = chain.from_iterable(batches(f.file_id) for f in group)
        log_type = pool.setdefault(group[0].stream[1], group[0].stream[1])
        yield Segment(_events(chain.from_iterable(pages), log_type, pool), complete(group))


class Analysis(NamedTuple):
    hierarchy: Hierarchy
    incidents: List[Incident]
    baseline_ids: dict = {}  # 공정 execution_id → 비교한 baseline_id(-182). 읽기 전용


_gc_lock = threading.Lock()
_gc_users = 0
_gc_was_enabled = True


@contextmanager
def gc_paused():
    """이 안에서는 순환 GC를 돌리지 않는다. 프로세스 전체 설정이라 겹쳐 불러도 마지막이 나갈 때 되돌린다.

    하루치(이벤트 200만 개)는 살아 있는 객체가 많아 GC가 돌 때마다 이들을 다시 훑는다. 계층이 15초 → 10초(-188).
    BE 2는 순환 참조를 만들지 않으므로 멈춰도 쌓이는 것이 없다. 다른 스레드의 순환 쓰레기는 끝난 뒤 치운다.
    gc.freeze()는 같은 입력에서 164초로 더 느렸다(Python 3.14).
    """
    global _gc_users, _gc_was_enabled
    with _gc_lock:
        if _gc_users == 0:
            _gc_was_enabled = gc.isenabled()
            gc.disable()
        _gc_users += 1
    try:
        yield
    finally:
        with _gc_lock:
            _gc_users -= 1
            if _gc_users == 0 and _gc_was_enabled:
                gc.enable()


def analyze(segs: Iterable[Segment], *, rules_version: str, alarm_observed: bool,
            missing_end_minutes: float = 10, baselines: Optional[dict] = None, deviation_percent=5) -> Analysis:
    """계층 → 사건. 사건이 흐름을 넘는 근거(호출·알람·중복)를 보므로 구간은 모두 받은 뒤 계산한다.

    baselines: (recipe, process_type) → 저장된 정상 기준(baseline.deviation_incidents). 있으면 편차 사건을 더한다.
    """
    with gc_paused():
        segs = list(segs)
        hierarchy = build_hierarchy(segs, missing_end_minutes=missing_end_minutes)
        incidents = build_incidents(segs, hierarchy, rules_version=rules_version, alarm_observed=alarm_observed)
        if not baselines:
            return Analysis(hierarchy, incidents)
        found, applied = deviation_incidents(segs, hierarchy, baselines, deviation_percent=deviation_percent,
                                             rules_version=rules_version)
        return Analysis(hierarchy, incidents + found, applied)
