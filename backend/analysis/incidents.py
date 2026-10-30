"""사건 후보와 수치 근거(docs/requirements/DOMAIN_DECISIONS.md D05, P2_INTEGRATION_DECISIONS.md 2장).

-72 계층(build_hierarchy)과 원문 이벤트로 incident·incident_evidence 행을 만든다. 저장은 -84, 최종 4분류는 AI(-79/-85).
- error: 실제 End가 ABORTED인 공정·Function은 그 End가 기준점인 사건 하나다. 공정 오류 줄의 call 링크로 확인된
  Function은 공정 사건에 합친다. 그 밖의 ERROR 줄은 같은 실행·같은 문장 템플릿이면 한 사건이다(실행 경계가 곧 구간).
  귀속 실행이 없는 ERROR는 구간을 확인할 수 없어 줄마다 따로 둔다.
- WARN 줄(알람 제외)은 같은 실행의 사건이 있을 때만 preceding 근거다. 혼자서는 후보가 아니다.
- alarm: 같은 PM·같은 알람 ID의 ACT부터 CLR까지가 한 구간이다. 다른 실행에서 다시 ACT하면 새 사건이다.
  알람 로그(SCAMS)와 모듈 로그의 같은 알람은 둘 다 근거로 남긴다(중복 출처를 지우지 않음).
- structure: End 미기록(missing_end, 10분 여부는 missing_end_candidate로 확신도만)·orphan_end·duplicate_run,
  부모 Function이 SUCCESS로 닫았는데 End가 없는 Subfunction(boundary_only. 부모가 ABORTED면 중단 사건 쪽),
  그리고 POST가 관측되는 PM에서 SUCCESS PROC 뒤 다음 PROC 전까지 POST가 없음(멘토 10-29 설비 알람).
  range_cut은 관측 한계라 후보가 아니다(웨이퍼 타일의 판단 불가).
- 중단 사건의 같은 PM 알람은 실행에 귀속됐으면 attributed, 시각만 겹치면 time_only로 적는다. 원인으로 확정하지 않는다.
- 알람 로그를 관측하지 못한 작업에서 알람 수는 0이 아니라 null(alarm_not_observed)이다.
"""

from collections import defaultdict
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from analysis.hierarchy import Hierarchy, Segment
from analysis.ordering import elapsed_us, ts_micros
from parsing.error_dictionary import _template_of

_ALARM_ORDER = {"alarm_act": 0, "alarm_rcv": 1, "alarm_clr": 2}  # 같은 시각이면 발생 → 수신 → 처리


class Incident(NamedTuple):
    """incident 한 행과 그 incident_evidence. metrics는 metrics_json."""

    incident_id: str
    execution_id: Optional[str]
    candidate_type: str
    metrics: dict
    evidence: List[Tuple[str, str]]  # (event_id, role). 중복 없음, 결정적 순서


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
    b = _Builder(events, duplicate, rules_version)

    def aborted(x):
        return x.end_event_id is not None and events[x.end_event_id].status == "ABORTED"

    watched = {x.execution_id for x in execs.values() if x.execution_type in ("process", "function") and aborted(x)}
    watched.update(f for targets in calls.values() for f in targets if f in execs)
    subtree = defaultdict(list)  # watched 실행 → 자기·자손에 귀속된 원본 줄(원문 순서)
    errors, warns, alarms, last_ts, order = [], defaultdict(list), [], {}, {}
    silent = {x.metrics.get("last_record_event_id") for x in execs.values()} - {None}
    for seg in segments:
        if seg.events[0].log_type == "sequence":
            continue
        observed = next((e.ts for e in reversed(seg.events) if e.ts is not None), None)
        for e in seg.events:
            if e.event_id in silent:  # 10분 규칙과 같은 관측 끝(-72 _attribute)
                last_ts[e.event_id] = observed
            owner = attribution.get(e.event_id)
            node = owner
            while node is not None:
                if node in watched:
                    subtree[node].append(e)
                node = execs[node].parent_execution_id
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
        inc = b.new("error", "process_aborted" if x.execution_type == "process" else "function_aborted",
                    x.execution_id, x.end_event_id)
        b.add(inc, x.start_event_id, "boundary")
        lines, linked = list(subtree[x.execution_id]), []
        for e in subtree[x.execution_id]:
            for f in calls.get(e.event_id, []):
                if f not in absorbed:
                    absorbed.add(f)
                    linked.append(f)
                    b.add(inc, execs[f].start_event_id, "boundary")
                    lines += subtree[f]
        found = [e for e in lines if e.event_type == "error"]
        for e in lines:
            if e.event_type in ("error", "process_result", "function_end", "process_end") and e.level == "ERROR":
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
        inc = b.new("structure", rule, x.execution_id, x.start_event_id or x.end_event_id)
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
    def __init__(self, events, duplicate, rules_version):
        self.events, self.duplicate, self.rules = events, duplicate, rules_version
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
        return Incident(inc["id"], inc["exec"], inc["type"], inc["metrics"], list(inc["evidence"].items()))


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

