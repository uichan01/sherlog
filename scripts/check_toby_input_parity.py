"""Compare BE input with an independently ingested native Toby database.

Offline diagnostic only: does not call a model or read evaluation labels.
The reference DB must have been made from the same files by Toby ingest.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend')]

from storage import Database, DatabaseSettings
from ai.toby.native_bridge import build_snapshot, build_normal_reference, native_execution
from ai.toby.backend_bridge import _rows
from ai.toby.normal_baseline import from_db, load
from ai.toby.parallel_evidence_tools import InvestigationToolsV3
from ai.toby.service import analyze_incident_from_db


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def compare(database, reference, job_id, incident_id, baseline_id, reference_incident=None):
    with database.reader() as unit:
        snapshot = build_snapshot(unit, job_id, incident_id, max_events=200000)
        try:
            normal = build_normal_reference(unit, baseline_id, max_events=200000)
            checks = {}
            counts = {}
            expected_incident = reference_incident or snapshot.incident
            checks['selected_incident'] = snapshot.incident == expected_incident
            for table, order in [('events', 'id'), ('executions', 'id'), ('readings', 'event_id,metric,unit')]:
                actual = [dict(row) for row in snapshot.db.execute(f'SELECT * FROM {table} ORDER BY {order}')]
                expected = [dict(row) for row in reference.execute(f'SELECT * FROM {table} ORDER BY {order}')]
                checks[table] = digest(actual) == digest(expected)
                counts[table] = dict(backend=len(actual), standalone=len(expected))
            if baseline_id:
                samples = _rows(unit, '''SELECT * FROM baseline_execution WHERE baseline_id=? AND included=1
                    ORDER BY job_id,execution_id''', (baseline_id,))
                selected = set()
                # A reference DB covers one corpus. Multi-corpus comparison
                # requires one independent reference per source job.
                if len({row['job_id'] for row in samples}) != 1:
                    raise ValueError('Supply a single-corpus normal baseline for this diagnostic')
                for sample in samples:
                    backend = _rows(unit, 'SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                                    (sample['job_id'], sample['execution_id']))[0]
                    reverse = {value: key for key, value in snapshot.event_ids.items()}
                    selected.add(native_execution(reference, backend, reverse))
                expected_normal = from_db(reference, process_ids=selected, source=baseline_id,
                                          source_policy='be_applied_included_processes')
            else:
                expected_normal = load(None)
            checks['normal_reference'] = normal == expected_normal
            actual = analyze_incident_from_db(snapshot.db, snapshot.incident, normal, dry_run=True)
            expected = analyze_incident_from_db(reference, expected_incident, expected_normal, dry_run=True)
            for name in ('initial_context', 'first_search_system', 'first_search_user', 'tool_probes'):
                checks[name] = actual[name] == expected[name]
            left = InvestigationToolsV3(snapshot.db, snapshot.incident, normal)
            right = InvestigationToolsV3(reference, expected_incident, expected_normal)
            initial = left.initial()
            right.initial()
            requests = [('get_process_inventory', {})]
            for execution in initial['execution_graph']:
                for relation in ('self', 'parents_children'):
                    requests.append(('get_execution_context', dict(execution_id=execution['id'], relation=relation)))
                requests.append(('get_normal_comparison', dict(execution_id=execution['id'])))
            raw_ids = sorted(left.visible & right.visible)
            for eid in raw_ids:
                requests.append(('get_events_around', dict(event_id=eid, before_seconds=60, after_seconds=10)))
            for i in range(0, len(raw_ids), 8):
                requests.append(('open_events', dict(event_ids=raw_ids[i:i+8])))
            for module, metric in snapshot.db.execute('''SELECT DISTINCT e.module,r.metric FROM readings r
                JOIN events e ON e.id=r.event_id WHERE e.process_id=? ORDER BY e.module,r.metric''',
                (snapshot.incident['process_id'],)):
                requests.append(('get_parameter_history', dict(module=module, metric=metric)))
            failed_tools = []
            for tool, args in requests:
                if left.call(tool, **args) != right.call(tool, **args):
                    failed_tools.append(dict(tool=tool, args=args))
            checks['tool_calls'] = not failed_tools
            return dict(passed=all(checks.values()), checks=checks, counts=counts,
                        tool_call_count=len(requests), failed_tools=failed_tools,
                        native_incident=snapshot.incident, normal_sample_count=normal.get('success_process_count', 0),
                        first_search_user_sha256=digest(actual['first_search_user']))
        finally:
            snapshot.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--result-directory', type=Path, required=True)
    parser.add_argument('--reference-db', type=Path, required=True)
    parser.add_argument('--reference-analysis', type=Path,
                        help='Also require the same selected incident as a saved standalone analysis')
    parser.add_argument('--job-id', required=True)
    parser.add_argument('--incident-id', required=True)
    parser.add_argument('--baseline-id')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output file')
    with Database(DatabaseSettings(args.result_directory.resolve())) as database:
        with closing(sqlite3.connect(args.reference_db.resolve().as_uri() + '?mode=ro', uri=True)) as reference:
            reference.row_factory = sqlite3.Row
            incident = (json.loads(args.reference_analysis.read_text(encoding='utf-8'))['incident']
                        if args.reference_analysis else None)
            report = compare(database, reference, args.job_id, args.incident_id, args.baseline_id, incident)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
