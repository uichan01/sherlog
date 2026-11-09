"""The input contract is native Toby data, even if BE's tree differs."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ai.toby.log_pipeline import connect, ingest, HEADER, SOURCE
from ai.toby.native_bridge import build_snapshot, build_normal_reference, build_corpus
from ai.toby.normal_baseline import from_db
from ai.toby.service import analyze_incident_from_db


class NativeInputTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        lines = [
            ('00.000', '[FNC_PROC] ===> Run PROCESS mode NORMAL.rcp.'),
            ('00.100', 'Pressure = 10 Pa'),
            ('00.200', '[FNC_PROC] ===> End mode [SUCCESS]'),
            ('01.000', '[FNC_PROC] ===> Run PROCESS mode NORMAL.rcp.'),
            ('01.100', '[GAS] ===> Run setflow mode.'),
            ('01.200', 'Flow = 0.2 slm (setpoint : 10.0 slm)'),
            ('01.300', 'ERROR : Gas flow below setpoint'),
            ('01.400', '[GAS] ===> End setflow mode [ABORTED]'),
            ('01.500', '[FNC_PROC] ===> End mode [ABORTED]'),
        ]
        raw = [f'[2026/11/02 10:00:{clock}][PM] ( 42-I-source.cpp ) {message}' for clock, message in lines]
        (self.folder / 'run.log').write_text('\n'.join(raw) + '\n', encoding='utf-8')
        self.reference = connect(self.folder / 'reference.sqlite')
        self.addCleanup(self.reference.close)
        ingest(self.reference, self.folder)
        self.be = sqlite3.connect(':memory:')
        self.be.row_factory = sqlite3.Row
        self.addCleanup(self.be.close)
        self.be.executescript('''
            CREATE TABLE parsed_event(job_id,event_id,file_id,ts,pm,message,event_type,attrs_json);
            CREATE TABLE log_file(job_id,file_id,source_root,source_file);
            CREATE TABLE execution(job_id,execution_id,execution_type,start_event_id,pairing_status);
            CREATE TABLE incident(job_id,incident_id,execution_id);
            CREATE TABLE incident_evidence(job_id,incident_id,event_id,role);
            CREATE TABLE baseline_execution(baseline_id,job_id,execution_id,included);
        ''')
        self.be.execute('ALTER TABLE incident ADD COLUMN candidate_type TEXT DEFAULT "error"')
        self.be.execute('ALTER TABLE incident ADD COLUMN metrics_json TEXT DEFAULT "{}"')
        self.be.execute('ALTER TABLE execution ADD COLUMN parent_execution_id TEXT')
        self.be.execute('ALTER TABLE execution ADD COLUMN baseline_id TEXT')
        self.be.execute("INSERT INTO log_file VALUES('j','f','PM','run.log')")
        for n, line in reversed(list(enumerate(raw, 1))):
            ts, pm, message = HEADER.match(line).groups()
            self.be.execute('INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?)',
                ('j', f'PM/run.log:{n}', 'f', ts.replace('/', '-').replace(' ', 'T'), pm, SOURCE.sub('', message), None, '{}'))
        self.be.executemany('INSERT INTO execution(job_id,execution_id,execution_type,start_event_id,pairing_status) VALUES(?,?,?,?,?)',
            [('j', 'be-normal', 'process', 'PM/run.log:1', None), ('j', 'be-target', 'process', 'PM/run.log:4', None)])
        self.be.execute("INSERT INTO incident(job_id,incident_id,execution_id) VALUES('j','incident','be-target')")
        self.be.execute("INSERT INTO incident_evidence VALUES('j','incident','PM/run.log:9','trigger')")
        self.be.execute("INSERT INTO baseline_execution VALUES('baseline','j','be-normal',1)")

    def test_tables_initial_prompt_and_tool_probes_match_native(self):
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
        self.addCleanup(snapshot.close)
        for table, order in [('events','id'), ('executions','id'), ('readings','event_id,metric,unit')]:
            actual = [tuple(row) for row in snapshot.db.execute(f'SELECT * FROM {table} ORDER BY {order}')]
            expected = [tuple(row) for row in self.reference.execute(f'SELECT * FROM {table} ORDER BY {order}')]
            self.assertEqual(actual, expected, table)
        normal = build_normal_reference(self.be, 'baseline', max_events=100)
        expected_normal = from_db(self.reference, process_ids={1}, source='baseline',
                                  source_policy='be_applied_included_processes')
        self.assertEqual(normal, expected_normal)
        actual = analyze_incident_from_db(snapshot.db, snapshot.incident, normal, dry_run=True)
        expected = analyze_incident_from_db(self.reference, snapshot.incident, expected_normal, dry_run=True)
        self.assertEqual(actual, expected)
        self.assertEqual(snapshot.event_ids[9], 'PM/run.log:9')
        self.assertEqual(snapshot.execution_ids[snapshot.incident['process_id']], 'be-target')

    def test_missing_or_ambiguous_boundaries_are_not_silently_replaced(self):
        self.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:2'")
        from ai.toby.input_quality import TobyInputError
        with self.assertRaises(TobyInputError):
            build_snapshot(self.be, 'j', 'incident', max_events=100)

    def test_parsed_alarm_activation_remains_an_alarm_when_body_says_warning(self):
        self.be.execute("INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?)", (
            'j', 'PM/run.log:10', 'f', '2026-11-02T10:00:02.000', 'PM',
            '[SCAMS] [ACT][0164034][PM][Leak rate Warning!][Severity:1]',
            'alarm_act', '{}'))
        self.be.execute("UPDATE incident SET execution_id=NULL WHERE incident_id='incident'")
        self.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:10' WHERE incident_id='incident'")
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
        self.addCleanup(snapshot.close)
        self.assertEqual(snapshot.incident['kind'], 'EXPLICIT_ALARM')
        self.assertIsNone(snapshot.incident['process_id'])
        anchor = snapshot.db.execute('SELECT kind,message FROM events WHERE id=?',
                                     (snapshot.incident['anchor_event_id'],)).fetchone()
        self.assertEqual(anchor['kind'], 'alarm')
        self.assertIn('Warning!', anchor['message'])

    def test_incomplete_input_is_rejected_before_model(self):
        with self.assertRaisesRegex(ValueError, 'EVIDENCE_BUDGET_EXCEEDED'):
            build_corpus(self.be, 'j', max_events=8)
        self.be.execute("UPDATE parsed_event SET ts=NULL WHERE event_id='PM/run.log:2'")
        from ai.toby.input_quality import TobyInputError
        with self.assertRaises(TobyInputError):
            build_corpus(self.be, 'j', max_events=100)

    def test_included_normal_sample_is_not_expanded_to_all_successes(self):
        self.be.execute("UPDATE baseline_execution SET included=0")
        with self.assertRaisesRegex(ValueError, 'no included samples'):
            build_normal_reference(self.be, 'baseline', max_events=100)

    def test_large_job_keeps_selected_process_and_declares_restricted_scope(self):
        self.be.executemany('INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?)',
            [('j', f'PM/run.log:{n}', 'f', '2026-11-02T01:00:00.000', 'PM',
              'Pressure = 10 Pa', None, '{}') for n in range(10, 110)])
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=10)
        self.addCleanup(snapshot.close)
        self.assertFalse(snapshot.incident['retrieval_scope']['whole_job'])
        self.assertEqual(snapshot.db.execute('SELECT count(*) FROM events').fetchone()[0], 9)
        self.assertIn('PM/run.log:6', snapshot.event_ids.values())

    def test_approved_statistics_survive_deleted_or_unusable_normal_raw(self):
        from ai.toby.native_bridge import approved_normal_reference
        approved = dict(baseline_id='baseline', included_samples=[], deleted_sample_jobs=['deleted'],
                        recipe='NORMAL.rcp', process_type='PROC',
                        items=[dict(key='param:gas:flow', kind='parameter', lower=9, upper=11, sample_refs=[])])
        normal = approved_normal_reference(self.be, 'baseline', approved, max_events=100)
        self.assertEqual(normal['source'], 'baseline')
        self.assertEqual(normal['native_sample_status'], 'all_training_raw_deleted')
        self.assertEqual(normal['approved_statistics'][0]['lower'], 9)
        self.assertIn('function_mean', normal['comparison_semantics'])
        approved['included_samples'] = [{'job_id':'j','execution_id':'be-normal'}]
        partial = approved_normal_reference(self.be, 'baseline', approved, max_events=100)
        self.assertEqual(partial['native_sample_status'], 'partial_training_raw')
        self.assertEqual(partial['approved_statistics'][0]['upper'], 11)
        normal = approved_normal_reference(self.be, 'baseline', approved, max_events=2)
        self.assertEqual(normal['native_sample_status'], 'training_raw_cannot_be_reconstructed')
        self.assertEqual(normal['approved_statistics'][0]['upper'], 11)

    def test_bad_tool_arguments_are_rejected_before_sql(self):
        from ai.toby.llm_tools import InvestigationTools
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
        self.addCleanup(snapshot.close)
        tools = InvestigationTools(snapshot.db, snapshot.incident, from_db(self.reference, process_ids={1}))
        for tool, args in [('get_execution_context', {'execution_id': []}),
                           ('get_events_around', {'event_id': True}),
                           ('get_process_inventory', {'cursor': '1'}),
                           ('get_parameter_history', {'module': {}, 'metric':'flow'}),
                           ('get_process_inventory', {'invented': 1})]:
            with self.subTest(tool=tool, args=args), self.assertRaises(ValueError):
                tools.call(tool, **args)
        result = tools.call('get_normal_comparison', execution_id=snapshot.incident['process_id'])
        self.assertGreater(result['summary']['rows_scanned'], 2)

    def test_approved_statistics_are_not_applied_to_another_process(self):
        from ai.toby.llm_tools import InvestigationTools
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
        self.addCleanup(snapshot.close)
        normal = from_db(self.reference, process_ids={1})
        normal.update(approved_recipe='NORMAL.rcp', approved_process_type='PROC',
                      approved_statistics=[dict(key='process',lower=100,upper=300)])
        tools = InvestigationTools(snapshot.db, snapshot.incident, normal)
        chosen = tools.call('get_normal_comparison', execution_id=snapshot.incident['process_id'])
        self.assertEqual(len(chosen['summary']['approved_statistics']), 1)
        # Same recipe, but a different actual Process: do not assume BE applied it.
        other = tools.call('get_normal_comparison', execution_id=1)
        self.assertEqual(other['summary']['approved_statistics'], [])
        initial=tools.initial()
        self.assertEqual(initial['verified_input_conditions']['unpositioned_event_count'], 0)
        self.assertIsNone(initial['verified_input_conditions']['pairing_disagreement'])

    def test_open_process_tail_is_raw_even_when_all_functions_have_ended(self):
        from ai.toby.llm_tools_v2 import InvestigationToolsV2
        from ai.toby.normal_baseline import load
        # A process can be left open while its final child successfully closed.
        db = self.reference
        db.execute("DELETE FROM events WHERE id=9")
        db.execute("UPDATE executions SET end_event_id=NULL,end_ts=NULL,status='OPEN' WHERE id=2")
        incident=dict(kind='END_NOT_RECORDED',anchor_event_id=4,process_id=2,execution_id=2)
        tools=InvestigationToolsV2(db,incident,load(None))
        initial=tools.initial()
        tails=initial['observed_facts']['open_execution_tails']
        self.assertTrue(any(row['execution_id']==2 and row['last_event_id']==8 for row in tails))
        self.assertIn(8,{r['id'] for r in initial['protected_raw_events']})
        self.assertIn(7,{r['id'] for r in initial['protected_raw_events']})
        self.assertEqual(initial['observed_facts']['coverage_end_ts'],'2026-11-02T10:00:01.400')

    def test_backend_duration_and_parameter_are_not_redetected_from_run_text(self):
        for rule, candidate_type, item, related in (
            ('duration_deviation', 'duration', {'metric_key': 'duration.deviation',
                'item_key': 'process', 'value': -80.0, 'unit': '%',
                'observed_ms': 500.0, 'mean_ms': 2500.0,
                'evidence_refs': ['PM/run.log:4', 'PM/run.log:9']}, 'PM/run.log:9'),
            ('parameter_out_of_range', 'parameter', {'metric_key': 'parameter.value',
                'item_key': 'Flow', 'value': 0.2, 'unit': 'slm',
                'lower': 9.0, 'upper': 11.0,
                'evidence_refs': ['PM/run.log:6']}, 'PM/run.log:6')):
            with self.subTest(rule=rule):
                self.be.execute('UPDATE incident SET candidate_type=?,metrics_json=? WHERE incident_id=?',
                    (candidate_type, json.dumps({'rule_id': rule, 'baseline_id': 'baseline',
                                                  'items': [item]}), 'incident'))
                self.be.execute("UPDATE execution SET baseline_id='baseline' WHERE execution_id='be-target'")
                self.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:4' WHERE incident_id='incident'")
                self.be.execute('INSERT OR IGNORE INTO incident_evidence VALUES(?,?,?,?)',
                    ('j', 'incident', related, 'related'))
                snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
                try:
                    result = analyze_incident_from_db(snapshot.db, snapshot.incident,
                        build_normal_reference(self.be, 'baseline', max_events=100), dry_run=True)
                    selected = result['initial_context']['incident']['selected_rule_observation']
                    self.assertEqual(selected['rule_id'], rule)
                    self.assertEqual(selected['items'][0]['value'], item['value'])
                    self.assertTrue({entry['event_id'] for entry in selected['evidence']}
                                    <= {row['id'] for row in result['initial_context']['protected_raw_events']})
                    self.assertEqual(snapshot.incident['kind'], rule.upper())
                finally:
                    snapshot.close()
                self.be.execute("DELETE FROM incident_evidence WHERE role='related'")

    def test_backend_pairing_conflict_remains_visible_instead_of_becoming_success(self):
        self.be.execute("UPDATE execution SET pairing_status='missing_end' WHERE execution_id='be-target'")
        self.be.execute('UPDATE incident SET candidate_type=?,metrics_json=? WHERE incident_id=?',
            ('structure', json.dumps({'rule_id': 'missing_end', 'items': []}), 'incident'))
        self.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:4' WHERE incident_id='incident'")
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
        try:
            self.assertEqual(snapshot.incident['kind'], 'END_NOT_RECORDED')
            self.assertEqual(snapshot.incident['selected_rule_observation']['native_pairing_disagreement']
                             ['native_status'], 'ABORTED')
        finally:
            snapshot.close()

    def test_recorded_structural_rules_keep_original_scope_when_native_has_no_subfunction(self):
        for rule, anchor, kind in (
            ('duplicate_run', 'PM/run.log:5', 'DUPLICATE_RUN'),
            ('subfunction_end_missing', 'PM/run.log:5', 'END_NOT_RECORDED'),
            ('orphan_end', 'PM/run.log:9', 'ORPHAN_END')):
            with self.subTest(rule=rule):
                self.be.execute("DELETE FROM execution WHERE execution_id='be-child'")
                self.be.execute('INSERT INTO execution'
                    '(job_id,execution_id,execution_type,start_event_id,pairing_status,parent_execution_id)'
                    ' VALUES(?,?,?,?,?,?)',
                    ('j', 'be-child', 'subfunction',
                     anchor if rule != 'orphan_end' else None,
                     'boundary_only' if rule == 'subfunction_end_missing' else rule, 'be-target'))
                self.be.execute('UPDATE incident SET execution_id=?,candidate_type=?,metrics_json=?'
                    ' WHERE incident_id=?',
                    ('be-child', 'structure', json.dumps({'rule_id': rule, 'items': []}), 'incident'))
                self.be.execute('UPDATE incident_evidence SET event_id=? WHERE incident_id=?',
                    (anchor, 'incident'))
                snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
                try:
                    self.assertEqual(snapshot.incident['kind'], kind)
                    self.assertIsNone(snapshot.incident['execution_id'])
                    self.assertEqual(snapshot.incident['backend_incident_execution_id'], 'be-child')
                    self.assertIsNotNone(snapshot.incident['process_id'])
                    initial = analyze_incident_from_db(snapshot.db, snapshot.incident, dry_run=True)
                    self.assertIn(snapshot.incident['anchor_event_id'],
                        {row['id'] for row in initial['initial_context']['protected_raw_events']})
                finally:
                    snapshot.close()

        self.be.execute("UPDATE execution SET pairing_status='paired' WHERE execution_id='be-normal'")
        self.be.execute('UPDATE incident SET execution_id=?,candidate_type=?,metrics_json=?'
            ' WHERE incident_id=?',
            ('be-normal', 'structure', json.dumps({'rule_id': 'post_missing', 'items': []}), 'incident'))
        self.be.execute('UPDATE incident_evidence SET event_id=? WHERE incident_id=?',
            ('PM/run.log:3', 'incident'))
        snapshot = build_snapshot(self.be, 'j', 'incident', max_events=100)
        try:
            self.assertEqual(snapshot.incident['kind'], 'POST_MISSING')
            self.assertEqual(snapshot.incident['backend_process_execution_id'], 'be-normal')
        finally:
            snapshot.close()

    def test_recorded_rule_must_match_backend_candidate_type(self):
        self.be.execute('UPDATE incident SET candidate_type=?,metrics_json=? WHERE incident_id=?',
            ('error', json.dumps({'rule_id': 'duration_deviation', 'items': []}), 'incident'))
        self.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:4' WHERE incident_id='incident'")
        from ai.toby.input_quality import TobyInputError
        with self.assertRaisesRegex(TobyInputError, 'type and rule disagree'):
            build_snapshot(self.be, 'j', 'incident', max_events=100)


if __name__ == '__main__':
    unittest.main()
