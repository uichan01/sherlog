"""Standalone Toby pipeline and a parsed-DB entry point for backend adapters."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from .incident_analyzer import GMS_ENDPOINT
from .log_pipeline import connect, ingest
from .normal_baseline import build, load
from .parallel_evidence_analyzer_v4 import analyze_v4
from .parallel_evidence_tools import InvestigationToolsV3
from .rule_detector import detect


def analyze_incident_from_db(
    db: sqlite3.Connection,
    incident: dict,
    normal_baseline: dict | None = None,
    *,
    base_url: str | None = None,
    model: str | None = None,
    dry_run: bool = False,
    rounds: int = 10,
    search_ledger: bool = True,
) -> dict:
    """Investigate one rule-selected incident in the Toby SQLite schema.

    The caller owns the connection. The incident must belong to that DB and
    contain anchor_event_id, process_id, execution_id, kind, and incident_id.
    This function does not silently translate the backend's separate schema.
    """
    if not dry_run and (not base_url or not model):
        raise ValueError("base_url and model are required for a live analysis")
    if rounds < 1:
        raise ValueError("rounds must be positive")
    from .deviation_batches import prepare, complete, fit_primary
    plan = prepare(db, incident)
    normal = normal_baseline or load(None)
    tools = fit_primary(db, plan, normal) if plan else InvestigationToolsV3(db, incident, normal)
    result = analyze_v4(tools, base_url=base_url, model=model,
                        dry_run=dry_run, rounds=rounds, search_ledger=search_ledger)
    if plan and not dry_run:
        result = complete(tools, result, plan, base_url=base_url, model=model)
    elif plan:
        result['deviation_batch_plan'] = plan['incident']['deviation_overview']
    from .input_quality import read_quality, quality_limitations
    quality = read_quality(db)
    if quality:
        result['input_quality'] = quality
        if result.get('answer') is not None:
            result['answer'].setdefault('limitations',[]).extend(quality_limitations(quality))
    if result.get('answer') is not None:
        from .input_quality import read_parsing_quality
        limitations = result['answer'].setdefault('limitations', [])
        limitations.extend(incident.get('analysis_constraints', []))
        parsing = read_parsing_quality(db)
        if parsing:
            limitations.append(f"조회 범위에 일부 파싱하지 못한 로그 {parsing['incomplete_rows']}줄이 있습니다. 원문은 보존되지만 종료·복구 기록이 없었다고 확정할 수 없습니다.")
        withheld = result.get('partial_result') or result.get('post_review_partial_result')
        batches = (result.get('selected_observation') or {}).get('batch_summary') or {}
        limited = bool(withheld or result.get('parallel_assessment_issues')
                       or batches.get('failed_items') or batches.get('not_reviewed_items')
                       or incident.get('analysis_constraints') or parsing or quality
                       or (normal_baseline or {}).get('native_sample_status') in
                       ('all_training_raw_deleted','partial_training_raw','training_raw_cannot_be_reconstructed'))
        result['result_quality'] = ('facts_only' if withheld and
                                     not result['answer'].get('findings') and
                                     not result['answer'].get('parallel_assessments') else
                                    'limited' if limited else 'validated')
        result['answer']['limitations'] = list(dict.fromkeys(limitations))[:50]
    return result


def run_pipeline(
    target_logs: Path,
    output_dir: Path,
    *,
    normal_logs: Path | None = None,
    incident_id: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    dry_run: bool = False,
) -> dict:
    """Parse, merge, pair, detect, and analyze a chosen incident.

    Each output directory is a new immutable run. Reuse requires choosing a
    different output directory so prior incident IDs and source links remain
    reproducible.
    """
    target_logs, output_dir = Path(target_logs), Path(output_dir)
    if not target_logs.is_dir():
        raise FileNotFoundError(target_logs)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    baseline = (build(Path(normal_logs), output_dir / "normal_baseline.json")
                if normal_logs is not None else load(None))
    db = connect(output_dir / "target.sqlite")
    try:
        ingest_result = ingest(db, target_logs)
        incidents = detect(db)
        (output_dir / "incidents.json").write_text(
            json.dumps(incidents, ensure_ascii=False, indent=2), encoding="utf-8")
        if incident_id is None:
            chosen = next((x for x in incidents
                           if x["process_id"] is not None and
                           x["execution_id"] == x["process_id"] and
                           x["kind"] == "ABORTED_EXECUTION"), None)
            if chosen is None:
                chosen = next((x for x in incidents
                               if x["process_id"] is not None and
                               x["execution_id"] == x["process_id"]), None)
        else:
            chosen = next((x for x in incidents if x["incident_id"] == incident_id), None)
            if chosen is None:
                raise ValueError(f"incident_id not found: {incident_id}")
        if chosen is None:
            result = {"status": "NO_PROCESS_INCIDENT", "incident": None}
        else:
            result = analyze_incident_from_db(
                db, chosen, baseline, base_url=base_url, model=model,
                dry_run=dry_run)
        result["ingest"] = ingest_result
        result["incident_count"] = len(incidents)
        result["baseline_source_policy"] = baseline.get("source_policy")
        (output_dir / "analysis.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8")
        return result
    finally:
        db.close()


DEFAULT_GMS_ENDPOINT = GMS_ENDPOINT
