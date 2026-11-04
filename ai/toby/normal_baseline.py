"""Build recipe/Step/module/metric references from a separately selected corpus.

The caller explicitly chooses the normal directory. SUCCESS alone is not
proof of normality; the output records that the corpus is user supplied.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import json
import sqlite3
import statistics

from .log_pipeline import connect, ingest


def build(source_dir: Path, output: Path) -> dict:
    db_path = output.with_suffix(".normal.sqlite")
    if db_path.exists():
        db_path.unlink()
    db = connect(db_path)
    ingest_report = ingest(db, source_dir)
    try:
        data = from_db(db, source=str(source_dir), ingest_report=ingest_report)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        return data
    finally:
        db.close()


def from_db(db, *, process_ids=None, source=None,
            source_policy='user_selected_success_processes_unreviewed', ingest_report=None):
    return from_databases([(db, process_ids)], source=source,
                          source_policy=source_policy, ingest_report=ingest_report)


def from_databases(corpora, *, source=None,
                   source_policy='user_selected_success_processes_unreviewed', ingest_report=None):
    """Use the same aggregation for native files and selected BE samples."""
    samples = defaultdict(list)
    sources = defaultdict(set)
    templates = defaultdict(list)
    process_count = 0
    for corpus_index, (db, process_ids) in enumerate(corpora):
        selected = None if process_ids is None else set(process_ids)
        processes = [row for row in db.execute(
            "SELECT id,recipe FROM executions WHERE kind='process' AND status='SUCCESS' AND recipe IS NOT NULL")
            if selected is None or row['id'] in selected]
        if selected is not None and {row['id'] for row in processes} != selected:
            raise ValueError('Normal samples must map to completed Toby SUCCESS processes with a recipe')
        process_count += len(processes)
        for process in processes:
            rows = db.execute("""SELECT r.*,e.module,e.source_file,s.name AS step_name
                FROM readings r JOIN events e ON e.id=r.event_id
                LEFT JOIN executions s ON s.id=e.step_id WHERE e.process_id=?""", (process['id'],))
            for row in rows:
                key = (process['recipe'], row['step_name'] or 'PROCESS', row['module'], row['metric'], row['unit'])
                samples[key].append(row['value'])
                sources[key].add((corpus_index, row['source_file']))
            grouped = db.execute("""SELECT coalesce(s.name,'PROCESS') AS step,e.module,e.template,count(*) AS n
                FROM events e LEFT JOIN executions s ON s.id=e.step_id
                WHERE e.process_id=? GROUP BY step,e.module,e.template""", (process['id'],))
            for row in grouped:
                templates[(process['recipe'], row['step'], row['module'], row['template'])].append(row['n'])
    metrics = []
    for key, values in sorted(samples.items()):
        metrics.append({"recipe":key[0],"step":key[1],"module":key[2],"metric":key[3],"unit":key[4],
                        "sample_count":len(values),"min":min(values),"max":max(values),
                        "median":statistics.median(values),"source_file_count":len(sources[key])})
    patterns = [{"recipe":k[0],"step":k[1],"module":k[2],"template":k[3],
                 "process_count":len(v),"min_count":min(v),"max_count":max(v)} for k,v in sorted(templates.items())]
    return {"source":source,"source_policy":source_policy,
            "ingest":ingest_report,"success_process_count":process_count,
            "metrics":metrics,"templates":patterns}


def load(path: Path | None) -> dict:
    if path is None or not path.exists():
        return {"source":None,"source_policy":"unavailable","metrics":[],"templates":[]}
    return json.loads(path.read_text(encoding="utf-8"))


def metric_index(reference: dict) -> dict:
    return {(r["recipe"],r["step"],r["module"],r["metric"],r["unit"]):r
            for r in reference.get("metrics",[])}


def template_index(reference: dict) -> dict:
    return {(r["recipe"],r["step"],r["module"],r["template"]):r
            for r in reference.get("templates",[])}
