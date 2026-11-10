"""Conditional completion must request missing history, never select a cause."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai.toby.incident_analyzer import analyze
from ai.toby.log_pipeline import connect, ingest
from ai.toby.parallel_evidence_tools import InvestigationToolsV3
from ai.toby.rule_detector import detect
from ai.toby.search_completion import check_completion


class SearchCompletionTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        logs = root / 'logs'
        logs.mkdir()
        messages = {
            'FNC_PROC': [(0, '===> Run PROCESS VERIFY.rcp mode.'), (1, 'Run 1 Step [A]'),
                         (20, 'Run 2 Step [B]'), (59, '===> End mode [ABORTED]')],
            'METER': [(2, '===> Run observe mode.'), (3, 'channel_id=X; Rate: 10.0 Hz'),
                      (8, 'channel_id=X; Rate: 14.0 Hz'), (15, 'channel_id=X; Rate: 10.0 Hz'),
                      (21, 'channel_id=X; Rate: 1.0 Hz'), (28, 'channel_id=X; Rate: 1.5 Hz'),
                      (35, 'channel_id=X; Rate: 1.0 Hz'),
                      (40, 'channel_id=Y; Rate: 100.0 Hz'), (41, 'channel_id=X; Rate: 1000.0 kHz'),
                      (58, '===> End observe mode [SUCCESS]')],
            'CONTROL': [(44, '===> Run check mode.'),
                        (56, 'ERROR response overdue channel_id=X request_id=Q'),
                        (57, '===> End check mode [ABORTED]')],
        }
        for module, rows in messages.items():
            (logs / f'{module}.log').write_text(''.join(
                f'[2026/11/04 10:00:{second:02d}.000][PM] [{module}] {message}\n'
                for second, message in rows), encoding='utf-8')
        self.db = connect(root / 'case.sqlite')
        self.addCleanup(self.db.close)
        ingest(self.db, logs)
        incident = next(x for x in detect(self.db) if x['kind'] == 'ABORTED_EXECUTION'
                        and x['execution_id'] == x['process_id'])
        refs = []
        readings = self.db.execute('SELECT e.*,r.metric,r.unit FROM readings r JOIN events e ON e.id=r.event_id').fetchall()
        for row in readings:
            step = self.db.execute('SELECT name FROM executions WHERE id=?', (row['step_id'],)).fetchone()[0]
            ref = dict(recipe='VERIFY.rcp', step=step, module='METER', metric=row['metric'], unit=row['unit'],
                       sample_count=5, median=10 if row['ts'] < '2026-11-04T10:00:20' else 1,
                       min=9.9 if row['ts'] < '2026-11-04T10:00:20' else .9,
                       max=10.1 if row['ts'] < '2026-11-04T10:00:20' else 1.1)
            if ref not in refs:
                refs.append(ref)
        self.tools = InvestigationToolsV3(self.db, incident, dict(source='unit-selected', metrics=refs, templates=[]))
        self.initial = self.tools.initial()
        self.metric = readings[0]['metric']

    def history(self):
        result = self.tools.call('get_parameter_history', module='METER', metric=self.metric)
        return result, [dict(tool_results=[dict(request=dict(tool='get_parameter_history'), result=result)])]

    def test_ready_without_numeric_reading_is_visible_and_separates_recurrence(self):
        original=dict(self.db.execute("SELECT * FROM events WHERE module='METER' AND message LIKE '%14.0%'").fetchone())
        original.update(id=100,ts='2026-11-04T10:00:09.000',message='channel_id=X; Ready',source_line=100)
        self.db.execute('INSERT INTO events ('+','.join(original)+') VALUES ('+','.join('?' for _ in original)+')',tuple(original.values()))
        eid=self.db.execute("SELECT id FROM events WHERE module='METER' AND ts='2026-11-04T10:00:15.000'").fetchone()[0]
        self.db.execute('UPDATE readings SET value=14 WHERE event_id=?',(eid,))
        result,_=self.history()
        series=next(s for s in result['summary']['parameter_history']['series'] if s['identity'].get('identifiers')=={'channel_id':'x'} and s['unit']=='Hz')
        assert series['episodes'][0]['end_reason']=='recorded_recovery_boundary'
        assert series['episodes'][0]['return_event_id']==100
        assert 100 in {r['id'] for r in result['raw_events']}

    def test_departure_return_reexit_and_each_steps_reference_are_preserved(self):
        result, _ = self.history()
        series = next(s for s in result['summary']['parameter_history']['series']
                      if s['identity'].get('identifiers') == {'channel_id': 'x'} and s['unit'] == 'Hz')
        points = series['checkpoints']
        self.assertEqual(points['first_outside']['value'], 14)
        self.assertEqual(points['preceding_sample']['value'], 10)
        self.assertEqual(points['first_return_within']['value'], 10)
        self.assertEqual(points['first_reexit']['value'], 1.5)
        self.assertEqual(points['first_reexit']['normal_max'], 1.1)
        self.assertEqual(points['last']['state'], 'within')
        self.assertTrue(series['numeric_return_is_not_equipment_recovery'])
        self.assertTrue(set(series['required_raw_event_ids']) <= {r['id'] for r in result['raw_events']})
        self.assertEqual(len(result['summary']['parameter_history']['series']), 3)

    def test_linked_observed_deviation_requires_history_and_failed_query_does_not_resolve_it(self):
        pending = check_completion(self.tools, self.initial, [])
        self.assertGreater(pending['pending_count'], 0)
        self.assertTrue(all(p['identity'].get('identifiers') == {'channel_id': 'x'} for p in pending['pending']))
        failed = [dict(tool_results=[dict(request=dict(tool='get_parameter_history'), error='failed')])]
        self.assertEqual(check_completion(self.tools, self.initial, failed)['pending_count'], pending['pending_count'])
        _, trace = self.history()
        self.assertEqual(check_completion(self.tools, self.initial, trace)['pending_count'], 0)

    def test_unknown_reference_is_not_normal_and_no_known_deviation_does_not_force_tools(self):
        self.tools.metric_refs = {}
        result, _ = self.history()
        self.assertTrue(all(s['unknown_reference_readings'] == s['observed_readings']
                            for s in result['summary']['parameter_history']['series']))
        self.assertEqual(check_completion(self.tools, self.initial, [])['pending_count'], 0)

    def test_summary_without_checkpoint_raw_cannot_finish(self):
        result, trace = self.history()
        first = next(s['checkpoints']['first']['event_id'] for s in result['summary']['parameter_history']['series']
                     if s['identity'].get('identifiers') == {'channel_id': 'x'} and s['unit'] == 'Hz')
        initial = json.loads(json.dumps(self.initial))
        initial['protected_raw_events'] = [r for r in initial['protected_raw_events'] if r['id'] != first]
        # What the tool computed and what survived the model input budget differ.
        presented = json.loads(json.dumps(trace[0]['tool_results']))
        presented[0]['result']['raw_events'] = [r for r in result['raw_events'] if r['id'] != first]
        trace[0]['presented_tool_results'] = presented
        pending = check_completion(self.tools, initial, trace)
        self.assertIn(first, {eid for p in pending['pending'] for eid in p['missing_raw_event_ids']})
        reopened = self.tools.call('open_events', event_ids=[first])
        trace.append(dict(tool_results=[dict(request=dict(tool='open_events'), result=reopened)]))
        self.assertEqual(check_completion(self.tools, initial, trace)['pending_count'], 0)

    def test_rejected_finish_resumes_search_and_accepts_inspected_scope(self):
        count = 0
        prompts = []
        def respond(url, model, system, user, **kwargs):
            nonlocal count
            count += 1
            prompts.append(user)
            if count == 2:
                return dict(phase='search', requests=[dict(tool='get_parameter_history', module='METER', metric=self.metric)], reason='Inspect')
            if count <= 3:
                return dict(phase='finish', requests=[], reason='Ready')
            return dict(primary_event_id=None, findings=[], physical_cause_confirmed=False, limitations=[])
        with patch('ai.toby.incident_analyzer._json_response', side_effect=respond):
            result = analyze(self.tools, base_url='mock', model='mock', rounds=5, search_ledger=True)
        self.assertEqual(count, 4)
        self.assertFalse(result['trace'][0]['finish_accepted'])
        self.assertTrue(result['trace'][2]['finish_accepted'])
        self.assertIn('[SEARCH COMPLETION CHECK:', prompts[1])
        self.assertEqual(result['search_completion']['pending_count'], 0)
        self.assertIsNone(result['answer']['primary_event_id'])  # Gate does not choose a cause.

    def test_repeated_finish_is_bounded_and_reports_unresolved_coverage(self):
        count = 0
        def respond(url, model, system, user, **kwargs):
            nonlocal count
            count += 1
            if count <= 2:
                return dict(phase='finish', requests=[], reason='Ready')
            return dict(primary_event_id=None, findings=[], physical_cause_confirmed=False, limitations=[])
        with patch('ai.toby.incident_analyzer._json_response', side_effect=respond):
            result = analyze(self.tools, base_url='mock', model='mock', rounds=2)
        self.assertEqual(count, 3)
        self.assertEqual(result['search_completion']['status'], 'budget_exhausted')
        self.assertTrue(result['answer']['limitations'])
        self.assertTrue(all(not t['finish_accepted'] for t in result['trace']))


if __name__ == '__main__':
    unittest.main()
