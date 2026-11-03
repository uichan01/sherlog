"""정상 기준 항목 대응·통계·실행 편차(docs/requirements/DOMAIN_DECISIONS.md D06).

-72 계층에서 공정 실행의 항목 값을 뽑고(observe), 표본으로 항목별 통계와 허용 범위를 만들고(build_items),
현재 실행을 그 기준과 비교한다(compare). 저장·API는 -81, 히트맵 셀은 -82, 사건 후보 연결은 -182(deviation_incidents).
- 수행 시간 항목: 공정 전체(`process`)와 Step(`step:{번호}:{이름}`). 같은 Step이 다시 나오면 occurrence 2.
  Step은 End가 없어 경계(다음 Step·공정 노트·공정 End)까지다.
- 파라미터 항목(-186): `param:{값 주인}:{이름}`(예 `param:submodule2:temp`). Function은 공정·Step에 확인된 관계로
  이어지지 않으므로(D01) 공정 Run~End 시각 안, 같은 PM에서 관측된 값만 쓴다(원인 연결이 아니라 "공정 시간에 관측").
  값은 Function 실행(Subfunction 줄은 부모 Function)마다 평균 하나이고, 한 공정에서 여러 개가 나온다(occurrence 1..n,
  시각순). 기준은 모든 표본의 실행 평균을 한데 모아 통계를 내고, 비교는 대상 공정의 실행마다 한다.
- 입력 평균·표준편차를 받지 않고 표본 값에서 Decimal로 다시 계산한다. σ는 모집단 표준편차다.
- 값 결측·단위 불일치 표본은 그 항목에서만 빼고 이유를 남긴다. 누락 회차를 다음 회차로 당겨 맞추지 않는다.
- 후보: 수행 시간은 평균 대비 |편차| > deviation_percent(strict), 파라미터는 허용 범위 밖.
"""

from collections import Counter
from decimal import Decimal
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from analysis.hierarchy import Hierarchy
from analysis.incidents import Incident
from analysis.ordering import elapsed_us, ts_micros

LOW_SAMPLE = 5  # D06: 5개 미만 경고. 운영 정확도 보증이 아니라 초기 정책
MAX_PARAMETER_REFS = 400  # -85 BaselineStatistic.sample_refs 상한. 통계는 모든 값으로 내고 인용만 앞 400개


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


class Reading(NamedTuple):
    """파라미터 줄의 수치 하나(-186)."""

    ts: int  # 마이크로초
    pm: Optional[str]
    function_id: str  # 그 줄이 귀속된 Function(Subfunction이면 부모 Function)
    key: str
    unit: str
    value: Decimal
    event_id: str


def param_key(owner, name) -> str:
    return f"param:{owner}:{name}" if owner else f"param:{name}"


def readings(events: Iterable, attribution: Dict[str, str], parents: Dict[str, Tuple[str, Optional[str]]]) -> List[Reading]:
    """param 줄 → 시각순 Reading. parents는 execution_id → (execution_type, parent_execution_id).

    시각이 없거나 숫자가 아닌 값, Function에 귀속되지 않은 줄은 쓰지 않는다. 단위가 없으면 unknown(D05).
    """
    out = []
    for e in events:
        micros = ts_micros(e.ts) if e.event_type == "param" else None
        node = attribution.get(e.event_id) if micros is not None else None
        while node is not None and parents.get(node, ("", None))[0] != "function":
            node = parents.get(node, ("", None))[1]
        if node is None:
            continue
        for p in e.params:
            name, value, unit = (p.name, p.value, p.unit) if hasattr(p, "name") else p
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value:
                out.append(Reading(micros, e.pm, node, param_key(e.attrs.get("owner"), name), unit or "unknown",
                                   Decimal(str(value)), e.event_id))
    return sorted(out)


def parameter_observations(found: List[Reading], pm, start, end) -> List[Observation]:
    """[start, end] 마이크로초 안, 같은 PM의 Reading → Function 실행마다 평균 하나(첫 값 시각순 occurrence)."""
    runs: Dict[tuple, List[Reading]] = {}
    for r in found:
        if r.pm == pm and start <= r.ts <= end:
            runs.setdefault((r.key, r.unit, r.function_id), []).append(r)
    out, seen = [], Counter()
    for (key, unit, _), group in sorted(runs.items(), key=lambda kv: (kv[1][0].ts, kv[0])):
        seen[key] += 1
        out.append(Observation(key, seen[key], "parameter", unit, _mean([r.value for r in group]), None,
                               tuple(r.event_id for r in group)))
    return out


def observe(hierarchy: Hierarchy, events: Dict, found: Optional[List[Reading]] = None) -> Dict[str, List[Observation]]:
    """공정 execution_id → 항목 값. events는 event_id → ParsedEvent. found(readings)가 있으면 파라미터 항목도.

    파라미터는 공정 Run·End 시각이 둘 다 있을 때만 뽑는다(창을 모르면 비교하지 않음).
    """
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
        if found and x.start_event_id and x.end_event_id:
            start, end = ts_micros(events[x.start_event_id].ts), ts_micros(events[x.end_event_id].ts)
            if start is not None and end is not None:
                values += parameter_observations(found, events[x.start_event_id].pm, start, end)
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
        values, refs, used = [], [], 0
        for job_id, execution_id, observations in samples:
            if req.kind == "parameter":  # 공정 하나에 실행 평균이 여러 개: 모두 모은다
                got = [o for o in observations if o.key == req.key and o.kind == "parameter"]
                fit = [o for o in got if o.unit == req.unit and o.value is not None]
                reason = "missing_item" if not got else "unit_mismatch" if not fit else None
            else:
                one = next((o for o in observations if (o.key, o.occurrence) == (req.key, req.occurrence)), None)
                fit = [one] if one is not None else []
                reason = ("missing_item" if one is None else "unit_mismatch" if one.unit != req.unit
                          else "kind_mismatch" if one.kind != req.kind else one.null_reason if one.value is None else None)
            if reason:
                excluded.append({"key": req.key, "occurrence": req.occurrence, "job_id": job_id,
                                 "execution_id": execution_id, "reason": reason})
                continue
            used += 1
            values += [o.value for o in fit]
            refs += [(job_id, i) for o in fit for i in o.event_ids]
        if req.kind == "parameter":
            refs = refs[:MAX_PARAMETER_REFS]  # ponytail: 인용만 자름, 통계는 전체 값. AI가 모두 인용해야 하면 상한 협의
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
                      "sample_count": used, "mean": float(mean), "stddev": float(stddev),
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
        if item["kind"] == "parameter":
            runs = [o for o in observations if o.key == item["key"] and o.kind == "parameter"]
            out += [_compare_one(item, o, deviation_percent) for o in runs] or [_compare_one(item, None, deviation_percent)]
        else:
            out.append(_compare_one(item, next((o for o in observations if (o.key, o.occurrence) == (item["key"], item["occurrence"])), None),
                                    deviation_percent))
    return out


def _compare_one(item: dict, got: Optional[Observation], deviation_percent) -> dict:
    value = got.value if got is not None else None
    mean, stddev = Decimal(str(item["mean"])), Decimal(str(item["stddev"]))
    unit = got.unit if got is not None else item["unit"]
    dev = deviation(value, mean, unit, item["unit"], deviation_percent)
    reason = ("missing_item" if got is None else got.null_reason if value is None else dev["null_reason"])
    comparable = reason is None
    outside = comparable and not Decimal(str(item["lower"])) <= value <= Decimal(str(item["upper"]))
    return {
        "key": item["key"], "occurrence": got.occurrence if got is not None and item["kind"] == "parameter" else item["occurrence"],
        "kind": item["kind"], "unit": item["unit"],
        "value": float(value) if value is not None else None, "mean": item["mean"],
        "percent": float(dev["percent"]) if comparable else None,
        "sigma": float((value - mean) / stddev) if comparable and stddev else None,
        "sigma_reason": None if not comparable or stddev else "zero_stddev",
        "out_of_range": outside if comparable else None,
        "candidate": (dev["candidate"] if item["kind"] == "duration" else outside) if comparable else False,
        "reason": reason, "event_ids": list(got.event_ids) if got is not None else [],
    }


def _mean(values: List[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def _stddev(values: List[Decimal]) -> Decimal:
    mean = _mean(values)
    return (sum(((v - mean) ** 2 for v in values), Decimal(0)) / len(values)).sqrt()


DEVIATION_RULE = "duration_deviation"
PARAMETER_RULE = "parameter_out_of_range"  # -186. 공정 시간 안 Function 실행 평균이 기준 범위 밖


def deviation_incidents(segs, hierarchy: Hierarchy, baselines: Dict[tuple, dict], *, deviation_percent,
                        rules_version: str):
    """-182/-186: 기준을 고른 (레시피, 공정 종류)의 공정을 compare → 후보가 있으면 공정당 사건 하나(D05 같은 실행 묶음).

    수행 시간 후보는 duration_deviation, 파라미터 후보(허용 범위 밖 Function 실행 평균)는 parameter_out_of_range다.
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
    with_params = any(i["kind"] == "parameter" for b in baselines.values() for i in b["items"])
    events = {e.event_id: e for s in segs for e in s.events if e.event_id in needed}
    found = None
    if with_params:
        parents = {x.execution_id: (x.execution_type, x.parent_execution_id) for x in hierarchy.executions}
        found = readings((e for s in segs for e in s.events if e.event_type == "param"), hierarchy.attribution, parents)
    observed = observe(hierarchy, events, found)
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
        head = {"rules_version": rules_version, "baseline_id": baseline["baseline_id"],
                "baseline_version": baseline["version"]}
        duration = [r for r in rows if r["kind"] == "duration"]
        found_d = [r for r in duration if r["candidate"]]
        if found_d:
            items = [{"metric_key": "duration.deviation", "item_key": r["key"], "occurrence": r["occurrence"],
                      "value": r["percent"], "unit": "%", "null_reason": None, "evidence_refs": r["event_ids"],
                      "rules_version": rules_version, "observed_ms": r["value"], "mean_ms": r["mean"],
                      "sigma": r["sigma"], "sigma_reason": r["sigma_reason"], "out_of_range": r["out_of_range"]}
                     for r in found_d]
            boundary = list(dict.fromkeys(i for r in found_d for i in r["event_ids"] if i != x.start_event_id))
            incidents.append(Incident(
                f"{DEVIATION_RULE}:{x.start_event_id}", x.execution_id, "duration",
                {"rule_id": DEVIATION_RULE, **head, "threshold_percent": deviation_percent, "items": items,
                 "compared_count": sum(r["reason"] is None for r in duration),
                 "not_compared": [{"item_key": r["key"], "occurrence": r["occurrence"], "reason": r["reason"]}
                                  for r in duration if r["reason"]]},
                [(x.start_event_id, "trigger")] + [(i, "boundary") for i in boundary], (None, run.ts, 1)))
        parameter = [r for r in rows if r["kind"] == "parameter"]
        found_p = [r for r in parameter if r["candidate"]]
        if found_p:
            limits = {i["key"]: i for i in baseline["items"] if i["kind"] == "parameter"}
            items = [{"metric_key": "parameter.value", "item_key": r["key"], "occurrence": r["occurrence"],
                      "value": r["value"], "unit": r["unit"], "null_reason": None, "evidence_refs": r["event_ids"],
                      "rules_version": rules_version, "lower": limits[r["key"]]["lower"], "upper": limits[r["key"]]["upper"],
                      "mean": r["mean"], "sigma": r["sigma"], "sigma_reason": r["sigma_reason"], "readings": len(r["event_ids"])}
                     for r in found_p]
            related = list(dict.fromkeys(i for r in found_p for i in r["event_ids"]))
            incidents.append(Incident(
                f"{PARAMETER_RULE}:{x.start_event_id}", x.execution_id, "parameter",
                {"rule_id": PARAMETER_RULE, **head, "observation": "PROCESS_WINDOW", "items": items,
                 "compared_count": sum(r["reason"] is None for r in parameter),
                 "not_compared": [{"item_key": r["key"], "occurrence": r["occurrence"], "reason": r["reason"]}
                                  for r in parameter if r["reason"]]},
                [(x.start_event_id, "trigger"), *[(i, "boundary") for i in (x.end_event_id,) if i],
                 *[(i, "related") for i in related]], (None, run.ts, 1)))
    return incidents, applied


BANDS = ((Decimal(10), "red"), (Decimal(5), "orange"))  # D06 P1 모듈 비교 색: <5 none, 5~10 orange, ≥10 red


def module_comparison(groups: List[List[List[Observation]]], reference: str):
    """-83: 공정군(그룹)마다 Step·공정 수행 시간 평균을 (key, occurrence)로 맞춰 비교한다(웨이퍼끼리 짝짓지 않음).

    groups[i] = 그 그룹의 완료 공정마다 observe 결과. reference = "median"(그룹 평균의 중앙값) | "first"(첫 그룹 평균).
    값이 없는 그룹은 0으로 채우지 않고 missing_item, 기준이 0이면 delta_percent null(zero_reference).
    돌려주는 값: (cells, top_items). top_items는 항목별 최대 |delta_percent|가 큰 순 4개, 동률은 key·occurrence 순.
    """
    items = sorted({(o.key, o.occurrence) for group in groups for runs in group for o in runs
                    if o.kind == "duration" and o.unit == "ms"}, key=_item_order)
    cells, worst = [], {}
    for key, occurrence in items:
        means = []
        for group in groups:
            values = [o.value for runs in group for o in runs
                      if (o.key, o.occurrence) == (key, occurrence) and o.unit == "ms" and o.value is not None]
            means.append((_mean(values) if values else None, len(values)))
        present = [m for m, _ in means if m is not None]
        ref = means[0][0] if reference == "first" else _median(present) if present else None
        for index, (mean, count) in enumerate(means):
            cell = {"group_index": index, "key": key, "occurrence": occurrence, "sample_count": count,
                    "mean_ms": None if mean is None else float(mean), "reference_ms": None if ref is None else float(ref),
                    "delta_ms": None, "delta_percent": None, "band": "unavailable", "reason": None}
            if mean is None:
                cell["reason"] = "missing_item"
            elif ref is None:
                cell["reason"] = "reference_unavailable"
            else:
                cell["delta_ms"] = float(mean - ref)
                if ref == 0:
                    cell["reason"] = "zero_reference"
                else:
                    percent = (mean - ref) * 100 / abs(ref)
                    cell["delta_percent"] = float(percent)
                    cell["band"] = next((band for edge, band in BANDS if abs(percent) >= edge), "none")
                    worst[(key, occurrence)] = max(worst.get((key, occurrence), Decimal(0)), abs(percent))
            cells.append(cell)
    top = sorted(worst.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:4]
    return cells, [{"key": k, "occurrence": o} for (k, o), _ in top]


def _item_order(item):
    key, occurrence = item
    if key == "process":
        return (0, 0, key, occurrence)
    number = key.split(":")[1] if key.count(":") >= 2 else ""
    return (1, int(number) if number.isdigit() else 10 ** 9, key, occurrence)


def _median(values: List[Decimal]) -> Decimal:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
