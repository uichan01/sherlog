"""사건 후보와 수치 근거(docs/requirements/DOMAIN_DECISIONS.md D05, P2_INTEGRATION_DECISIONS.md 2장).

-72 계층(build_hierarchy)과 원문 이벤트로 incident·incident_evidence 행을 만든다. 저장은 -84, 최종 4분류는 AI(-79/-85).
- error: 실제 End가 ABORTED인 공정·Function은 그 End가 기준점인 사건 하나다. 공정 오류 줄의 call 링크로 확인된
  Function과 Step의 자식으로 이어진(-337, sequence 기록 순서) Function의 중단은 공정 사건에 합친다. 그 밖의 ERROR 줄은 같은 실행·같은 문장 템플릿이면 한 사건이다(실행 경계가 곧 구간).
  귀속 실행이 없는 ERROR는 구간을 확인할 수 없어 줄마다 따로 둔다.
  단, 이름에 MON(MONITOR) 토큰이 있는 감시 Function이 자기 실행 안에 오류 줄 없이 ABORTED로 끝나면 후보가 아니다
  (-567 멘토 11-12: 감시가 끝나면 ABORTED로 멈추는 것이 보통). 공정 중단에 합쳐지는 경우와 오류 줄이 있는 경우는 그대로다.
- WARN 줄(알람 제외)은 같은 실행의 사건이 있을 때만 preceding 근거다. 혼자서는 후보가 아니다.
- alarm: 같은 PM·같은 알람 ID의 ACT부터 CLR까지가 한 구간이다. 다른 실행에서 다시 ACT하면 새 사건이다.
  알람 로그(SCAMS)와 모듈 로그의 같은 알람은 둘 다 근거로 남긴다(중복 출처를 지우지 않음).
- structure: End 미기록(missing_end, 10분 여부는 missing_end_candidate로 확신도만)·orphan_end·duplicate_run,
  부모 Function이 SUCCESS로 닫았는데 End가 없는 Subfunction(boundary_only. 부모가 ABORTED면 중단 사건 쪽),
  그리고 POST가 관측되는 PM에서 SUCCESS PROC 뒤 다음 PROC 전까지 POST가 없음(멘토 10-29 설비 알람).
  range_cut은 관측 한계라 후보가 아니다(웨이퍼 타일의 판단 불가). 같은 이유로 그날 첫 공정 Run보다 앞에 나온
  공정 End(전날 시작해 자정 뒤 끝난 공정, 전날 분석이 짝을 맞춤)도 후보가 아니다(-323).
- 중단 사건의 같은 PM 알람은 실행에 귀속됐으면 attributed, 시각만 겹치면 time_only로 적는다. 원인으로 확정하지 않는다.
- 알람 로그를 관측하지 못한 작업에서 알람 수는 0이 아니라 null(alarm_not_observed)이다.
- 반복 묶음(-181, group_repeats): 공정·Step 밖의 같은 Function 중단·같은 ERROR 문장·같은 구조 이상을 한 사건으로
  묶고 반복 수를 남긴다. 실행기가 범위 밖 제외를 마친 뒤 부른다. 공정 쪽 사건(Step 아래 Function 포함)과 알람(중단 사건이 ID로 가리킴)은
  묶지 않는다. 목록 순서는 바꾸지 않고 metrics `selection`(tier·repeat_count·rank)만 준다.
"""

import re
from collections import defaultdict
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from analysis.hierarchy import Hierarchy, Segment
from analysis.ordering import elapsed_us, ts_micros
from parsing.error_dictionary import _template_of
from parsing.error_signals import error_signal

_ALARM_ORDER = {"alarm_act": 0, "alarm_rcv": 1, "alarm_clr": 2}  # 같은 시각이면 발생 → 수신 → 처리
# -567: 감시(MON·MONITOR) 함수는 감시가 끝나면 ABORTED로 끝나는 것이 보통이다(멘토 11-12, FUNC_MON_GAS10·MON_CNTRL 등).
# shortcut: SEMES 이름 관례로 고른다. 다른 이름 체계가 오면 프로파일에서 감시 함수를 지정하게 한다.
_MONITOR = re.compile(r"(?:^|_)MON(?:ITOR)?(?=$|[_\d])", re.I)


class Incident(NamedTuple):
    """incident 한 행과 그 incident_evidence. metrics는 metrics_json."""

    incident_id: str
    execution_id: Optional[str]
    candidate_type: str
    metrics: dict
    evidence: List[Tuple[str, str]]  # (event_id, role). 중복 없음, 결정적 순서
    scope: Optional[tuple] = None  # (묶음 키 또는 None, trigger ts, tier). group_repeats만 읽고 저장하지 않는다


def build_incidents(segments: Iterable[Segment], hierarchy: Hierarchy, *, rules_version: str,
                    alarm_observed: bool) -> List[Incident]:
    """alarm_observed: 작업이 이 PM들의 알람 로그를 실제로 읽었다(coverage). 아니면 알람 수는 null."""
    segments = [s for s in segments if s.events]
    events = {e.event_id: e for s in segments for e in s.events}
    execs = {x.execution_id: x for x in hierarchy.executions}
    attribution = hierarchy.attribution
    duplicate, calls = {}, defaultdict(list)
    for link in hierarchy.links:
        if link.link_type == "duplicate":
            duplicate[link.from_event_id], duplicate[link.to_event_id] = link.to_event_id, link.from_event_id
        elif link.link_type == "call":
            calls[link.from_event_id].append(f"function:{link.to_event_id}")
    b = _Builder(events, execs, duplicate, rules_version)
    children = defaultdict(list)
    for x in execs.values():
        if x.parent_execution_id is not None:
            children[x.parent_execution_id].append(x.execution_id)

    def aborted(x):
        return x.end_event_id is not None and events[x.end_event_id].status == "ABORTED"

    watched = {x.execution_id for x in execs.values() if x.execution_type in ("process", "function") and aborted(x)}
    watched.update(f for targets in calls.values() for f in targets if f in execs)
    subtree = defaultdict(list)  # watched 실행 → 자기·자손에 귀속된 원본 줄(원문 순서)
    errors, warns, alarms, last_ts, order = [], defaultdict(list), [], {}, {}
    signals = {}
    silent = {x.metrics.get("last_record_event_id") for x in execs.values()} - {None}
    for seg in segments:
        observed = next((e.ts for e in reversed(seg.events) if e.ts is not None), None)
        for e in seg.events:
            signal = error_signal(e.message, event_type=e.event_type, attrs=e.attrs)
            # Keep a Sequence-only unknown signal, but never duplicate an
            # original module event already linked by the hierarchy.
            if e.log_type == 'sequence':
                if signal and e.event_id not in duplicate:
                    signals[e.event_id] = signal
                continue
            if signal:
                signals[e.event_id] = signal
            if e.event_id in silent:  # 10분 규칙과 같은 관측 끝(-72 _attribute)
                last_ts[e.event_id] = observed
            owner = attribution.get(e.event_id)
            node = owner
            while node is not None:
                if node in watched:
                    subtree[node].append(e)
                x = execs[node]
                if x.metrics.get("parent_method") == "sequence_order" and not aborted(x):
                    break  # -337: 정상 종료한 Step 자식 Function의 줄(복구된 오류 등)은 공정 중단 사건에 넣지 않는다
                node = x.parent_execution_id
            if e.event_type == "error":
                errors.append(e)
            elif e.event_type in _ALARM_ORDER:
                alarms.append(e)
            elif e.level == "WARN":
                warns[owner].append(e)
            else:
                continue
            order[e.event_id] = len(order)  # 같은 실행의 줄은 한 흐름이라 원문 순서로 앞뒤를 안다

    alarm_incidents = _alarms(b, alarms, attribution)
    absorbed = set()  # 중단 사건이 가져간 ERROR 줄과 Function

    # 1. 중단: 공정 먼저(call로 확인된 Function을 합침), 남은 Function
    for x in sorted((execs[i] for i in watched if aborted(execs[i])),
                    key=lambda x: (x.execution_type != "process", x.execution_id)):
        if x.execution_id in absorbed:
            continue
        end = events[x.end_event_id]
        if (x.execution_type == "function" and any(_MONITOR.search(name or "") for name in (end.submodule, end.function))
                and not any(e.event_id != x.end_event_id and (e.event_type == "error" or e.event_id in signals)
                            for e in subtree[x.execution_id])):
            continue  # -567: 오류 줄 없이 멈춘 감시 함수는 중단 후보가 아니다. 오류가 있으면 아래처럼 후보로 둔다
        inc = b.new("error", "process_aborted" if x.execution_type == "process" else "function_aborted",
                    x.execution_id, x.end_event_id)
        b.add(inc, x.start_event_id, "boundary")
        lines, linked = list(subtree[x.execution_id]), []
        targets = [f for e in subtree[x.execution_id] for f in calls.get(e.event_id, [])]
        # -337: Step의 자식으로 이어진 Function 중단도 call처럼 합친다(그 줄은 이미 subtree에 있다)
        targets += [f for f in _descendants(children, x.execution_id) if execs[f].execution_type == "function"
                    and aborted(execs[f])]
        for f in targets:
            if f not in absorbed:
                absorbed.add(f)
                linked.append(f)
                b.add(inc, execs[f].start_event_id, "boundary")
                lines += subtree[f]
        lines = list({e.event_id: e for e in lines}.values())  # 자손이면서 call 대상인 Function의 줄을 두 번 세지 않는다
        found = [e for e in lines if e.event_type == "error"]
        for e in lines:
            if e.event_id in signals:
                b.add(inc, e.event_id, 'related')
                absorbed.add(e.event_id)
            elif e.event_type in ("error", "process_result", "function_end", "process_end") and e.level == "ERROR":
                b.add(inc, e.event_id, "related")
            elif e.level == "WARN" and e.event_type not in _ALARM_ORDER:
                b.add(inc, e.event_id, "preceding")
        absorbed.update(e.event_id for e in found)
        start, end = events[x.start_event_id] if x.start_event_id else None, events[x.end_event_id]
        inc["metrics"]["linked_execution_ids"] = linked
        b.item(inc, "error.count", len(found), "count", [e.event_id for e in found] or [end.event_id])
        b.duration(inc, "execution.duration", start, end)
        _alarm_window(b, inc, start, end, lines, alarm_incidents, alarm_observed)

    # 2. 남은 ERROR: 같은 실행·같은 문장 템플릿
    groups = defaultdict(list)
    for e in errors:
        if e.event_id in absorbed:
            continue
        owner = attribution.get(e.event_id)
        groups[(owner, _template_of(e.attrs.get("error") or e.message)) if owner else e.event_id].append(e)
    for found in groups.values():
        first = found[0]
        owner = attribution.get(first.event_id)
        inc = b.new("error", "error", owner, first.event_id)
        for e in found[1:]:
            b.add(inc, e.event_id, "related")
        if owner:
            x = execs[owner]
            for w in warns.get(owner, []):
                if order[w.event_id] < order[first.event_id]:
                    b.add(inc, w.event_id, "preceding")
            end_id = x.end_event_id or x.metrics.get("boundary_event_id")
            b.add(inc, x.start_event_id, "boundary")
            b.add(inc, end_id, "boundary")
            b.duration(inc, "execution.duration", events.get(x.start_event_id), events.get(end_id), "end_not_recorded")
        b.item(inc, "error.count", len(found), "count", [e.event_id for e in found])

    # Observed error markers that a body rule could not classify as error.
    # Do not change the event type, promote a numeric code to a sensor value,
    # or count these as confirmed errors in the existing error.count metric.
    for event_id, basis in signals.items():
        if event_id in absorbed:
            continue
        e = events[event_id]
        owner = attribution.get(event_id) if e.ts is not None else None
        inc = b.new('error', 'error_signal_candidate', owner, event_id)
        inc['metrics'].update(observation='ERROR_SIGNAL_CANDIDATE', signal_basis=basis,
                              parsed_event_type=e.event_type, review_required=True)
        if owner:
            x = execs[owner]
            b.add(inc, x.start_event_id, 'boundary')
            b.add(inc, x.end_event_id, 'boundary')

    # 3. 구조 이상
    for x in execs.values():
        rule = x.pairing_status
        if x.execution_type == "subfunction" and rule == "boundary_only":
            # Subfunction은 늘 End를 찍는다. 부모 Function이 ABORTED면 중단에 딸린 것이라 따로 세지 않는다
            if aborted(execs[x.parent_execution_id]):
                continue
            rule = "subfunction_end_missing"
        elif x.execution_type == "step" or rule not in ("missing_end", "orphan_end", "duplicate_run"):
            continue
        elif x.execution_type == "process" and x.metrics.get("before_first_run"):
            continue
        inc = b.new("structure", rule, x.execution_id, x.start_event_id or x.end_event_id)
        quality = x.metrics.get('parsing_quality')
        if quality:
            inc['metrics'].update(parsing_quality=quality, review_required=True)
            for event_id in quality['sample_event_ids']:
                b.add(inc, event_id, 'related')
        if rule == "subfunction_end_missing":
            inc["metrics"]["observation"] = "END_NOT_RECORDED"
            b.add(inc, x.metrics.get("boundary_event_id"), "boundary")
        elif rule == "missing_end":
            inc["metrics"].update(observation="END_NOT_RECORDED",
                                  missing_end_candidate=x.metrics.get("missing_end_candidate"))
            last = x.metrics.get("last_record_event_id")
            if last:
                b.add(inc, last, "boundary")
                b.duration(inc, "execution.silence", events[last], None, end_ts=last_ts.get(last))
    _post_missing(b, execs, events)

    out = [b.done(inc) for inc in alarm_incidents + b.incidents]
    return sorted(out, key=lambda i: i.incident_id)


class _Builder:
    def __init__(self, events, execs, duplicate, rules_version):
        self.events, self.execs, self.duplicate, self.rules = events, execs, duplicate, rules_version
        self.incidents = []

    def new(self, candidate_type, rule_id, execution_id, trigger, *, keep=True):
        inc = {"id": f"{rule_id}:{trigger}", "exec": execution_id, "type": candidate_type, "evidence": {},
               "metrics": {"rule_id": rule_id, "rules_version": self.rules, "items": []}}
        self.add(inc, trigger, "trigger")
        if keep:
            self.incidents.append(inc)
        return inc

    def add(self, inc, event_id, role):
        if event_id is None:
            return
        inc["evidence"].setdefault(event_id, role)
        twin = self.duplicate.get(event_id)
        if twin is not None:  # sequence 쪽 같은 기록도 근거로 남긴다
            inc["evidence"].setdefault(twin, "related")

    def item(self, inc, key, value, unit, refs, *, occurrence=1, null_reason=None):
        """D05 metrics 항목. value가 null이면 이유가 있고, 관측된 0은 그대로 둔다."""
        inc["metrics"]["items"].append({"metric_key": key, "occurrence": occurrence, "value": value, "unit": unit,
                                        "null_reason": None if value is not None else null_reason,
                                        "evidence_refs": refs, "rules_version": self.rules})

    def duration(self, inc, key, start, end, missing="end_not_recorded", *, end_ts=None, occurrence=1):
        refs = [e.event_id for e in (start, end) if e is not None]
        if start is None or (end is None and end_ts is None):
            return self.item(inc, key, None, "ms", refs, occurrence=occurrence, null_reason=missing)
        us, reason = elapsed_us(start.ts, end.ts if end is not None else end_ts)
        self.item(inc, key, None if us is None else us / 1000, "ms", refs, occurrence=occurrence, null_reason=reason)

    def done(self, inc):
        if not inc["evidence"]:  # 근거 없는 사건은 만들지 않는다(조회 API의 INCIDENT_EVIDENCE_INVALID)
            raise ValueError(f"incident without evidence: {inc['id']}")
        trigger = self.events[next(e for e, role in inc["evidence"].items() if role == "trigger")]
        x = self.execs.get(inc["exec"])
        while x is not None and x.execution_type not in ("process", "step"):  # -337: Step 아래 Function도 공정 사건
            x = self.execs.get(x.parent_execution_id)
        tier = 1 if x is not None else 2
        rule, key = inc["metrics"]["rule_id"], None
        if tier == 2 and rule in ('error', 'error_signal_candidate'):
            key = (rule, trigger.pm, _template_of(trigger.attrs.get("error") or trigger.message))
        elif tier == 2 and rule != "alarm":
            key = (rule, trigger.pm, trigger.submodule, trigger.function)
        return Incident(inc["id"], inc["exec"], inc["type"], inc["metrics"], list(inc["evidence"].items()),
                        (key, trigger.ts, tier))


def _descendants(children, root):
    stack, out = list(children.get(root, [])), []
    while stack:
        node = stack.pop()
        out.append(node)
        stack.extend(children.get(node, []))
    return sorted(out)


def _alarms(b, alarms, attribution):
    """같은 PM·알람 ID의 ACT~CLR 구간. 시각 미상·PM/ID 없는 ACT는 구간을 몰라 따로 둔다."""
    keyed = defaultdict(list)
    out = []
    for e in alarms:
        alarm_id = e.attrs.get("alarm_id")
        if e.pm is None or alarm_id is None or ts_micros(e.ts) is None:
            if e.event_type == "alarm_act":
                inc = b.new("alarm", "alarm", attribution.get(e.event_id), e.event_id, keep=False)
                b.item(inc, "alarm.act_count", 1, "count", [e.event_id])
                b.item(inc, "alarm.active_duration", None, "ms", [e.event_id], null_reason="unknown_time")
                out.append(inc)
            continue
        # ponytail: 모듈 로그 `[4101]`과 SCAMS `[0004101]`을 같은 ID로 본다(생성기는 7자리로 채움). 실제 형식 확인 후 조정
        keyed[(e.pm, str(alarm_id).lstrip("0") or "0")].append(e)
    for lines in keyed.values():
        lines.sort(key=lambda e: (ts_micros(e.ts), _ALARM_ORDER[e.event_type], e.event_id))
        episodes = []  # [사건, ACT 줄들, 첫 CLR]
        for e in lines:
            owner = attribution.get(e.event_id)
            cur = episodes[-1] if episodes else None
            if e.event_type == "alarm_act":
                if cur is None or cur[2] is not None or (owner and cur[0]["exec"] and owner != cur[0]["exec"]):
                    cur = [b.new("alarm", "alarm", owner, e.event_id, keep=False), [], None]
                    episodes.append(cur)
                else:
                    b.add(cur[0], e.event_id, "related")
                cur[0]["exec"] = cur[0]["exec"] or owner
                cur[1].append(e)
            elif cur is not None:
                b.add(cur[0], e.event_id, "boundary" if e.event_type == "alarm_clr" else "related")
                if e.event_type == "alarm_clr" and cur[2] is None:
                    cur[2] = e
        for n, (inc, acts, cleared) in enumerate(episodes, 1):
            # 같은 시각의 ACT는 출처만 다른 같은 발생(모듈 로그·SCAMS)이라 한 번 센다
            b.item(inc, "alarm.act_count", len({e.ts for e in acts}), "count", [e.event_id for e in acts], occurrence=n)
            b.duration(inc, "alarm.active_duration", acts[0], cleared, "not_cleared", occurrence=n)
            out.append(inc)
    return out


def _alarm_window(b, inc, start, end, lines, alarm_incidents, observed):
    """중단 실행 구간의 같은 PM 알람 사건. 귀속으로 확인되면 attributed, 시각만 겹치면 time_only."""
    inside = {e.event_id for e in lines}
    lo, hi = ts_micros(start.ts) if start else None, ts_micros(end.ts)
    pm = (start or end).pm
    links, refs = {}, []
    # ponytail: 중단 사건마다 알람 사건 전체를 훑는다(O(중단×알람)). 느려지면 PM별 시각 정렬 + bisect
    for alarm in alarm_incidents:
        acts = [eid for eid in alarm["evidence"] if b.events[eid].event_type == "alarm_act"]
        hit = [eid for eid in acts if eid in inside]
        link = "attributed" if hit else None
        if not hit and lo is not None and hi is not None:
            hit = [eid for eid in acts if b.events[eid].pm == pm and ts_micros(b.events[eid].ts) is not None
                   and lo <= ts_micros(b.events[eid].ts) <= hi]
            link = "time_only" if hit else None
        if link:
            links[alarm["id"]] = link
            refs.append(acts[0])
            for eid in hit:
                b.add(inc, eid, "related")
    inc["metrics"]["alarm_links"] = [{"incident_id": k, "link": v} for k, v in links.items()]
    refs = refs or [end.event_id]
    if observed:
        b.item(inc, "alarm.window_count", len(links), "count", refs)
    else:
        b.item(inc, "alarm.window_count", None, "count", refs, null_reason="alarm_not_observed")


def _post_missing(b, execs, events):
    """POST가 관측되는 PM에서 SUCCESS PROC 뒤 다음 PROC 전까지 POST가 없다. 시각 미상 공정이 있으면 보지 않는다."""
    by_pm = defaultdict(list)
    for x in execs.values():
        if x.execution_type == "process" and x.start_event_id:
            e = events[x.start_event_id]
            by_pm[e.pm].append((ts_micros(e.ts), e.event_id, e.process_type, x))
    for runs in by_pm.values():
        if any(t is None for t, *_ in runs) or all(kind != "POST" for _, _, kind, _ in runs):
            continue
        runs.sort(key=lambda r: (r[0], r[1]))
        for (_, _, kind, x), (_, nxt_id, nxt_kind, _) in zip(runs, runs[1:]):
            if (kind == "PROC" and nxt_kind == "PROC" and x.pairing_status == "paired"
                    and events[x.end_event_id].status == "SUCCESS"):
                inc = b.new("structure", "post_missing", x.execution_id, x.end_event_id)
                b.add(inc, nxt_id, "boundary")
                b.item(inc, "post.count", 0, "count", [x.end_event_id, nxt_id])



KEEP_EVIDENCE, KEEP_OCCURRENCES = 20, 50  # 묶음 하나의 근거·발생 목록 상한(상세 근거 1,000개·1MiB 안)


def group_repeats(incidents: Iterable[Incident]) -> List[Incident]:
    """-181: 같은 묶음 키의 사건을 하나로. 첫 발생(시각순)이 사건 ID·trigger·수치이고 다른 발생의 trigger는 related다.

    metrics에 `repeat`(count·first_ts·last_ts·occurrences 앞 50개)와 D05 항목 `repeat.count`를 더한다.
    근거는 앞 발생 20개까지만 붙인다(나머지 원문은 occurrences의 실행으로 찾는다).
    모든 사건에 `selection`을 단다: tier 1 = 공정·Step 사건, 2 = 그 밖. rank는 (tier, 반복 수 적은 순, 첫 시각) 순서다.
    """
    buckets: Dict = {}
    for i in incidents:
        key = i.scope[0] if i.scope else None
        buckets.setdefault(key or ("one", i.incident_id), []).append(i)
    merged = [_merge(sorted(group, key=_when)) for group in buckets.values()]
    ranked = sorted(merged, key=lambda i: (i.metrics["selection"]["tier"], i.metrics["selection"]["repeat_count"],
                                           *_when(i)[:2], i.incident_id))
    for rank, i in enumerate(ranked, 1):
        i.metrics["selection"]["rank"] = rank
    return sorted(merged, key=lambda i: i.incident_id)


def _when(i: Incident):
    ts = i.scope[1] if i.scope else None
    micros = ts_micros(ts)
    return micros is None, micros or 0, i.incident_id


def _merge(group: List[Incident]) -> Incident:
    first = group[0]
    tier = first.scope[2] if first.scope else 1
    metrics = {**first.metrics, "selection": {"tier": tier, "repeat_count": len(group)}}
    if len(group) == 1:
        return first._replace(metrics=metrics)
    evidence = dict(first.evidence)
    for other in group[1:KEEP_EVIDENCE]:
        for event_id, role in other.evidence:
            evidence.setdefault(event_id, "related" if role == "trigger" else role)
    times = [i.scope[1] for i in group if i.scope and i.scope[1] is not None]
    metrics["repeat"] = {
        "count": len(group), "first_ts": times[0] if times else None, "last_ts": times[-1] if times else None,
        "occurrences": [{"incident_id": i.incident_id, "execution_id": i.execution_id, "ts": i.scope[1] if i.scope else None}
                        for i in group[:KEEP_OCCURRENCES]],
        "truncated": len(group) > KEEP_OCCURRENCES}
    triggers = [e for i in group[:KEEP_EVIDENCE] for e, role in i.evidence if role == "trigger"]
    metrics["items"] = [*first.metrics["items"], {
        "metric_key": "repeat.count", "occurrence": 1, "value": len(group), "unit": "count", "null_reason": None,
        "evidence_refs": triggers, "rules_version": first.metrics["rules_version"]}]
    return first._replace(metrics=metrics, evidence=list(evidence.items()))
