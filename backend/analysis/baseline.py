"""정상 기준 항목 대응·통계·실행 편차(docs/requirements/DOMAIN_DECISIONS.md D06).

-72 계층에서 공정 실행의 항목 값을 뽑고(observe), 표본으로 항목별 통계와 허용 범위를 만들고(build_items),
현재 실행을 그 기준과 비교한다(compare). 저장·API는 -81, 히트맵 셀은 -82, 사건 후보 연결은 -182(deviation_incidents).
- 항목은 수행 시간만: 공정 전체(`process`)와 Step(`step:{번호}:{이름}`). 같은 Step이 다시 나오면 occurrence 2.
  Step은 End가 없어 경계(다음 Step·공정 노트·공정 End)까지다. 파라미터는 Function이 Step에 확인된 관계로
  이어지지 않아(D01) 아직 뽑지 않는다(5차 멘토링 질문, 10-30 결정).
- 입력 평균·표준편차를 받지 않고 표본 값에서 Decimal로 다시 계산한다. σ는 모집단 표준편차다.
- 값 결측·단위 불일치 표본은 그 항목에서만 빼고 이유를 남긴다. 누락 회차를 다음 회차로 당겨 맞추지 않는다.
- 후보: 수행 시간은 평균 대비 |편차| > deviation_percent(strict), 파라미터는 허용 범위 밖.
"""

from collections import Counter
from decimal import Decimal
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from analysis.hierarchy import Hierarchy
from analysis.incidents import Incident
from analysis.ordering import elapsed_us

LOW_SAMPLE = 5  # D06: 5개 미만 경고. 운영 정확도 보증이 아니라 초기 정책


class Observation(NamedTuple):
    """공정 실행 하나의 항목 값. value가 None이면 null_reason이 있다."""

    key: str
    occurrence: int
    kind: str  # duration | parameter
    unit: str
    value: Optional[Decimal]
    null_reason: Optional[str]
    event_ids: Tuple[str, ...]  # 값의 근거(시작·끝 줄)


class ItemRequest(NamedTuple):
    """BaselineItemRequest. range는 RangePolicy dict(mode, percent, lower, upper)."""

    key: str
    occurrence: int
    kind: str
    unit: str
    range: dict


def observe(hierarchy: Hierarchy, events: Dict) -> Dict[str, List[Observation]]:
    """공정 execution_id → 항목 값. events는 event_id → ParsedEvent."""
    steps: Dict[str, list] = {}
    for x in hierarchy.executions:
        if x.execution_type == "step":
            steps.setdefault(x.parent_execution_id, []).append(x)
    out = {}
    for x in hierarchy.executions:
        if x.execution_type != "process":
            continue
        values = [_duration("process", 1, events, x.start_event_id, x.end_event_id)]
        seen = Counter()
        for s in sorted(steps.get(x.execution_id, []), key=lambda s: s.ordinal):
            key = f"step:{s.step_no}:{events[s.start_event_id].attrs.get('step_name')}"
            seen[key] += 1
            values.append(_duration(key, seen[key], events, s.start_event_id, s.metrics.get("boundary_event_id")))
        out[x.execution_id] = values
    return out


def _duration(key, occurrence, events, start, end) -> Observation:
    ids = tuple(i for i in (start, end) if i)
    if start is None or end is None:
        return Observation(key, occurrence, "duration", "ms", None, "end_not_recorded", ids)
    us, reason = elapsed_us(events[start].ts, events[end].ts)
    return Observation(key, occurrence, "duration", "ms", None if us is None else Decimal(us) / 1000, reason, ids)


def scope_mismatch(process, events: Dict, scope: dict) -> List[str]:
    """공정이 기준 범위(pm·recipe·process_type·profile_version)와 맞지 않는 필드. recipe는 -72 메타데이터가 confirmed일 때만."""
    run = events.get(process.start_event_id) if process.start_event_id else None
    if run is None:
        return ["process_run_missing"]
    recipe = process.metrics.get("metadata_refs", {}).get("recipe", {})
    observed = {"pm": run.pm, "process_type": run.process_type, "profile_version": run.profile_version,
                "recipe": run.attrs.get("recipe") if recipe.get("status") == "confirmed" else None}
    return [k for k in ("pm", "recipe", "process_type", "profile_version") if observed[k] != scope[k]]


def sample_reasons(process, events: Dict, scope: dict) -> List[str]:
    """학습 표본으로 못 쓰는 실행 쪽 이유(D06). 작업 terminal·coverage·후보 포함 선택은 호출하는 쪽(-81)이 본다."""
    reasons = []
    end = events.get(process.end_event_id) if process.end_event_id else None
    if process.pairing_status != "paired" or end is None or end.status != "SUCCESS":
        reasons.append("incomplete_or_unsuccessful")
    reasons += [f"{k}_mismatch" for k in scope_mismatch(process, events, scope)]
    return reasons


class BaselineResult(NamedTuple):
    items: List[dict]  # BaselineItem(sample_refs는 (job_id, event_id) 쌍. Citation 변환은 -81)
    excluded: List[dict]  # 항목별로 뺀 표본 {key, occurrence, job_id, execution_id, reason}
    errors: List[dict]  # 만들 수 없는 항목 {key, occurrence, reason}
    warnings: List[str]


def build_items(samples: Iterable[Tuple[str, str, List[Observation]]], requests: Iterable[ItemRequest]) -> BaselineResult:
    """samples: (job_id, execution_id, 그 실행의 observe 결과). 포함 결정이 끝난 표본만 넘긴다."""
    samples = list(samples)
    items, excluded, errors, warnings = [], [], [], []
    for req in requests:
        values, refs = [], []
        for job_id, execution_id, observations in samples:
            got = next((o for o in observations if (o.key, o.occurrence) == (req.key, req.occurrence)), None)
            reason = ("missing_item" if got is None else "unit_mismatch" if got.unit != req.unit
                      else "kind_mismatch" if got.kind != req.kind else got.null_reason if got.value is None else None)
            if reason:
                excluded.append({"key": req.key, "occurrence": req.occurrence, "job_id": job_id,
                                 "execution_id": execution_id, "reason": reason})
                continue
            values.append(got.value)
            refs += [(job_id, i) for i in got.event_ids]
        policy = sample_policy(values)
        if not policy["valid"]:
            errors.append({"key": req.key, "occurrence": req.occurrence, "reason": "no_valid_samples"})
            continue
        mean, stddev = _mean(values), _stddev(values)
        bounds = allowed_range(req.range, mean, stddev, min(values), max(values), duration=req.kind == "duration")
        if isinstance(bounds, str):
            errors.append({"key": req.key, "occurrence": req.occurrence, "reason": bounds})
            continue
        warnings += [f"{w}:{req.key}#{req.occurrence}" for w in policy["warnings"]]
        items.append({"key": req.key, "occurrence": req.occurrence, "kind": req.kind, "unit": req.unit,
                      "sample_count": len(values), "mean": float(mean), "stddev": float(stddev),
                      "min": float(min(values)), "max": float(max(values)),
                      "lower": float(bounds[0]), "upper": float(bounds[1]), "sample_refs": refs, "range": req.range})
    return BaselineResult(items, excluded, errors, warnings)


def sample_policy(values: List) -> dict:
    """D06 표본 수 정책. 최소 1개, 5개 미만 경고, 1개면 σ=0 경고(domain_review_reference sample_policy와 같다)."""
    count = len(values)
    warnings = ["low_sample_count"] if 0 < count < LOW_SAMPLE else []
    if count == 1:
        warnings.append("zero_stddev")
    return {"valid": count >= 1, "sample_count": count, "warnings": warnings,
            "sigma_available": count > 1 and len(set(values)) > 1}


def allowed_range(policy: dict, mean: Decimal, stddev: Decimal, low: Decimal, high: Decimal, *, duration: bool):
    """(lower, upper) 또는 만들 수 없는 이유. percent는 평균 절댓값 기준, 수행 시간 하한은 0."""
    mode = policy["mode"]
    if mode == "min_max":
        lower, upper = low, high
    elif mode == "mean_3sigma":
        lower, upper = mean - 3 * stddev, mean + 3 * stddev
    elif mode == "percent":
        percent = Decimal(str(policy["percent"]))
        if not 0 < percent <= 50:
            return "invalid_percent"
        if mean == 0:
            return "zero_mean"
        lower, upper = mean - abs(mean) * percent / 100, mean + abs(mean) * percent / 100
    elif mode == "manual":
        lower, upper = Decimal(str(policy["lower"])), Decimal(str(policy["upper"]))
        if not lower < upper:
            return "invalid_manual_range"
    else:
        return "unknown_range_mode"
    if duration:
        lower = max(lower, Decimal(0))
        if upper < lower:
            return "invalid_manual_range"
    return lower, upper


def deviation(value, reference, unit: str, reference_unit: str, threshold_percent) -> dict:
    """평균 대비 편차 %. strict > 경계를 Decimal로(domain_review_reference deviation과 같은 판정)."""
    null = ("unit_mismatch" if unit != reference_unit
            else "missing_value" if value is None or reference is None else None)
    if null is None and Decimal(str(reference)) == 0:
        null = "zero_reference"
    if null:
        return {"percent": None, "candidate": None, "null_reason": null}
    value, reference = Decimal(str(value)), Decimal(str(reference))
    percent = (value - reference) / abs(reference) * 100
    return {"percent": percent, "candidate": abs(percent) > Decimal(str(threshold_percent)), "null_reason": None}


def compare(observations: List[Observation], items: List[dict], *, deviation_percent) -> List[dict]:
    """현재 공정 실행을 기준 항목과 비교. 항목마다 값·편차·σ·범위 이탈·후보와 비교 불가 이유."""
    out = []
    for item in items:
        got = next((o for o in observations if (o.key, o.occurrence) == (item["key"], item["occurrence"])), None)
        value = got.value if got is not None else None
        mean, stddev = Decimal(str(item["mean"])), Decimal(str(item["stddev"]))
        unit = got.unit if got is not None else item["unit"]
        dev = deviation(value, mean, unit, item["unit"], deviation_percent)
        reason = ("missing_item" if got is None else got.null_reason if value is None else dev["null_reason"])
        comparable = reason is None
        outside = comparable and not Decimal(str(item["lower"])) <= value <= Decimal(str(item["upper"]))
        out.append({
            "key": item["key"], "occurrence": item["occurrence"], "kind": item["kind"], "unit": item["unit"],
            "value": float(value) if value is not None else None, "mean": item["mean"],
            "percent": float(dev["percent"]) if comparable else None,
            "sigma": float((value - mean) / stddev) if comparable and stddev else None,
            "sigma_reason": None if not comparable or stddev else "zero_stddev",
            "out_of_range": outside if comparable else None,
            "candidate": (dev["candidate"] if item["kind"] == "duration" else outside) if comparable else False,
            "reason": reason, "event_ids": list(got.event_ids) if got is not None else [],
        })
    return out


def _mean(values: List[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def _stddev(values: List[Decimal]) -> Decimal:
    mean = _mean(values)
    return (sum(((v - mean) ** 2 for v in values), Decimal(0)) / len(values)).sqrt()


DEVIATION_RULE = "duration_deviation"


def deviation_incidents(segs, hierarchy: Hierarchy, baselines: Dict[tuple, dict], *, deviation_percent,
                        rules_version: str):
    """-182: 기준을 고른 (레시피, 공정 종류)의 공정을 compare → 후보 항목이 있으면 공정당 사건 하나(D05 같은 실행 묶음).

    baselines: (recipe, process_type) → {"baseline_id", "version", "items"(저장된 BaselineItem)}.
    recipe는 -72 메타데이터가 confirmed일 때 그 근거 줄의 값이다. 같은 작업이라 모듈·프로파일은 접수에서 맞췄다.
    돌려주는 값: (사건, 공정 execution_id → 비교한 baseline_id). 후보가 없어도 비교한 공정은 baseline_id를 남긴다.
    """
    needed = set()
    for x in hierarchy.executions:
        if x.execution_type in ("process", "step"):
            needed.update(i for i in (x.start_event_id, x.end_event_id, x.metrics.get("boundary_event_id")) if i)
        if x.execution_type == "process":
            needed.update(x.metrics.get("metadata_refs", {}).get("recipe", {}).get("event_ids", [])[:1])
    events = {e.event_id: e for s in segs for e in s.events if e.event_id in needed}
    observed = observe(hierarchy, events)
    incidents, applied = [], {}
    for x in hierarchy.executions:
        run = events.get(x.start_event_id) if x.execution_type == "process" and x.start_event_id else None
        recipe = x.metrics.get("metadata_refs", {}).get("recipe", {}) if run else {}
        if recipe.get("status") != "confirmed":
            continue
        baseline = baselines.get((events[recipe["event_ids"][0]].attrs.get("recipe"), run.process_type))
        if baseline is None:
            continue
        applied[x.execution_id] = baseline["baseline_id"]
        rows = compare(observed[x.execution_id], baseline["items"], deviation_percent=deviation_percent)
        found = [r for r in rows if r["candidate"]]
        if not found:
            continue
        items = [{"metric_key": "duration.deviation", "item_key": r["key"], "occurrence": r["occurrence"],
                  "value": r["percent"], "unit": "%", "null_reason": None, "evidence_refs": r["event_ids"],
                  "rules_version": rules_version, "observed_ms": r["value"], "mean_ms": r["mean"],
                  "sigma": r["sigma"], "sigma_reason": r["sigma_reason"], "out_of_range": r["out_of_range"]}
                 for r in found]
        boundary = list(dict.fromkeys(i for r in found for i in r["event_ids"] if i != x.start_event_id))
        incidents.append(Incident(
            f"{DEVIATION_RULE}:{x.start_event_id}", x.execution_id, "duration",
            {"rule_id": DEVIATION_RULE, "rules_version": rules_version, "baseline_id": baseline["baseline_id"],
             "baseline_version": baseline["version"], "threshold_percent": deviation_percent, "items": items,
             "compared_count": sum(r["reason"] is None for r in rows),
             "not_compared": [{"item_key": r["key"], "occurrence": r["occurrence"], "reason": r["reason"]}
                              for r in rows if r["reason"]]},
            [(x.start_event_id, "trigger")] + [(i, "boundary") for i in boundary], (None, run.ts, 1)))
    return incidents, applied
