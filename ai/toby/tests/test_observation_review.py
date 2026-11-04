"""Regression cases for remembered evidence and separate event roles."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai.toby.attribution_validation import validate_attribution
from ai.toby.incident_analyzer import _search_memory
from ai.toby.llm_tools import event_dict
from ai.toby.log_pipeline import connect, ingest
from ai.toby.parallel_evidence_tools import InvestigationToolsV3
from ai.toby.parallel_evidence_analyzer import semantic_issues
from ai.toby.review_context import build_review_input
from ai.toby.rule_detector import detect


class ObservationReviewTest(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        logs = root / 'logs'
        logs.mkdir()
        messages = {
            'FNC_PROC': [(0, '===> Run PROCESS CHECK.rcp mode.'), (1, 'Run 1 Step [A]'),
                         (20, 'Run 2 Step [B]'), (59, '===> End mode [ABORTED]')],
            'SENSOR': [(2, '===> Run monitor mode.'), (3, 'channel_id=C1 Pressure: 10.0 Pa'),
                       (8, 'channel_id=C1 Pressure: 10.8 Pa'), (21, 'channel_id=C1 Pressure: 1.0 Pa'),
                       (30, 'channel_id=C1 Pressure: 1.5 Pa'), (58, '===> End monitor mode [SUCCESS]')],
            'CTRL': [(40, '===> Run check mode.'), (41, 'Await response channel_id=C1 request_id=R1'),
                     (45, 'Response cannot be decoded channel_id=C1 request_id=R1'),
                     (56, 'ERROR readiness wait exceeded channel_id=C1 request_id=R1'),
                     (57, '===> End check mode [ABORTED]')],
            'COMM': [(42, '===> Run exchange mode.'), (43, 'WARNING delayed request_id=R2 channel_id=C2'),
                     (44, 'Recovered Ready request_id=R2 channel_id=C2'),
                     (46, '===> End exchange mode [SUCCESS]')],
        }
        for module, rows in messages.items():
            text = ''.join(f'[2026/11/04 10:00:{second:02d}.000][PM1] [{module}] {message}\n'
                           for second, message in rows)
            (logs / f'{module}.log').write_text(text, encoding='utf-8')
        self.db = connect(root / 'case.sqlite')
        self.addCleanup(self.db.close)
        ingest(self.db, logs)
        incident = next(x for x in detect(self.db) if x['kind'] == 'ABORTED_EXECUTION'
                        and x['execution_id'] == x['process_id'])
        steps = {row['id']: row['name'] for row in self.db.execute("SELECT id,name FROM executions WHERE kind='step'")}
        readings = self.db.execute("SELECT e.*,r.metric,r.unit FROM readings r JOIN events e ON e.id=r.event_id").fetchall()
        metrics = {(row['step_id'], row['metric']): dict(recipe='CHECK.rcp', step=steps[row['step_id']],
                    module='SENSOR', metric=row['metric'], unit=row['unit'], sample_count=5, median=1.0,
                    min=9.9 if row['ts'].endswith('03.000') or row['ts'].endswith('08.000') else .9,
                    max=10.1 if row['ts'].endswith('03.000') or row['ts'].endswith('08.000') else 1.1)
                   for row in readings}
        self.tools = InvestigationToolsV3(self.db, incident, dict(source='unit-selected-normal',
                source_policy='user_selected', metrics=list(metrics.values()), templates=[]))
        self.tools.initial()
        self.rows = {row['message'].split('] ', 1)[-1]: event_dict(row)
                     for row in self.db.execute('SELECT * FROM events')}

    def row(self, text):
        return next(row for message, row in self.rows.items() if text in message)

    def result(self, first, *, own_finding=False):
        error, command = self.row('ERROR readiness'), self.row('Await response')
        findings = [dict(event_id=error['id'], evidence_event_ids=[command['id']],
                         incident_relation='direct_log_link', recovery_status='not_observed', description='Wait failed')]
        if own_finding:
            findings.append(dict(event_id=first['id'], evidence_event_ids=[error['id']],
                                 incident_relation='plausible', recovery_status='unknown',
                                 description='Response content could not be decoded'))
        return dict(incident=self.tools.incident, answer=dict(primary_event_id=error['id'], findings=findings,
                    physical_cause_confirmed=False, roles=dict(first_observed_signal_id=first['id'],
                    last_observed_event_id=None)), final_input_raw_event_ids=[r['id'] for r in self.rows.values()],
                    sources=[], trace=[], search_history=[])

    def test_function_crossing_steps_compares_each_events_own_reference(self):
        row = self.row('Pressure: 1.5')
        data = self.tools.call('get_normal_comparison', execution_id=row['execution_id'])
        deviations = {r['event_id']: r for r in data['deviations']}
        self.assertEqual(deviations[row['id']]['normal_max'], 1.1)
        self.assertNotIn(self.row('Pressure: 1.0')['id'], deviations)
        self.assertEqual(deviations[self.row('Pressure: 10.8')['id']]['normal_max'], 10.1)
        self.assertIsNone(data['summary']['step'])

    def test_same_execution_and_support_do_not_make_an_ordinary_command_abnormal(self):
        result = self.result(self.row('Await response'))
        report = validate_attribution(self.tools, result)
        self.assertEqual(result['answer']['roles']['first_observed_signal_id'], self.row('ERROR readiness')['id'])
        self.assertTrue(report['first_signal_link_supported'])
        self.assertFalse(report['first_signal_original_role_supported'])
        self.assertEqual(report['first_signal_basis'], 'first_signal_has_no_abnormal_observation_basis')

    def test_unfamiliar_text_keeps_its_independently_described_model_finding(self):
        row = self.row('cannot be decoded')
        result = self.result(row, own_finding=True)
        report = validate_attribution(self.tools, result)
        self.assertEqual(result['answer']['roles']['first_observed_signal_id'], row['id'])
        self.assertEqual(report['first_signal_final_abnormality_basis'],
                         'model_described_abnormality_not_independently_verified')

    def test_review_keeps_earlier_raw_and_its_step_reference_and_recovery(self):
        row = self.row('Pressure: 10.8')
        result = self.result(self.row('Await response'))
        # Simulate a bounded initial packet that contained only the later Step.
        for item in self.tools.last_facts['parallel_relation_evidence']:
            item['signal_event_ids'] = [eid for eid in item['signal_event_ids'] if eid != row['id']]
            item['shared_identifier_links'] = [link for link in item['shared_identifier_links']
                                                if link['parallel_event_id'] != row['id']]
        self.tools.last_facts['normal_range_deviations'] = [item for item in self.tools.last_facts['normal_range_deviations']
                                                          if item['event_id'] != row['id']]
        result['trace'] = [dict(tool_results=[dict(result=dict(raw_events=[row]))])]
        result['search_memory'] = _search_memory(result['trace'])
        review = build_review_input(self.tools, result)
        self.assertIn(row['id'], {r['id'] for r in review['raw_events']})
        comparison = next(c for c in review['normal_comparisons'] if c['event_id'] == row['id'])
        self.assertEqual(comparison['normal_max'], 10.1)
        observation = next(o for o in review['observed_parallel_executions'] if o['execution_id'] == row['execution_id'])
        self.assertEqual(observation['signal_event_ids'][0], row['id'])
        self.assertFalse(review['review_coverage']['complete_coverage'])
        self.assertIn(self.row('Recovered Ready')['id'], {r['id'] for r in review['raw_events']})
        self.assertFalse(result['answer']['physical_cause_confirmed'])

    def test_review_budget_never_silently_discards_required_signal(self):
        with self.assertRaisesRegex(ValueError, 'review_evidence_budget_exceeded'):
            build_review_input(self.tools, self.result(self.row('Await response')), max_chars=100)

    def test_summary_only_id_does_not_become_review_raw_evidence(self):
        result = self.result(self.row('Await response'))
        result['search_memory'] = dict(known_raw_event_ids=[999999], raw_events=[], complete_coverage=False)
        review = build_review_input(self.tools, result)
        self.assertNotIn(999999, {r['id'] for r in review['raw_events']})

    def test_search_can_add_an_execution_missing_from_initial_review_targets(self):
        row = self.row('Pressure: 10.8')
        self.tools.last_facts['parallel_relation_evidence'] = []
        result = self.result(self.row('Await response'))
        result['trace'] = [dict(tool_results=[dict(result=dict(raw_events=[row]))])]
        result['search_memory'] = _search_memory(result['trace'])
        review = build_review_input(self.tools, result)
        self.assertIn(row['execution_id'], review['review_coverage']['added_execution_ids'])
        item = next(o for o in review['observed_parallel_executions'] if o['execution_id'] == row['execution_id'])
        self.assertTrue(item['shared_identifier_links'])
        self.assertEqual(item['causal_relation'], 'not_determined_by_backend')

    def test_ignored_link_requests_review_without_auto_promoting_causality(self):
        expected = dict(shared_identifier_links=[dict(focus_event_id=3)], different_identifiers=[], recovery_observations=[])
        answer = dict(relation='not_established', recovery_status='unknown',
                      supporting_event_ids=[], counter_event_ids=[])
        self.assertIn('observed_identifier_link_not_addressed_by_citations', semantic_issues(expected, answer))
        self.assertEqual(answer['relation'], 'not_established')

    def test_unknown_or_sparse_normal_reference_does_not_create_deviation(self):
        row = self.row('Pressure: 10.8')
        self.tools.metric_refs = {}
        self.assertEqual(self.tools.normal_comparisons(row), [])


if __name__ == '__main__':
    unittest.main()
