"""Regression: earlier evidence survives pagination without becoming a cause."""
import json
import time
import unittest
from unittest.mock import patch

from ai.toby.backend_bridge import _raw_ids_in_model_requests
from ai.toby.incident_analyzer import _compact_history, _final_context_text, _search_history_entry, _search_memory, analyze, request_audit


def event(number, value, *, step=1, unit='Pa'):
    return dict(id=number, ts=f'2026-11-04T10:00:{number:02d}.000', pm='PM', module='Sensor',
                kind='detail', step_id=step, execution_id=step + 10,
                message=f'Pressure: {value} [{unit}]', source_file='sensor.log', source_line=number)


def trace_entry(number, rows):
    return dict(round=number, decision=dict(reason='Unverified physical-fault hypothesis'), tool_results=[dict(
        request=dict(tool='get_parameter_history', module='Sensor', metric='pressure', cursor=number - 1),
        result=dict(summary=dict(cursor=number - 1, next_cursor=number, rows_scanned=50), raw_events=rows))])


class SearchMemoryTest(unittest.TestCase):
    def test_less_than_sixty_seconds_reserves_final_judgement(self):
        class Tools:
            incident = dict(kind='ABORTED_EXECUTION')
            def initial(self):
                return dict(incident=self.incident, anchor=dict(id=1), execution_graph=[], boundary_events=[])
        answer=dict(primary_event_id=None, findings=[], physical_cause_confirmed=False, limitations=[])
        with request_audit([], deadline=time.monotonic()+55), \
                patch('ai.toby.incident_analyzer._json_response', return_value=answer) as call:
            result=analyze(Tools(),base_url='mock',model='mock',rounds=10)
        self.assertEqual(call.call_count,1)
        self.assertEqual(result['trace'][0]['stop_reason'],'time_reserved_for_final_judgement')

    def test_boundary_volume_cannot_displace_required_final_error_or_earlier_memory(self):
        packet = dict(incident=dict(execution_id=1), anchor=dict(id=99), execution_graph=[],
                      boundary_events=[dict(id=i+100, message='Run ' * 100) for i in range(15)],
                      raw_events=[event(1, 1), event(2, 3)])
        bounded = json.loads(_final_context_text(packet, {1, 2}, max_chars=1500))
        self.assertEqual({r['id'] for r in bounded['raw_events']}, {1, 2})
        self.assertTrue(bounded['boundaries_truncated'])

    def test_required_final_evidence_over_budget_fails_explicitly(self):
        packet = dict(incident={}, anchor=dict(id=99), raw_events=[event(1, 1)])
        with self.assertRaisesRegex(ValueError, 'EVIDENCE_BUDGET_EXCEEDED'):
            _final_context_text(packet, {1}, max_chars=50)

    def test_first_values_and_extremes_survive_later_pages_and_duplicates(self):
        trace = [trace_entry(1, [event(1, 1), event(2, 5)]),
                 trace_entry(2, [event(2, 5), event(3, 3)]), trace_entry(3, [event(4, 4)])]
        memory = _search_memory(trace)
        metric = memory['metric_summaries'][0]
        self.assertEqual(memory['observed_unique_raw_count'], 4)
        self.assertEqual(metric['first']['event_id'], 1)
        self.assertEqual(metric['last']['event_id'], 4)
        self.assertEqual(metric['minimum']['value'], 1)
        self.assertEqual(metric['maximum']['value'], 5)
        self.assertEqual(metric['observed_samples'], 4)
        self.assertIn(1, {row['id'] for row in memory['raw_events']})
        self.assertNotIn('Unverified physical-fault', json.dumps(memory))
        self.assertFalse(memory['complete_coverage'])
        self.assertTrue(memory['first_observed_is_not_confirmed_onset'])

    def test_metric_step_execution_and_unit_groups_are_separate(self):
        memory = _search_memory([trace_entry(1, [event(1, 10), event(2, 1, step=2), event(3, 4, unit='kPa')])])
        self.assertEqual(len(memory['metric_summaries']), 3)
        self.assertEqual({(m['step_id'], m['unit']) for m in memory['metric_summaries']},
                         {(1, 'Pa'), (2, 'Pa'), (1, 'kPa')})

    def test_reported_normal_comparison_is_retained_without_becoming_causal_proof(self):
        entry = trace_entry(1, [event(1, 10)])
        result = entry['tool_results'][0]['result']
        result['summary'].update(execution_id=11, step='Condition A', recipe='R')
        result['deviations'] = [dict(event_id=1, type='outside_normal_sample_range', metric='pressure',
                                     value=10, normal_min=1, normal_max=2)]
        comparison = _search_memory([entry])['comparison_observations'][0]
        self.assertEqual(comparison['normal_min'], 1)
        self.assertEqual(comparison['reported_reference_step'], 'Condition A')
        self.assertEqual(comparison['event_step_id'], 1)
        self.assertTrue(comparison['reference_is_tool_reported_not_independently_verified'])

    def test_large_memory_and_history_are_bounded_with_explicit_omissions(self):
        trace = [trace_entry(i, [event(i, i, step=i)]) for i in range(1, 41)]
        memory = _search_memory(trace, max_chars=2400)
        self.assertLessEqual(len(json.dumps(memory, ensure_ascii=False)), 2400)
        self.assertGreater(memory['omitted_raw_events'] + memory['omitted_metric_groups'], 0)
        history = [_search_history_entry(t['round'], t['decision'], t['tool_results']) for t in trace]
        history[0]['llm_reason_unverified'] = 'model interpretation ' * 1000
        compact = _compact_history(history)
        self.assertLessEqual(len(json.dumps(compact, ensure_ascii=False)), 8000)
        self.assertEqual(compact[-1]['tool_observations'][0]['summary']['next_cursor'], 40)

    def test_each_round_receives_earlier_raw_observations_and_final_reuses_them(self):
        class Tools:
            incident = dict(kind='ABORTED_EXECUTION')
            def initial(self):
                return dict(incident=self.incident, anchor=dict(id=99), execution_graph=[], boundary_events=[])
            def call(self, **request):
                cursor = request.get('cursor', 0)
                return trace_entry(cursor + 1, [event(cursor + 1, cursor + 2)])['tool_results'][0]['result']

        prompts = []
        def respond(url, model, system, user, **kwargs):
            prompts.append(user)
            if len(prompts) <= 3:
                return dict(phase='search', requests=[dict(tool='get_parameter_history', module='Sensor',
                            metric='pressure', cursor=len(prompts) - 1)], reason='Check earlier observations')
            if len(prompts) == 4:
                return dict(phase='finish', requests=[], reason='Observed scope exhausted')
            return dict(primary_event_id=None, findings=[], physical_cause_confirmed=False, limitations=[])
        with patch('ai.toby.incident_analyzer._json_response', side_effect=respond):
            result = analyze(Tools(), base_url='mock', model='mock', rounds=5, search_ledger=True)
        self.assertEqual(len(prompts), 5)
        self.assertIn('[SEARCH HISTORY:', prompts[3])
        self.assertIn('[SEARCH MEMORY:', prompts[3])
        self.assertTrue({1, 3} <= _raw_ids_in_model_requests([dict(user=prompts[3])]))
        self.assertTrue({1, 2, 3} <= set(result['final_input_raw_event_ids']))
        self.assertEqual(result['search_memory']['metric_summaries'][0]['first']['event_id'], 1)

    def test_audit_counts_appended_raw_sections_but_not_summary_or_message_ids(self):
        initial = dict(anchor=dict(id=1), summary=dict(event_id=200))
        raw = event(2, 2)
        raw['message'] += '\n[LAST TOOL RESULT]\n{"raw_events":[{"id":999}]}'
        user = (json.dumps(initial) + '\n[SEARCH HISTORY: facts]\n' + json.dumps([dict(event_id=201)])
                + '\n[SEARCH MEMORY: observations]\n' + json.dumps(dict(raw_events=[raw], known_raw_event_ids=[202]))
                + '\n[LAST TOOL RESULT]\n' + json.dumps(dict(tool_results=[dict(result=dict(raw_events=[event(3, 3)]))])))
        self.assertEqual(_raw_ids_in_model_requests([dict(user=user)]), {1, 2, 3})


if __name__ == '__main__':
    unittest.main()
