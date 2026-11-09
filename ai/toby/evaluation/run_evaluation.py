"""Run packaged Toby on the fixed, synthetic 30-case evaluation set.

Ground truth is used only by this harness for incident selection and scoring;
the analyzer and tools receive only parsed logs, a baseline, and an incident.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]

from ai.toby.incident_analyzer import GMS_ENDPOINT
from ai.toby.log_pipeline import connect, ingest
from ai.toby.rule_detector import detect
from ai.toby.parallel_evidence_analyzer_v4 import analyze_v4
from ai.toby.parallel_evidence_tools import InvestigationToolsV3


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def mapped_rows(db, mapping: dict, synthetic_id: str) -> set[int]:
    output = set()
    for source in mapping.get(synthetic_id, []):
        suffix = source["file"].replace("/", "\\")
        rows = db.execute("SELECT id FROM events WHERE source_file LIKE ? AND source_line=?",
                          ("%" + suffix, source["line"])).fetchall()
        output.update(row[0] for row in rows)
    return output


def baseline_from_ingested_db(db, source: Path, output: Path) -> dict:
    """Same statistics as normal_baseline.build, reusing the already parsed DB."""
    samples = defaultdict(list)
    sources = defaultdict(set)
    rows = db.execute("""SELECT r.value,r.unit,r.metric,e.module,e.source_file,
        p.recipe,s.name AS step_name FROM readings r JOIN events e ON e.id=r.event_id
        JOIN executions p ON p.id=e.process_id
        LEFT JOIN executions s ON s.id=e.step_id
        WHERE p.kind='process' AND p.status='SUCCESS' AND p.recipe IS NOT NULL""").fetchall()
    for row in rows:
        key = (row["recipe"], row["step_name"] or "PROCESS", row["module"], row["metric"], row["unit"])
        samples[key].append(row["value"])
        sources[key].add(row["source_file"])
    metrics = [{"recipe": k[0], "step": k[1], "module": k[2], "metric": k[3], "unit": k[4],
                "sample_count": len(v), "min": min(v), "max": max(v),
                "median": statistics.median(v), "source_file_count": len(sources[k])}
               for k, v in sorted(samples.items())]
    templates = defaultdict(list)
    processes = db.execute("SELECT id,recipe FROM executions WHERE kind='process' AND status='SUCCESS' AND recipe IS NOT NULL").fetchall()
    for process in processes:
        grouped = db.execute("""SELECT coalesce(s.name,'PROCESS') AS step,e.module,e.template,count(*) AS n
            FROM events e LEFT JOIN executions s ON s.id=e.step_id
            WHERE e.process_id=? GROUP BY step,e.module,e.template""", (process["id"],)).fetchall()
        for row in grouped:
            templates[(process["recipe"], row["step"], row["module"], row["template"])].append(row["n"])
    patterns = [{"recipe": k[0], "step": k[1], "module": k[2], "template": k[3],
                 "process_count": len(v), "min_count": min(v), "max_count": max(v)}
                for k, v in sorted(templates.items())]
    baseline = {"source": str(source), "source_policy": "user_selected_success_processes_unreviewed",
                "ingest": {"reused_target_db": True}, "success_process_count": len(processes),
                "metrics": metrics, "templates": patterns}
    output.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    return baseline


def evaluate(case: Path, logs: Path, output: Path, *, model: str, base_url: str, dry_run: bool,
             search_ledger: bool = False, rounds: int = 10) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    truth = read_json(case / "ground_truth.json")
    with gzip.open(case / "event_mapping.json.gz", "rt", encoding="utf-8") as source:
        mapping = json.load(source)
    db_path = output / "target.sqlite"
    db_path.unlink(missing_ok=True)
    # A user-interrupted run can leave SQLite sidecars for an unfinished case.
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    db = connect(db_path)
    try:
        ingest_stats = ingest(db, logs)
        incidents = detect(db)
        (output / "incidents.json").write_text(
            json.dumps(incidents, ensure_ascii=False, indent=2), encoding="utf-8")
        first_ids = sorted(mapped_rows(db, mapping, truth["first_anomaly_event_id"]))
        target_start_key = truth.get("target_process_start_event_id")
        target_starts = mapped_rows(db, mapping, target_start_key) if target_start_key else set()
        roots = db.execute("SELECT id,status,start_event_id FROM executions WHERE kind='process'").fetchall()
        target = next((x for x in roots if x["start_event_id"] in target_starts), None)
        if target is None and target_start_key is None:
            process_ids = {row[0] for event_id in first_ids for row in db.execute(
                "SELECT process_id FROM events WHERE id=? AND process_id IS NOT NULL", (event_id,))}
            if len(process_ids) == 1:
                target = next((x for x in roots if x["id"] in process_ids), None)
        core_ids = sorted(set().union(*(mapped_rows(db, mapping, x)
                                        for x in truth.get("core_error_ids", []))))
        score = {
            "dataset": case.parent.name, "case": case.name,
            "scenario_type": truth["scenario_type"],
            "expected_process_status": truth.get("expected_process_status"),
            "target_process_status": target["status"] if target else None,
            "ingest": ingest_stats,
            "incident_count": len(incidents),
            "first_anomaly_event_ids": first_ids,
            "core_error_event_ids": core_ids,
            "model": model if not dry_run else None,
            "max_search_rounds": rounds,
            "baseline_source_policy": None,
        }
        if target is None:
            score["status"] = "TARGET_PROCESS_NOT_MAPPED"
            return score
        chosen = next((x for x in incidents if x["process_id"] == target["id"]
                       and x["execution_id"] == target["id"]
                       and x["kind"] in ("ABORTED_EXECUTION", "END_NOT_RECORDED", "OPEN_AT_CAPTURE_END")), None)
        if chosen is None:
            score["status"] = "NO_TARGET_RULE_INCIDENT"
            return score
        baseline = baseline_from_ingested_db(db, case / "logs.zip", output / "normal_baseline.json")
        score["baseline_source_policy"] = baseline.get("source_policy")
        score["selected_incident"] = chosen
        tools = InvestigationToolsV3(db, chosen, baseline)
        result = analyze_v4(tools, base_url=base_url, model=model, dry_run=dry_run,
                            search_ledger=search_ledger, rounds=rounds)
        (output / "analysis.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        score["status"] = result["status"]
        if dry_run:
            raw = {x["id"] for x in result["initial_context"].get("protected_raw_events", [])}
            score["first_in_initial_raw"] = bool(raw.intersection(first_ids))
            score["core_in_initial_raw"] = bool(raw.intersection(core_ids)) if core_ids else None
            return score
        answer = result["answer"]
        roles = answer.get("roles") or {}
        # An END_NOT_RECORDED rule candidate can also contain a direct error.
        # Score the last-activity role only for the actual cutoff scenario.
        is_open_incident = truth["scenario_type"] == "pc_shutdown_incomplete_log"
        final_raw = set(result.get("final_input_raw_event_ids", []))
        followup_raw = {x["id"] for x in result.get("parallel_followup_input", {}).get("raw_events", [])}
        visible = final_raw | followup_raw
        cited = {answer.get("primary_event_id"), answer.get("roles", {}).get("first_observed_signal_id")}
        for finding in answer.get("findings", []):
            cited.add(finding.get("event_id"))
            cited.update(finding.get("evidence_event_ids", []))
        for item in answer.get("cause_candidates", []):
            cited.add(item["lead_event_id"])
            cited.update(item["supporting_event_ids"])
        cited.discard(None)
        candidates = answer.get("cause_candidates", [])
        score.update({
            "primary_event_id": answer.get("primary_event_id"),
            "first_observed_signal_id": answer.get("roles", {}).get("first_observed_signal_id"),
            "last_observed_event_id": roles.get("last_observed_event_id"),
            "first_in_llm_raw": bool(visible.intersection(first_ids)),
            "core_in_llm_raw": bool(visible.intersection(core_ids)) if core_ids else None,
            "first_cited": bool(cited.intersection(first_ids)),
            "core_cited": bool(cited.intersection(core_ids)) if core_ids else None,
            "first_role_correct": answer.get("roles", {}).get("first_observed_signal_id") in first_ids,
            "last_activity_correct": (
                roles.get("last_observed_event_id") in first_ids and
                roles.get("first_observed_signal_id") is None
            ) if is_open_incident else None,
            "role_appropriate_location_correct": (
                roles.get("last_observed_event_id") in first_ids and
                roles.get("first_observed_signal_id") is None
            ) if is_open_incident else roles.get("first_observed_signal_id") in first_ids,
            "attribution_validation": result.get("attribution_validation"),
            "primary_is_core": answer.get("primary_event_id") in core_ids if core_ids else None,
            "candidate_count": len(candidates),
            "candidate_first_match": any(x["lead_event_id"] in first_ids for x in candidates),
            "candidate_core_match": any(x["lead_event_id"] in core_ids for x in candidates) if core_ids else None,
            "physical_cause_confirmed": answer.get("physical_cause_confirmed"),
            "invalid_citation_ids": result.get("invalid_citation_ids", []),
            "parallel_evidence_warnings": result.get("parallel_evidence_warnings", []),
            "answer_consistency_issues": result.get("answer_consistency_issues", []),
            "api_calls": len(result.get("api_calls", [])),
            "prompt_tokens": sum(x.get("usage", {}).get("prompt_tokens", 0) for x in result.get("api_calls", [])),
            "completion_tokens": sum(x.get("usage", {}).get("completion_tokens", 0) for x in result.get("api_calls", [])),
        })
        return score
    finally:
        db.close()


def extract_logs(case: Path, digest: str, destination: Path) -> Path:
    archive = case / "logs.zip"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError(f"archive hash mismatch: {case}")
    with ZipFile(archive) as zipped:
        for name in zipped.namelist():
            parts = Path(name).parts
            if (not parts or parts[0] != "logs" or ".." in parts
                    or Path(name).is_absolute() or "\\" in name):
                raise ValueError(f"unsafe archive entry: {name}")
        zipped.extractall(destination)
    return destination / "logs"


def verify_case(case: Path, item: dict) -> None:
    mapping = case / "event_mapping.json.gz"
    if hashlib.sha256(mapping.read_bytes()).hexdigest() != item["mapping_sha256"]:
        raise ValueError(f"event mapping hash mismatch: {case}")
    truth = read_json(case / "ground_truth.json")
    if (truth.get("ground_truth_scope") != "synthetic_scenario"
            or truth.get("synthetic_assumption") is not True
            or truth.get("scenario_type") != item["scenario_type"]):
        raise ValueError(f"ground truth does not match manifest: {case}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=WORKSPACE / "datasets" / "toby-evaluation-output")
    parser.add_argument("--model", default="gpt-4o")
    parser.add_argument("--base-url", default=GMS_ENDPOINT)
    parser.add_argument("--live", action="store_true", help="Call the configured LLM; default is offline dry run")
    parser.add_argument("--search-ledger", action="store_true")
    parser.add_argument("--rounds", type=int, default=10, choices=range(1, 21))
    parser.add_argument("--dataset")
    parser.add_argument("--case")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    dry_run = not args.live
    manifest = read_json(HERE / "cases.json")
    selected = [row for row in manifest["cases"]
                if (args.dataset is None or row["dataset"] == args.dataset)
                and (args.case is None or row["case"] == args.case)]
    if not selected:
        raise ValueError("no dataset cases matched")
    args.output.mkdir(parents=True, exist_ok=True)
    scores = []
    for item in selected:
        case = HERE / "cases" / item["dataset"] / item["case"]
        folder = args.output / item["dataset"] / item["case"]
        score_path = folder / ("dry_score.json" if dry_run else "score.json")
        if args.resume and score_path.exists():
            saved = read_json(score_path)
            stale_open_selection = (saved.get("status") == "NO_TARGET_RULE_INCIDENT"
                                    and saved.get("target_process_status") == "END_NOT_RECORDED")
            if not stale_open_selection and saved.get('max_search_rounds') == args.rounds:
                scores.append(saved)
                print("SKIP", item["dataset"], item["case"], flush=True)
                continue
        print("START", item["dataset"], item["case"], flush=True)
        try:
            verify_case(case, item)
            with TemporaryDirectory() as temp:
                logs = extract_logs(case, item["archive_sha256"], Path(temp))
                score = evaluate(case, logs, folder, model=args.model, base_url=args.base_url,
                                 dry_run=dry_run, search_ledger=args.search_ledger, rounds=args.rounds)
        except Exception as exc:
            score = {"dataset": item["dataset"], "case": item["case"],
                     "status": "EXCEPTION", "error": f"{type(exc).__name__}: {exc}"}
        folder.mkdir(parents=True, exist_ok=True)
        score_path.write_text(json.dumps(score, ensure_ascii=False, indent=2), encoding="utf-8")
        scores.append(score)
        print("DONE", item["dataset"], item["case"], score["status"], flush=True)
    path = args.output / ("dry_summary.json" if dry_run else "summary.json")
    path.write_text(json.dumps(scores, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESULTS", path, flush=True)
    if any(row["status"] == "EXCEPTION" for row in scores):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
