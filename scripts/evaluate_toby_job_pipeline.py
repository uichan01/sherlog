"""Offline scoring of saved API results. Labels never enter model requests."""
import argparse
import gzip
import json
from pathlib import Path


def evaluate(folder, case):
    summary = json.loads((folder / 'summary.json').read_text(encoding='utf-8'))
    truth = json.loads((case / 'ground_truth.json').read_text(encoding='utf-8'))
    with gzip.open(case / 'event_mapping.json.gz', 'rt', encoding='utf-8') as stream:
        mapping = json.load(stream)
    result = summary['toby']
    sources = {s['event_id']: (s['source_file'], s['line_no']) for s in result['sources']}
    def expected(event_id):
        return {(s['file'].replace('\\', '/'), s['line']) for s in mapping.get(event_id, [])}
    cutoff = truth['scenario_type'] == 'pc_shutdown_incomplete_log'
    selected = result['last_observed_event_id'] if cutoff else result['first_observed_signal_id']
    groups = [expected(e) for e in truth.get('core_error_ids', [])]
    leads = {sources.get(c['lead_event_id']) for c in result['cause_candidates']}
    values = dict(case=case.name, scenario_type=truth['scenario_type'], status=summary['status'],
        selected_role='last_observed_event_id' if cutoff else 'first_observed_signal_id',
        selected_position=sources.get(selected), expected_positions=sorted(expected(truth['first_anomaly_event_id'])),
        role_correct=sources.get(selected) in expected(truth['first_anomaly_event_id']) and
                     (not cutoff or result['first_observed_signal_id'] is None),
        core_candidate_hits=sum(bool(group & leads) for group in groups), core_error_count=len(groups),
        primary_position=sources.get(result['primary_event_id']),
        primary_is_core_error=any(sources.get(result['primary_event_id']) in group for group in groups) if groups else None,
        primary_matches_reference_position=(any(sources.get(result['primary_event_id']) in group for group in groups)
            if groups else sources.get(result['primary_event_id']) in expected(truth['first_anomaly_event_id'])),
        source_count=summary['source_count'], all_source_positions_match=summary['sources_match'],
        no_ai_before_explicit_request=summary['no_ai_before_explicit_request'],
        parity_passed=summary['parity_passed'], model_calls=summary['model_calls'],
        max_input_plus_output=summary['max_input_plus_output'])
    (folder / 'evaluation.json').write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding='utf-8')
    return values


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result', type=Path, required=True)
    parser.add_argument('--case', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.result, args.case), ensure_ascii=True))
