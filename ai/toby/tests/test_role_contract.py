"""The last-observed role is restricted to an unfinished incident."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ai.toby.incident_analyzer_v2 import analyze_v2


class LastObservedRoleTest(unittest.TestCase):
    def analyze(self, kind, last_id):
        facts = {key: [] for key in ('explicit_signals', 'normal_range_deviations',
                                     'abort_observations', 'open_execution_tails')}
        facts['same_pm_other_execution_activity'] = {'signal_events': []}
        tools = SimpleNamespace(last_facts=facts, anchor={'id': 11},
                                suggested_entry_id=11, suggestion_basis='raw',
                                incident={'kind': kind})
        original = {'status': 'VALID_CITATIONS', 'final_input_raw_event_ids': [11],
                    'sources': [{'event_id': 11}], 'answer': {'primary_event_id': 11,
                    'roles': {'first_observed_signal_id': None,
                              'last_observed_event_id': last_id,
                              'abort_observation_event_ids': [],
                              'parallel_context_event_ids': [], 'cause_status': 'unknown'}}}
        with patch('ai.toby.incident_analyzer_v2.analyze', return_value=original):
            return analyze_v2(tools, base_url=None, model=None)

    def test_closed_incident_rejects_even_visible_last_id_without_silent_repair(self):
        result = self.analyze('ABORTED_EXECUTION', 11)
        self.assertEqual(result['status'], 'INVALID_ROLE_OUTPUT')
        self.assertIn('last_observed_event_id_not_applicable_to_incident', result['role_schema_issues'])
        self.assertEqual(result['answer']['roles']['last_observed_event_id'], 11)

    def test_closed_incident_accepts_null(self):
        self.assertEqual(self.analyze('ABORTED_EXECUTION', None)['status'], 'VALID_CITATIONS')

    def test_unfinished_incident_accepts_visible_last_id(self):
        for kind in ('OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED'):
            with self.subTest(kind=kind):
                self.assertEqual(self.analyze(kind, 11)['status'], 'VALID_CITATIONS')


if __name__ == '__main__':
    unittest.main()
