"""Aggregate completed paired trials, then score labels offline."""
import argparse
import gzip
import json
from pathlib import Path

from evaluate_toby_job_pipeline import evaluate


def aggregate(root, expected):
    folders = sorted(p.parent for p in root.glob('*/paired_comparison.json'))
    if len(folders) != expected:
        raise ValueError(f'Expected {expected} completed pairs, found {len(folders)}')
    rows = []
    for folder in folders:
        summary = json.loads((folder / 'summary.json').read_text(encoding='utf-8'))
        pair = summary['paired_comparison']
        case = Path(summary['case'])
        backend = evaluate(folder, case)
        standalone = json.loads((folder / 'standalone_analysis.json').read_text(encoding='utf-8'))
        backend_private = json.loads((folder / 'private_audit.json').read_text(encoding='utf-8'))
        def candidate_semantics(value):
            out = []
            for c in value['answer'].get('cause_candidates', []):
                record = {k: c.get(k) for k in ('role', 'lead_event_id', 'incident_relation',
                    'evidence_strength', 'physical_cause_status')}
                for key in ('supporting_event_ids', 'counter_event_ids'):
                    record[key] = sorted(c.get(key, []))
                out.append(record)
            return sorted(out, key=lambda item: (item['lead_event_id'], item['role']))
        truth = json.loads((case / 'ground_truth.json').read_text(encoding='utf-8'))
        with gzip.open(case / 'event_mapping.json.gz', 'rt', encoding='utf-8') as stream:
            mapping = json.load(stream)
        def positions(eid):
            return {(s['file'].replace('\\', '/'), s['line']) for s in mapping.get(eid, [])}
        cutoff = backend['selected_role'] == 'last_observed_event_id'
        actual = pair['standalone']['last_observed' if cutoff else 'first_signal']
        core_groups = [positions(eid) for eid in truth.get('core_error_ids', [])]
        leads = {tuple(p) for p in pair['standalone']['candidate_positions']}
        rows.append(dict(case=folder.name, events=summary['counts']['parsed_event'], normal_samples=summary['normal_samples'],
            input_equal=summary['parity_passed'] and pair['first_model_input_equal'],
            primary_equal=pair['primary_equal'], first_signal_equal=pair['first_signal_equal'],
            last_observed_equal=pair['last_observed_equal'], candidates_equal=pair['candidate_positions_equal'],
            candidate_semantics_equal=candidate_semantics(standalone) == candidate_semantics(backend_private),
            backend_primary=pair['backend']['primary'], standalone_primary=pair['standalone']['primary'],
            backend_first=pair['backend']['first_signal'], standalone_first=pair['standalone']['first_signal'],
            backend_candidates=pair['backend']['candidate_positions'], standalone_candidates=pair['standalone']['candidate_positions'],
            backend_first_correct=backend['role_correct'],
            standalone_first_correct=actual is not None and tuple(actual) in positions(truth['first_anomaly_event_id']),
            backend_primary_matches_reference=backend['primary_matches_reference_position'],
            standalone_primary_matches_reference=(any(tuple(pair['standalone']['primary'] or []) in g for g in core_groups)
                if core_groups else tuple(pair['standalone']['primary'] or []) in positions(truth['first_anomaly_event_id'])),
            core_error_count=len(core_groups), backend_core_hits=backend['core_candidate_hits'],
            standalone_core_hits=sum(bool(g & leads) for g in core_groups),
            backend_calls=summary['model_calls'], standalone_calls=pair['standalone_model_calls'],
            backend_status=summary['status'], standalone_status=pair['standalone_status'],
            sources_match=summary['sources_match'], source_count=summary['source_count'],
            standalone_schema_issues=standalone.get('role_schema_issues', []) + standalone.get('schema_issues', []),
            max_input_plus_output=max(summary['max_input_plus_output'], pair['standalone_max_input_plus_output'])))
    totals = {key: sum(row[key] for row in rows) for key in ('input_equal', 'primary_equal',
        'first_signal_equal', 'last_observed_equal', 'candidates_equal', 'candidate_semantics_equal', 'backend_first_correct',
        'standalone_first_correct', 'backend_primary_matches_reference', 'standalone_primary_matches_reference',
        'core_error_count', 'backend_core_hits', 'standalone_core_hits', 'backend_calls', 'standalone_calls', 'source_count')}
    result = dict(model='gpt-4o', cases=rows, totals=totals, completed_pairs=len(rows),
        scope='Current standalone Toby versus current BE adapter, same corpus, selected incident and approved samples; not a replay of all historical 96-sample evaluations')
    (root / 'paired_summary.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--expected', type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(aggregate(args.root, args.expected), ensure_ascii=True))
