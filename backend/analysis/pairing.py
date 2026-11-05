"""Run–End 짝 맞춤과 누락·중복·경계 상태(docs/requirements/DOMAIN_DECISIONS.md 4장 D02).

한 로그 흐름의 이어진 구간(ordering.segments)을 복원 순서로 받는다. 시각순이 아니다.
- 짝 키: 층 + pm + submodule + 이름(function, attrs.subfunction). 실행 ID는 없다고 본다.
- End는 같은 키에서 아직 열린 Run 중 가장 최근 것과 짝짓는다(스택). 그래서 겹친 실행
  (더미 Submodule10_23.log의 FUNCTION28 두 번)이 둘 다 paired가 된다. 끝까지 열린 Run은
  같은 키의 더 늦은 Run이 있었으면 duplicate_run, 없었으면 missing_end(관측이 잘렸으면 range_cut)다.
- Subfunction의 부모는 같은 흐름에서 그때 열려 있던 가장 최근 Function이다. 짝은 부모 안에서만 찾고,
  부모의 실제 End가 오면 아직 열린 자식은 boundary_only로 닫는다(실제 End가 아니므로 end는 비운다).
- 공정은 PM이 한 장씩 처리하므로 겹치지 않는다. 공정 Run이 End 전에 다시 나오면 앞 공정을 닫는다.
  lot·pj·recipe·wafer·slot이 모두 같으면 duplicate_run, 다르면 End 미기록(missing_end). DATA 잠정안(-43 확인 전).
  웨이퍼가 없는 공정(POST, 4차 멘토링)은 같은 공정인지 가릴 값이 없으므로 missing_end다.
- 같은 키의 첫 Run보다 앞에 나온 End는 orphan_end지만 leading으로 표시한다. Run이 관측 구간 앞(전날 시작해 자정 뒤 끝난
  공정 등)에 있다는 뜻이라, 구간 끝의 range_cut처럼 관측 한계다(-323).
- 공정 ↔ Function처럼 흐름을 넘는 부모는 계층 복원(-72)이 정한다(analysis/hierarchy.py).
가상 Run·End·시작 시각·수행 시간을 만들지 않고, 음수·미상 시간을 0초로 보정하지 않는다.
"""

from collections import defaultdict
from decimal import Decimal
from typing import Callable, Hashable, Iterable, List, NamedTuple, Optional, Tuple

from analysis.ordering import elapsed_us
from parsing.models import ParsedEvent

_RUN = {"process_run": "process", "function_run": "function", "subfunction_start": "subfunction"}
_END = {"process_end": "process", "function_end": "function", "subfunction_end": "subfunction"}
_IDENTITY = ("lot", "pj", "recipe", "wafer", "slot")  # 같은 공정을 한 번 더 찍었는지 볼 때만 쓴다


class Pair(NamedTuple):
    run: Optional[ParsedEvent]
    end: Optional[ParsedEvent]  # 실제 End만. End 상태(SUCCESS·ABORTED)는 end.status 원문 그대로
    status: str  # execution.pairing_status
    # 10분 누락 후보. missing_end만 True가 될 수 있고, 관측 시각이 역전·미상이면 None(invalid_observation_time)
    candidate: Optional[bool] = False
    boundary: Optional[ParsedEvent] = None  # boundary_only를 닫은 부모의 실제 End
    parent: Optional[ParsedEvent] = None  # Subfunction만. 그것을 연 Function의 Run
    leading: bool = False  # orphan_end만. 이 구간에서 같은 키의 Run이 아직 없었다(Run이 관측 구간 앞)


def pair_key(e: ParsedEvent) -> Tuple:
    level = _RUN.get(e.event_type) or _END.get(e.event_type)
    return (level, e.pm, e.submodule, e.function, e.attrs.get("subfunction"))


def pair_runs(
    events: Iterable[ParsedEvent],
    *,
    complete: bool,
    missing_end_minutes: float = 10,
    key: Callable[[ParsedEvent], Hashable] = pair_key,
) -> List[Pair]:
    """한 구간의 Run·End를 짝짓는다.

    complete: 이 구간 뒤로 잘린 데가 없다(대상 파일 파싱 완료, 수집 끝, 선택 범위나 빠진 시간 파일로 끊기지 않음).
        False면 끝까지 열린 Run은 range_cut이다.
    missing_end_minutes: 작업 설정 스냅샷의 값. 경과시간 = 이 구간의 마지막 기록 시각 − Run, 경과 ≥ 문턱이면 후보.
    key: 짝 범위. -72가 부모 실행을 넣어 좁힐 때 바꾼다.
    """
    open_runs = defaultdict(list)  # 짝 범위 → 열린 Run(스택)
    last_run = {}  # 짝 범위 → 마지막 Run
    functions = defaultdict(list)  # (pm, submodule) → 열린 Function. Subfunction의 부모 후보
    children = defaultdict(list)  # Function event_id → 그 안에서 연 Subfunction 짝 범위
    pairs = []
    parent_of = {}  # Subfunction 이벤트 → 부모 Function Run
    observed_end = None  # 다른 흐름의 시각으로 늘리지 않는다

    def close(k, boundary=None):
        for run in open_runs.pop(k, ()):
            if run is not last_run[k]:
                pairs.append(Pair(run, None, "duplicate_run"))
            elif boundary is not None:
                pairs.append(Pair(run, None, "boundary_only", boundary=boundary))
            else:
                pairs.append(Pair(run, None, "missing_end" if complete else "range_cut"))

    for e in events:
        if e.ts is not None:
            observed_end = e.ts
        level = _RUN.get(e.event_type) or _END.get(e.event_type)
        if level is None:
            continue
        k = key(e)
        if level == "subfunction":
            parents = functions[(e.pm, e.submodule)]
            if e.event_type in _RUN:
                parent = parents[-1] if parents else None
            else:  # 겹친 Function이면 이 Subfunction을 열어 둔 쪽을 찾는다
                parent = next((f for f in reversed(parents) if open_runs.get((k, f.event_id))), None)
            k = (k, parent and parent.event_id)
            parent_of[e.event_id] = parent
        if e.event_type in _RUN:
            stack = open_runs[k]
            if level == "process" and stack:
                prev = stack.pop()
                same = prev.attrs.get("wafer") is not None and all(
                    prev.attrs.get(a) == e.attrs.get(a) for a in _IDENTITY)
                pairs.append(Pair(prev, None, "duplicate_run" if same else "missing_end"))
            stack.append(e)
            last_run[k] = e
            if level == "function":
                functions[(e.pm, e.submodule)].append(e)
            elif level == "subfunction" and parent is not None:
                children[parent.event_id].append(k)
            continue
        stack = open_runs.get(k)
        if not stack:
            pairs.append(Pair(None, e, "orphan_end", leading=k not in last_run))
            continue
        run = stack.pop()
        pairs.append(Pair(run, e, "paired"))
        if level == "function":
            parents = functions[(e.pm, e.submodule)]
            parents[:] = [f for f in parents if f is not run]
            for child in children.pop(run.event_id, ()):
                close(child, boundary=e)
    for k in list(open_runs):
        close(k)
    threshold = Decimal(str(missing_end_minutes)) * 60_000_000
    pairs = [p._replace(parent=parent_of.get((p.run or p.end).event_id)) for p in pairs]
    return [p._replace(candidate=_candidate(p.run.ts, observed_end, threshold)) if p.status == "missing_end" else p
            for p in pairs]


def _candidate(run_ts: Optional[str], observed_end: Optional[str], threshold_us: Decimal) -> Optional[bool]:
    us, _ = elapsed_us(run_ts, observed_end)
    return None if us is None else us >= threshold_us


def duration_us(pair: Pair) -> Tuple[Optional[int], str, Optional[str]]:
    """(정수 마이크로초, method, reason). API Duration(value_ms, method, reason)의 원천."""
    if pair.run is None or pair.status in ("range_cut", "orphan_end", "duplicate_run"):
        return None, "unavailable", "incomplete_boundary"
    bound = pair.end if pair.end is not None else pair.boundary
    if bound is None:
        return None, "unavailable", "missing_end"
    us, reason = elapsed_us(pair.run.ts, bound.ts)
    if us is None:
        return None, "unavailable", reason
    return us, ("run_end" if pair.end is not None else "boundary_only"), None
