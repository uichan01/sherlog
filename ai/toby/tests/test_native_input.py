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
        self.be.execute("INSERT INTO log_file VALUES('j','f','PM','run.log')")
        for n, line in reversed(list(enumerate(raw, 1))):
            ts, pm, message = HEADER.match(line).groups()
            self.be.execute('INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?)',
                ('j', f'PM/run.log:{n}', 'f', ts.replace('/', '-').replace(' ', 'T'), pm, SOURCE.sub('', message), None, '{}'))
        self.be.executemany('INSERT INTO execution VALUES(?,?,?,?,?)',
            [('j', 'be-normal', 'process', 'PM/run.log:1', None), ('j', 'be-target', 'process', 'PM/run.log:4', None)])
        self.be.execute("INSERT INTO incident VALUES('j','incident','be-target')")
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
        with self.assertRaisesRegex(ValueError, 'budget exceeded'):
            build_corpus(self.be, 'j', max_events=8)
        self.be.execute("UPDATE parsed_event SET ts=NULL WHERE event_id='PM/run.log:2'")
        from ai.toby.input_quality import TobyInputError
        with self.assertRaises(TobyInputError):
            build_corpus(self.be, 'j', max_events=100)

    def test_included_normal_sample_is_not_expanded_to_all_successes(self):
        self.be.execute("UPDATE baseline_execution SET included=0")
        with self.assertRaisesRegex(ValueError, 'no included samples'):
            build_normal_reference(self.be, 'baseline', max_events=100)


if __name__ == '__main__':
    unittest.main()
