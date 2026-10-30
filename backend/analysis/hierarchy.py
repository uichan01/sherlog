"""공정 실행 계층·이벤트 귀속·웨이퍼 실행·메타데이터(docs/requirements/DOMAIN_DECISIONS.md D01~D03).

-19 짝(pairing.pair_runs)을 execution 행으로 만들고 이벤트를 가장 구체적인 실행에 귀속한다. 저장은 -84.
- 트리는 process → step, function → subfunction 두 갈래다. Function과 공정 사이에는 호출 ID가 없고
  같은 PM·시각뿐이라 부모로 잇지 않는다(D01·D02: 시간 근접만으로 연결하지 않고 가짜 부모를 만들지 않음).
  공정 오류 줄이 함수를 이름으로 적고 그 Step 안에 그 Run이 하나뿐이면 call 링크만 남긴다.
- Step은 End가 없다. 다음 Step·Step 뒤의 공정 노트(더미 `Run Post Process`)·공정 End가 경계(boundary_only)다.
- sequence 줄은 원본 줄과 (pm, ts, message)가 1:1일 때 duplicate 링크로만 쓰고 실행을 따로 만들지 않는다.
- 웨이퍼 실행(wafer_run_id)은 PROC 실행 회차마다 하나다. POST는 LOT·웨이퍼가 없어(4차 멘토링) 값으로는 못 묶고,
  같은 PM에서 PROC 뒤·다음 PROC 전에 시작한 POST가 하나뿐일 때만 그 PROC에 붙인다(D03 ②, DATA 4.4 -156).
  붙지 못한 POST는 비워 두며 별개 공정으로 보인다(미연결 경고 아님).
- 10분 누락 후보는 열린 실행(과 자손)에 귀속된 마지막 기록 뒤로 관측 끝까지의 공백으로 잰다(멘토 10-21).
원문 값은 실행 행에 복사하지 않고 근거 이벤트 ID만 남긴다.
"""

from bisect import bisect_right
from collections import defaultdict
from decimal import Decimal
from typing import Dict, Iterable, List, NamedTuple, Optional

from analysis.ordering import elapsed_us, ts_micros
from analysis.pairing import pair_runs
from parsing.models import ParsedEvent

METADATA_KEYS = ("lot", "pj", "recipe", "wafer", "slot")
_LEVEL = {"process_run": "process", "process_end": "process", "function_run": "function",
          "function_end": "function", "subfunction_start": "subfunction", "subfunction_end": "subfunction"}


class Segment(NamedTuple):
    """한 로그 흐름의 이어진 구간(ordering.segments)의 이벤트, 복원 순서. complete는 pair_runs와 같다."""

    events: List[ParsedEvent]
    complete: bool


class Execution(NamedTuple):
    """execution 표 한 행. metrics는 metrics_json."""

    execution_id: str
    parent_execution_id: Optional[str]
    execution_type: str
    ordinal: int
    step_no: Optional[int]
    wafer_run_id: Optional[str]
    start_event_id: Optional[str]
    end_event_id: Optional[str]
    pairing_status: str
    metrics: dict


class EventLink(NamedTuple):
    from_event_id: str
    to_event_id: str
    link_type: str
    certainty: str
    reason: str


class Hierarchy(NamedTuple):
    executions: List[Execution]
    attribution: Dict[str, str]  # event_id → execution_id. 귀속이 불명확한 줄은 없다
    links: List[EventLink]


def build_hierarchy(segments: Iterable[Segment], *, missing_end_minutes: float = 10) -> Hierarchy:
    threshold = Decimal(str(missing_end_minutes)) * 60_000_000
    execs: Dict[str, dict] = {}
    attribution: Dict[str, str] = {}
    events: Dict[str, ParsedEvent] = {}
    originals, sequence = [], []
    for n, seg in enumerate(segments):
        if not seg.events:
            continue
        events.update((e.event_id, e) for e in seg.events)
        if seg.events[0].log_type == "sequence":
            sequence.extend(seg.events)
            continue
        originals.extend(seg.events)
        _segment(n, seg, missing_end_minutes, threshold, execs, attribution)
    links = _duplicates(originals, sequence, attribution) + _calls(originals, execs, attribution, events)
    _metadata(execs, attribution, events)
    _wafer_runs(execs, events)
    return Hierarchy(_rows(execs, events), attribution, links)


def _segment(n, seg, minutes, threshold, execs, attribution):
    evs = seg.events
    pos = {e.event_id: i for i, e in enumerate(evs)}
    last = len(evs) - 1
    process_runs = [i for i, e in enumerate(evs) if e.event_type == "process_run"]
    function_runs = [i for i, e in enumerate(evs) if e.event_type == "function_run"]
    spans = []  # (시작 위치, 끝 위치, execution_id). 귀속 범위
    for p in pair_runs(evs, complete=seg.complete, missing_end_minutes=minutes):
        first = p.run or p.end
        level = _LEVEL[first.event_type]
        eid = f"{level}:{first.event_id}"
        start = pos[first.event_id]
        rec = execs[eid] = {"id": eid, "type": level, "parent": None, "seg": n, "pos": start,
                            "start": p.run and p.run.event_id, "end": p.end and p.end.event_id,
                            "status": p.status, "step_no": None, "wafer_run": None, "metrics": {}}
        if p.parent is not None:
            rec["parent"] = f"function:{p.parent.event_id}"
        if p.boundary is not None:
            rec["metrics"]["boundary_event_id"] = p.boundary.event_id
        if p.end is not None:
            stop = pos[p.end.event_id]
        elif p.boundary is not None:
            stop = pos[p.boundary.event_id]
        elif p.status in ("missing_end", "range_cut"):
            stop = last
            if level != "process":  # 함수는 겹쳐 돌 수 있어 다음 Run 뒤의 줄이 이 실행 것인지 모른다
                stop = _next(function_runs, start, last + 1) - 1
        else:  # duplicate_run·orphan_end: 그 줄만. 어디까지인지 모른다
            stop = start
        if level == "process" and p.run is not None:
            following = _next(process_runs, start, last + 1)
            if p.end is None:
                stop = min(stop, following - 1)
            else:  # End 뒤의 결과 줄(Run SUCCESS./ABORTED.)까지 같은 공정
                stop = next((i for i in range(stop + 1, following) if evs[i].event_type == "process_result"), stop)
            spans.extend(_steps(n, evs, start, stop, rec, execs))
        spans.append((start, stop, eid))
    _attribute(evs, spans, execs, attribution, threshold)


def _steps(n, evs, start, stop, process, execs):
    steps = [i for i in range(start + 1, stop + 1) if evs[i].event_type == "step_run"]
    for k, i in enumerate(steps):
        nxt = steps[k + 1] if k + 1 < len(steps) else stop + 1
        bound = next((j for j in range(i + 1, min(nxt, stop + 1))
                      if evs[j].event_type in ("process_note", "process_end")), None)
        if bound is None and k + 1 < len(steps):
            bound = nxt
        e = evs[i]
        eid = f"step:{e.event_id}"
        rec = execs[eid] = {"id": eid, "type": "step", "parent": process["id"], "seg": n, "pos": i,
                            "start": e.event_id, "end": None, "step_no": _int(e.attrs.get("step_no")),
                            "wafer_run": None, "metrics": {}}
        if bound is not None:
            rec["status"] = "boundary_only"
            rec["metrics"]["boundary_event_id"] = evs[bound].event_id
            yield i, bound - 1, eid
        else:  # 공정에 End가 없으면 Step도 닫을 경계가 없다
            rec["status"] = "range_cut" if process["status"] == "range_cut" else "missing_end"
            yield i, stop, eid


def _attribute(evs, spans, execs, attribution, threshold):
    """각 줄을 감싸는 범위 중 가장 늦게 시작한(가장 안쪽) 실행에 귀속한다."""
    spans.sort()
    active, k = [], 0
    last_seen = {}  # execution_id → 자기·자손에 귀속된 마지막 줄 위치
    for i, e in enumerate(evs):
        while k < len(spans) and spans[k][0] <= i:
            active.append(spans[k])
            k += 1
        active = [s for s in active if s[1] >= i]
        if not active:
            continue
        eid = max(active)[2]
        attribution[e.event_id] = eid
        while eid is not None:
            last_seen[eid] = i
            eid = execs[eid]["parent"]
    observed = next((e.ts for e in reversed(evs) if e.ts is not None), None)
    for eid in {s[2] for s in spans}:
        rec = execs[eid]
        if rec["status"] == "missing_end" and eid in last_seen:
            us, _ = elapsed_us(evs[last_seen[eid]].ts, observed)
            rec["metrics"]["last_record_event_id"] = evs[last_seen[eid]].event_id
            rec["metrics"]["missing_end_candidate"] = None if us is None else us >= threshold


def _duplicates(originals, sequence, attribution):
    seq_by_key = defaultdict(list)
    for e in sequence:
        seq_by_key[(e.pm, e.ts, e.message)].append(e)
    by_key = defaultdict(list)
    for e in originals:
        key = (e.pm, e.ts, e.message)
        if key in seq_by_key:
            by_key[key].append(e)
    links = []
    for key, seqs in seq_by_key.items():
        origs = by_key.get(key, [])
        if key[1] is None or len(seqs) != 1 or len(origs) != 1:
            continue  # 후보가 여럿이거나 없으면 잇지 않는다(D01 association_unresolved)
        a, b = sorted((seqs[0].event_id, origs[0].event_id))
        links.append(EventLink(a, b, "duplicate", "confirmed", "sequence와 원본의 pm·ts·message가 1:1"))
        if origs[0].event_id in attribution:
            attribution[seqs[0].event_id] = attribution[origs[0].event_id]
    return links


def _calls(originals, execs, attribution, events):
    """공정 오류 줄이 적은 함수(attrs.target_submodule·target_function)의 Run이 그 Step 안에 하나면 call."""
    errors = [e for e in originals if e.attrs.get("target_function")]
    if not errors:
        return []
    runs = defaultdict(list)
    for rec in execs.values():
        if rec["type"] == "function" and rec["start"]:
            e = events[rec["start"]]
            runs[(e.pm, e.submodule, e.function)].append(e)
    links = []
    for e in errors:
        target = e.attrs["target_function"]
        step = execs.get(attribution.get(e.event_id, ""))
        if step is None or step["type"] != "step":
            continue
        lo = ts_micros(events[step["start"]].ts)
        bound = step["metrics"].get("boundary_event_id")
        hi = ts_micros(events[bound].ts) if bound else None
        if lo is None:
            continue
        found = [r for r in runs[(e.pm, e.attrs.get("target_submodule"), target)]
                 if ts_micros(r.ts) is not None and lo <= ts_micros(r.ts) and (hi is None or ts_micros(r.ts) <= hi)]
        if len(found) == 1:
            links.append(EventLink(e.event_id, found[0].event_id, "call", "confirmed",
                                   "공정 오류 줄이 이름으로 적은 함수, 같은 PM·Step 구간 안의 유일한 Run"))
    return links


def _metadata(execs, attribution, events):
    """공정의 lot·pj·recipe·wafer·slot. 공정과 그 Step에 귀속된 원본 줄의 attrs만 본다."""
    owner = {}
    for rec in execs.values():
        if rec["type"] == "process":
            owner[rec["id"]] = rec["id"]
        elif rec["type"] == "step":
            owner[rec["id"]] = rec["parent"]
    found = defaultdict(lambda: defaultdict(list))  # 공정 → 키 → [(값, event_id)]
    for event_id, eid in attribution.items():
        e = events[event_id]
        if eid in owner and e.log_type != "sequence":
            for key in METADATA_KEYS:
                if e.attrs.get(key) is not None:
                    found[owner[eid]][key].append((e.attrs[key], event_id))
    for rec in execs.values():
        if rec["type"] != "process":
            continue
        meta = {}
        for key in METADATA_KEYS:
            seen = found[rec["id"]].get(key, [])
            status = "missing" if not seen else "confirmed" if len({v for v, _ in seen}) == 1 else "conflict"
            meta[key] = {"status": status, "event_ids": [i for _, i in seen]}
        rec["metrics"]["metadata_refs"] = meta


def _wafer_runs(execs, events):
    by_pm = defaultdict(list)
    for rec in execs.values():
        if rec["type"] == "process" and rec["start"]:
            e = events[rec["start"]]
            by_pm[e.pm].append((ts_micros(e.ts), e.event_id, e.process_type, rec))
    for runs in by_pm.values():
        for _, _, kind, rec in runs:
            if kind == "PROC":
                rec["wafer_run"] = f"wafer_run:{rec['id']}"
                rec["metrics"]["expected_process_types"] = ["PROC"]  # 웨이퍼 상태 타일이 확인하는 구성(-73)
        if any(t is None for t, *_ in runs):  # 순서를 증명할 수 없는 공정이 있으면 그 PM의 POST는 붙이지 않는다
            continue
        runs.sort(key=lambda r: (r[0], r[1]))
        for k, (_, _, kind, rec) in enumerate(runs):
            if kind != "PROC":
                continue
            posts = []
            for _, _, other, nxt in runs[k + 1:]:
                if other == "PROC":
                    break
                posts.append(nxt)
            if len(posts) == 1 and all(p["status"] != "range_cut" for p in (rec, posts[0])):
                posts[0]["wafer_run"] = rec["wafer_run"]
                for r in (rec, posts[0]):
                    r["metrics"]["expected_process_types"] = ["PROC", "POST"]
                    r["metrics"]["wafer_run_basis"] = "process_order"


def _rows(execs, events):
    siblings = defaultdict(list)
    for rec in execs.values():
        siblings[rec["parent"]].append(rec)
    ordinal = {}
    for parent, recs in siblings.items():
        # 자식은 부모와 같은 흐름이라 원문 기록 순서, 흐름이 다른 최상위 실행끼리는 시각 순서
        recs.sort(key=lambda r: (r["seg"], r["pos"]) if parent else (_time(r, events), r["seg"], r["pos"]))
        ordinal.update((r["id"], k) for k, r in enumerate(recs, 1))
    rows = sorted(execs.values(), key=lambda r: (r["seg"], r["pos"], r["id"]))
    return [Execution(r["id"], r["parent"], r["type"], ordinal[r["id"]], r["step_no"], r["wafer_run"],
                      r["start"], r["end"], r["status"], r["metrics"]) for r in rows]


def _time(rec, events):
    micros = ts_micros(events[rec["start"] or rec["end"]].ts)
    return (micros is None, micros or 0)


def _next(positions: List[int], after: int, default: int) -> int:
    k = bisect_right(positions, after)
    return positions[k] if k < len(positions) else default


def _int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
