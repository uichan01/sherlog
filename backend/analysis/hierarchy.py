"""공정 실행 계층·이벤트 귀속·웨이퍼 실행·메타데이터(docs/requirements/DOMAIN_DECISIONS.md D01~D03).

-19 짝(pairing.pair_runs)을 execution 행으로 만들고 이벤트를 가장 구체적인 실행에 귀속한다. 저장은 -84.
- 트리는 process → step → function → subfunction이다. Function과 공정 사이에는 호출 ID가 없다(5차 멘토링).
  그래서 시각이 아니라 같은 PM sequence 로그 한 파일의 기록 순서로만 Step에 잇는다(-337, _step_functions).
  Step 줄 뒤·다음 경계 전에 Run이 찍히고 다음 Step·공정 Run 전에 End가 찍힌 Function이 대상이다. 그 밖의
  Function(공정 밖, Step이 기다리지 않은 모니터링 등)은 부모 없이 둔다.
  공정 오류 줄이 함수를 이름으로 적고 그 Step 안에 그 Run이 하나뿐이면 call 링크도 남긴다.
- Step은 End가 없다. 다음 Step·Step 뒤의 공정 노트(더미 `Run Post Process`)·공정 End가 경계(boundary_only)다.
- sequence 줄은 원본 줄과 (pm, ts, message)가 1:1일 때 duplicate 링크로만 쓰고 실행을 따로 만들지 않는다.
- 웨이퍼 실행(wafer_run_id)은 PROC 실행 회차마다 하나다. POST는 LOT·웨이퍼가 없는 모듈별 별개 공정이라
  PROC와 묶지 않고 비워 둔다(4차 멘토링, DATA 4.4 10-30 결정).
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
    originals, sequences = [], []
    for n, seg in enumerate(segments):
        if not seg.events:
            continue
        events.update((e.event_id, e) for e in seg.events)
        if seg.events[0].log_type == "sequence":
            sequences.append(seg.events)
            continue
        originals.extend(seg.events)
        _segment(n, seg, missing_end_minutes, threshold, execs, attribution)
    links = _duplicates(originals, [e for evs in sequences for e in evs], attribution)
    _step_functions(sequences, links, execs, events)
    links += _calls(originals, execs, attribution, events)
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
        if p.leading:
            rec["metrics"]["before_first_run"] = True  # -323: Run이 관측 구간 앞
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
    # A missing terminal event is an observation, not proof that no End was
    # written. Retain uncertainty over the actual physical span, including
    # unpositioned rows; do not reinterpret arbitrary raw text as an End.
    uncertain = [i for i, e in enumerate(evs)
                 if getattr(e, 'parse_status', 'ok') in ('partial', 'unparsed')]
    for start, stop, eid in spans:
        left = bisect_right(uncertain, start - 1)
        right = bisect_right(uncertain, stop)
        if right > left:
            execs[eid]['metrics']['parsing_quality'] = {
                'incomplete_rows': right - left,
                'sample_event_ids': [evs[i].event_id for i in uncertain[left:min(right, left + 12)]],
                'samples_truncated': right - left > 12,
                'scope': 'execution_physical_span',
                'end_absence_confirmed': False,
            }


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


_STEP_CLOSE = ("process_run", "process_note", "process_end", "process_result")


def _step_functions(sequences, links, execs, events):
    """-337: sequence 한 파일(모듈 전체 흐름)의 기록 순서로 Function을 Step의 자식으로 잇는다.

    Step 줄 뒤·다음 Step/공정 노트/공정 End/공정 Run 전에 Run이 찍힌 Function 중, 다음 Step이나 다음 공정 Run보다
    먼저 End가 찍힌 것만 잇는다(공정 End 뒤의 End는 중단 공정이라 인정). End가 아예 없는 함수(End 미기록)는
    다음 Step·공정 Run 없이 파일이 끝났을 때만 그 Step에 둔다.
    sequence 줄과 원본 줄이 1:1 duplicate로 확인된 Run·End·Step만 쓴다. 시각은 쓰지 않는다.
    """
    original = {}
    for link in links:
        if link.link_type == "duplicate":
            a, b = events[link.from_event_id], events[link.to_event_id]
            seq, orig = (a, b) if a.log_type == "sequence" else (b, a)
            original[seq.event_id] = orig
    by_end = {rec["end"]: rec for rec in execs.values() if rec["type"] == "function" and rec["end"]}

    def attach(rec, step, evidence):
        rec["parent"] = step["id"]
        rec["metrics"]["parent_method"] = "sequence_order"
        rec["metrics"]["parent_evidence_event_ids"] = evidence

    for evs in sequences:
        step, waiting = None, {}  # waiting: Function id → (rec, Step, 근거 줄). End를 아직 못 봄
        for e in evs:
            orig = original.get(e.event_id)
            if e.event_type in ("step_run", "process_run"):
                waiting.clear()  # 다음 Step·공정이 시작할 때까지 안 끝난 함수는 Step이 기다린 함수가 아니다
            if e.event_type == "step_run":
                rec = execs.get(f"step:{orig.event_id}") if orig else None
                step = (rec, e) if rec else None
            elif e.event_type in _STEP_CLOSE:
                step = None
            elif e.event_type == "function_run" and step and orig:
                rec = execs.get(f"function:{orig.event_id}")
                if rec and rec["parent"] is None and orig.pm == events[step[0]["start"]].pm:
                    waiting[rec["id"]] = (rec, step[0], [step[1].event_id, e.event_id])
            elif e.event_type == "function_end" and orig and orig.event_id in by_end:
                hit = waiting.pop(by_end[orig.event_id]["id"], None)
                if hit:
                    attach(hit[0], hit[1], hit[2] + [e.event_id])
        for rec, step_rec, evidence in waiting.values():
            if rec["end"] is None:  # 파일 끝까지 End가 없는 함수만. End가 있는데 sequence에 없으면 근거가 모자란다
                attach(rec, step_rec, evidence)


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
    for rec in execs.values():
        if rec["type"] == "process" and rec["start"] and events[rec["start"]].process_type == "PROC":
            rec["wafer_run"] = f"wafer_run:{rec['id']}"
            rec["metrics"]["expected_process_types"] = ["PROC"]  # 웨이퍼 상태 타일이 확인하는 구성(-73)


def _rows(execs, events):
    siblings = defaultdict(list)
    for rec in execs.values():
        siblings[rec["parent"]].append(rec)
    ordinal = {}
    for parent, recs in siblings.items():
        # 같은 흐름의 자식은 원문 기록 순서. 흐름이 다른 최상위 실행과 Step의 Function(-337, 다른 파일)은 시각 순서
        by_time = parent is None or execs[parent]["type"] == "step"
        recs.sort(key=lambda r: (_time(r, events), r["seg"], r["pos"]) if by_time else (r["seg"], r["pos"]))
        ordinal.update((r["id"], k) for k, r in enumerate(recs, 1))
    rows, done, waiting = [], set(), defaultdict(list)

    def emit(r):  # 부모 행이 먼저(저장 FK·실행기의 범위 밖 제외가 이 순서를 쓴다)
        rows.append(r)
        done.add(r["id"])
        for child in waiting.pop(r["id"], []):
            emit(child)

    for r in sorted(execs.values(), key=lambda r: (r["seg"], r["pos"], r["id"])):
        if r["parent"] is None or r["parent"] in done:
            emit(r)
        else:
            waiting[r["parent"]].append(r)
    if waiting:
        raise ValueError(f"parent execution missing: {sorted(waiting)[:3]}")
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
