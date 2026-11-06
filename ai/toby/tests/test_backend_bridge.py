"""The BE adapter preserves source identity and Toby parsing semantics."""
import json
import io
import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from ai.toby.backend_bridge import (_raw_ids_in_model_requests, analyze_stored_incident,
                                    _legacy_build_normal_reference as build_normal_reference,
                                    _legacy_build_snapshot as build_snapshot,
                                    build_snapshot as native_build_snapshot)
from ai.toby.parallel_evidence_tools import InvestigationToolsV3


class BackendBridgeTest(unittest.TestCase):
    def test_model_visibility_counts_raw_rows_not_summary_ids(self):
        audit = [{"user": json.dumps({"anchor": {"id": 2}, "raw_events": [{"id": 4}],
                                      "summary": {"event_id": 99}})},
                 {"user": '{"protected_raw_events":[{"id":5}]}\n[ROUND 1/5]'}]
        self.assertEqual(_raw_ids_in_model_requests(audit), {2, 4, 5})

    def setUp(self):
        self.be = sqlite3.connect(":memory:")
        self.be.row_factory = sqlite3.Row
        self.be.executescript("""
            CREATE TABLE incident(job_id TEXT,incident_id TEXT,execution_id TEXT,candidate_type TEXT);
            CREATE TABLE incident_evidence(job_id TEXT,incident_id TEXT,event_id TEXT,role TEXT);
            CREATE TABLE execution(job_id TEXT,execution_id TEXT,parent_execution_id TEXT,
                execution_type TEXT,start_event_id TEXT,end_event_id TEXT,pairing_status TEXT,step_no INTEGER,
                ordinal INTEGER DEFAULT 1);
            CREATE TABLE normal_baseline(baseline_id TEXT,recipe TEXT);
            CREATE TABLE baseline_execution(baseline_id TEXT,job_id TEXT,execution_id TEXT,included INTEGER);
            CREATE TABLE analysis_job(job_id TEXT,config_json TEXT);
            CREATE TABLE log_file(job_id TEXT,file_id TEXT,source_root TEXT,source_file TEXT);
            CREATE TABLE parsed_event(job_id TEXT,event_id TEXT,file_id TEXT,execution_id TEXT,
                byte_offset INTEGER,pm TEXT,ts TEXT,submodule TEXT,function TEXT,status TEXT,
                process_type TEXT,message TEXT,attrs_json TEXT);
        """)
        self.be.executemany("INSERT INTO log_file VALUES(?,?,?,?)", [
            ("job", "seq", "Module1", "sequence_10.log"),
            ("job", "gas", "Module1", "PHY_GAS01_10.log")])
        self.be.execute("INSERT INTO analysis_job VALUES(?,?)", ("job", json.dumps({"pm": "Module1"})))
        self.be.executemany("""INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,
            start_event_id,end_event_id,pairing_status,step_no) VALUES(?,?,?,?,?,?,?,?)""", [
            ("job", "proc", None, "process", "Module1/sequence_10.log:1", "Module1/sequence_10.log:7", "paired", None),
            ("job", "step", "proc", "step", "Module1/sequence_10.log:2", None, "boundary_only", 4),
            ("job", "gasfn", None, "function", "Module1/PHY_GAS01_10.log:3", "Module1/PHY_GAS01_10.log:6", "paired", None)])
        lines = [
            (1, "seq", "proc", "10:00:00", "FNC_PROC ===> Run PROCESS mode.", "process_run", None, {"recipe": "ETCH_A.rcp"}),
            (2, "seq", "step", "10:00:01", "===> [FNC_PROC] Run 4 Step [Gas] Process.", "step_run", None, {"step_name": "Gas"}),
            (3, "gas", "gasfn", "10:00:02", "[PHY_GAS01] ===> Run setflow mode.", "function_run", None, {}),
            (4, "gas", "gasfn", "10:00:03", "Gas flow : 0.2 slm (setpoint : 10.0 slm)", "param", None, {}),
            (5, "gas", "gasfn", "10:00:04", "ERROR : Gas flow below setpoint", "error", None, {}),
            (6, "gas", "gasfn", "10:00:05", "[PHY_GAS01] ===> End setflow mode [ABORTED]", "function_end", "ABORTED", {}),
            (7, "seq", "proc", "10:00:06", "FNC_PROC ===> End PROCESS mode [ABORTED]", "process_end", "ABORTED", {}),
        ]
        for n, file_id, execution_id, clock, message, event_type, status, attrs in lines:
            source_file = "sequence_10.log" if file_id == "seq" else "PHY_GAS01_10.log"
            event_id = f"Module1/{source_file}:{n}"
            self.be.execute("INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                "job", event_id, file_id, execution_id, n, "Module1", "2026-11-02T" + clock + ".000",
                "PHY_GAS01" if file_id == "gas" else "FNC_PROC", "setflow" if file_id == "gas" and n in (3, 6) else None,
                status, "PROC" if file_id == "seq" else None, message, json.dumps(attrs)))
        self.be.execute("INSERT INTO incident VALUES(?,?,?,?)", ("job", "inc", "proc", "error"))
        self.be.execute("INSERT INTO incident_evidence VALUES(?,?,?,?)", ("job", "inc", "Module1/sequence_10.log:7", "trigger"))
        self.be.commit()

    def tearDown(self):
        self.be.close()

    def test_target_value_and_source_roundtrip(self):
        snapshot = build_snapshot(self.be, "job", "inc")
        try:
            row = snapshot.db.execute("SELECT * FROM events WHERE message LIKE 'Gas flow :%'").fetchone()
            self.assertEqual(snapshot.event_ids[row["id"]], "Module1/PHY_GAS01_10.log:4")
            self.assertEqual(row["process_id"], snapshot.incident["process_id"])
            self.assertEqual(row["association"], "time_only")
            self.assertEqual(row["template"], "Gas flow : <NUM> slm (setpoint : <NUM> slm)")
            self.assertEqual([(r[0], r[1], r[2]) for r in snapshot.db.execute(
                "SELECT metric,value,unit FROM readings WHERE event_id=? ORDER BY metric", (row["id"],))],
                [("gas flow", 0.2, "slm"), ("setpoint", 10.0, "slm")])
            tools = InvestigationToolsV3(snapshot.db, snapshot.incident, {"source": None, "metrics": [], "templates": []})
            initial = tools.initial()
            self.assertEqual(initial["anchor"]["id"], snapshot.incident["anchor_event_id"])
            self.assertIn(row["id"], [x["id"] for x in initial["protected_raw_events"]])
        finally:
            snapshot.close()

    def test_missing_process_end_is_analyzable_when_next_run_is_observed(self):
        self.be.execute("UPDATE execution SET end_event_id=NULL,pairing_status='missing_end' WHERE execution_id='proc'")
        self.be.execute("UPDATE parsed_event SET message='Process status pending',status=NULL WHERE event_id='Module1/sequence_10.log:7'")
        self.be.execute("INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            'job','Module1/sequence_10.log:8','seq','proc',8,'Module1',
            '2026-11-02T10:00:07.000','FNC_PROC',None,None,'PROC',
            'FNC_PROC ===> Run PROCESS mode.','{}'))
        self.be.execute("UPDATE incident SET candidate_type='structure' WHERE incident_id='inc'")
        self.be.execute("DELETE FROM incident_evidence WHERE incident_id='inc'")
        self.be.execute("INSERT INTO incident_evidence VALUES(?,?,?,?)",
                        ('job','inc','Module1/sequence_10.log:1','trigger'))
        snapshot=native_build_snapshot(self.be,'job','inc')
        try:
            self.assertEqual(snapshot.incident['kind'],'END_NOT_RECORDED')
            self.assertIsNone(snapshot.db.execute(
                "SELECT end_event_id FROM executions WHERE id=?",(snapshot.incident['execution_id'],)).fetchone()[0])
        finally:
            snapshot.close()

    def test_complete_capture_missing_end_keeps_backend_observation(self):
        self.be.execute("UPDATE execution SET end_event_id=NULL,pairing_status='missing_end' WHERE execution_id='proc'")
        self.be.execute("UPDATE parsed_event SET message='Process status pending',status=NULL WHERE event_id='Module1/sequence_10.log:7'")
        self.be.execute("UPDATE incident SET candidate_type='structure' WHERE incident_id='inc'")
        self.be.execute("DELETE FROM incident_evidence WHERE incident_id='inc'")
        self.be.execute("INSERT INTO incident_evidence VALUES(?,?,?,?)",
                        ('job','inc','Module1/sequence_10.log:1','trigger'))
        snapshot=native_build_snapshot(self.be,'job','inc')
        try:
            self.assertEqual(snapshot.incident['kind'],'END_NOT_RECORDED')
        finally:
            snapshot.close()

    def test_function_incident_uses_unique_process_as_time_scope(self):
        self.be.execute("UPDATE incident SET execution_id='gasfn' WHERE incident_id='inc'")
        self.be.execute("DELETE FROM incident_evidence WHERE incident_id='inc'")
        self.be.execute("INSERT INTO incident_evidence VALUES(?,?,?,?)",
                        ("job", "inc", "Module1/PHY_GAS01_10.log:5", "trigger"))
        snapshot = build_snapshot(self.be, "job", "inc")
        try:
            self.assertEqual(snapshot.incident["process_id"], 1)
            self.assertEqual(snapshot.incident["execution_id"], 3)
            self.assertEqual(snapshot.incident["kind"], "ABORTED_EXECUTION")
            self.assertIsNone(snapshot.db.execute(
                "SELECT parent_id FROM executions WHERE id=?",
                (snapshot.incident["execution_id"],)).fetchone()["parent_id"])
        finally:
            snapshot.close()

    def test_incident_evidence_before_process_start_is_preserved(self):
        self.be.execute("INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            "job", "Module1/PHY_GAS01_10.log:8", "gas", None, 8, "Module1",
            "2026-11-02T09:59:00.000", "PHY_GAS01", None, None, None,
            "Controller warning before process", "{}"))
        self.be.execute("INSERT INTO incident_evidence VALUES(?,?,?,?)", (
            "job", "inc", "Module1/PHY_GAS01_10.log:8", "preceding"))
        snapshot = build_snapshot(self.be, "job", "inc")
        try:
            self.assertIn("Module1/PHY_GAS01_10.log:8", snapshot.event_ids.values())
        finally:
            snapshot.close()

    def test_ambiguous_overlap_is_not_claimed_as_same_process(self):
        self.be.execute("""INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,
            start_event_id,end_event_id,pairing_status,step_no) VALUES(?,?,?,?,?,?,?,?)""", (
            "job", "other", None, "process", "Module1/sequence_10.log:2", "Module1/sequence_10.log:7", "paired", None))
        snapshot = build_snapshot(self.be, "job", "inc")
        try:
            row = snapshot.db.execute("SELECT * FROM events WHERE message LIKE 'Gas flow :%'").fetchone()
            self.assertIsNone(row["process_id"])
            self.assertEqual(row["association"], "unassigned")
        finally:
            snapshot.close()

    def test_normal_reference_uses_included_success_process(self):
        self.be.execute("INSERT INTO normal_baseline VALUES(?,?)", ("base", "ETCH_A.rcp"))
        self.be.execute("INSERT INTO analysis_job VALUES(?,?)", ("normal", json.dumps({"pm": "Module1"})))
        self.be.execute("INSERT INTO baseline_execution VALUES(?,?,?,1)", ("base", "normal", "np"))
        self.be.execute("INSERT INTO log_file VALUES(?,?,?,?)", ("normal", "nf", "Module1", "normal.log"))
        self.be.execute("""INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,
            start_event_id,end_event_id,pairing_status,step_no) VALUES(?,?,?,?,?,?,?,?)""",
            ("normal", "np", None, "process", "Module1/normal.log:1", "Module1/normal.log:5", "paired", None))
        self.be.execute("""INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,
            start_event_id,end_event_id,pairing_status,step_no) VALUES(?,?,?,?,?,?,?,?)""",
            ("normal", "ns", "np", "step", "Module1/normal.log:2", None, "boundary_only", 4))
        rows = [
            (1, "np", "10:00:00", "Run PROCESS mode.", "PROC", None, {}),
            (2, "ns", "10:00:01", "Run 4 Step [Gas]", "PROC", None, {"step_name": "Gas"}),
            (3, None, "10:00:02", "Gas flow : 10.0 slm", None, None, {}),
            (4, None, "10:00:03", "Gas flow : 10.2 slm", None, None, {}),
            (5, "np", "10:00:04", "End PROCESS mode [SUCCESS]", "PROC", "SUCCESS", {}),
        ]
        for n, execution_id, clock, message, process_type, status, attrs in rows:
            self.be.execute("INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                "normal", f"Module1/normal.log:{n}", "nf", execution_id, n, "Module1",
                "2026-11-01T" + clock + ".000", "FNC_PROC" if n in (1, 2, 5) else "PHY_GAS01",
                None, status, process_type, message, json.dumps(attrs)))
        reference = build_normal_reference(self.be, "base")
        flow = next(item for item in reference["metrics"] if item["metric"] == "gas flow")
        self.assertEqual((flow["step"], flow["min"], flow["max"], flow["sample_count"]),
                         ("Gas", 10.0, 10.2, 2))
        self.assertEqual(reference["source_policy"], "be_applied_included_processes")
        # A concurrent Process and its unassigned lines cannot contaminate an
        # included normal sample merely because their timestamps overlap.
        self.be.execute("""UPDATE parsed_event SET execution_id='ns' WHERE job_id='normal'
            AND event_id IN ('Module1/normal.log:3','Module1/normal.log:4')""")
        self.be.execute("""INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,
            start_event_id,end_event_id,pairing_status,step_no) VALUES(?,?,?,?,?,?,?,?)""",
            ("normal", "other", None, "process", "Module1/normal.log:6", "Module1/normal.log:7", "paired", None))
        for n, owner, clock, message, status in [
            (6, "other", "10:00:01.500", "Run other process", None),
            (7, "other", "10:00:03.500", "End other process [SUCCESS]", "SUCCESS"),
            (8, "other", "10:00:02.500", "Gas flow : 999.0 slm", None),
            (9, None, "10:00:02.600", "Gas flow : 888.0 slm", None),
        ]:
            self.be.execute("INSERT INTO parsed_event VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                "normal", f"Module1/normal.log:{n}", "nf", owner, n, "Module1",
                "2026-11-01T" + clock, "PHY_GAS01", None, status, None, message, "{}"))
        reference = build_normal_reference(self.be, "base")
        flow = next(item for item in reference["metrics"] if item["metric"] == "gas flow")
        self.assertEqual((flow["min"], flow["max"], flow["sample_count"]), (10.0, 10.2, 2))

    def test_stored_incident_enters_toby_with_be_event_identity(self):
        class Database:
            @contextmanager
            def reader(inner):
                yield self.be

        result = analyze_stored_incident(Database(), "job", "inc", dry_run=True)
        self.assertEqual(result["status"], "DRY_RUN")
        self.assertEqual(result["backend_refs"]["anchor_event_id"], "Module1/sequence_10.log:7")
        self.assertEqual(result["backend_refs"]["process_execution_id"], "proc")
        self.assertIn("Gas flow : 0.2 slm", result["first_search_user"])

    def test_live_result_source_maps_to_original_file_and_line(self):
        class Database:
            @contextmanager
            def reader(inner):
                yield self.be

        def fake_analysis(db, incident, normal, **kwargs):
            row = db.execute("SELECT * FROM events WHERE message LIKE 'Gas flow :%'").fetchone()
            return {"status": "VALID_CITATIONS", "answer": {"primary_event_id": row["id"]},
                    "sources": [{"event_id": row["id"], "source_file": "not-authoritative",
                                 "source_line": 999, "source_module": "not-authoritative",
                                 "ts": "1900-01-01T00:00:00"}]}

        with patch("ai.toby.service.analyze_incident_from_db", side_effect=fake_analysis):
            result = analyze_stored_incident(Database(), "job", "inc", base_url="local", model="model")
        self.assertEqual(result["backend_refs"]["sources"], [{
            "job_id": "job", "event_id": "Module1/PHY_GAS01_10.log:4",
            "source_root": "Module1", "source_file": "PHY_GAS01_10.log",
            "line_no": 4, "ts": "2026-11-02T10:00:03.000", "source_module": "PHY_GAS01"}])
        self.assertEqual(result["backend_refs"]["primary_event_id"], "Module1/PHY_GAS01_10.log:4")
        self.assertTrue(result["backend_refs"]["valid_for_publication"])

    def test_search_round_cites_newly_opened_raw_event_and_audits_prompts(self):
        class Database:
            @contextmanager
            def reader(inner):
                yield self.be

        class Response:
            def __init__(self, value):
                self.body = io.BytesIO(json.dumps({
                    "model": "test-model", "usage": {"prompt_tokens": 20, "completion_tokens": 10},
                    "choices": [{"finish_reason": "stop", "message": {
                        "content": json.dumps(value)}}],
                }).encode("utf-8"))

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.body.close()

            def read(self, size=-1):
                return self.body.read(size)

        prompts = []

        def model_request(request, timeout):
            payload = json.loads(request.data)
            prompts.append(payload)
            if len(prompts) == 1:
                value = {"phase": "search", "requests": [{"tool": "get_process_inventory"}],
                         "reason": "Inspect process"}
            else:
                final = json.loads(payload["messages"][1]["content"])
                events = final["raw_events"] + final["boundary_events"]
                gas = next(event for event in events if "Gas flow : 0.2" in event["message"])
                value = {"primary_event_id": gas["id"], "findings": [{
                    "event_id": gas["id"], "evidence_event_ids": [gas["id"]],
                    "observation_status": "directly_observed", "incident_relation": "plausible",
                    "recovery_status": "not_observed", "description": "Measured flow differs"}],
                    "physical_cause_confirmed": False, "limitations": [],
                    "roles": {"first_observed_signal_id": gas["id"],
                              "abort_observation_event_ids": [],
                              "last_observed_event_id": None,
                              "parallel_context_event_ids": [],
                              "cause_status": "plausible"}}
            return Response(value)

        with patch("ai.toby.incident_analyzer.urllib.request.urlopen", side_effect=model_request):
            result = analyze_stored_incident(Database(), "job", "inc", base_url="http://localhost/v1",
                                             model="test-model", rounds=1,
                                             count_tokens=lambda model, messages: 20)
        self.assertEqual(result["status"], "VALID_CITATIONS")
        self.assertEqual(result["backend_refs"]["primary_event_id"], "Module1/PHY_GAS01_10.log:4")
        self.assertEqual(len(prompts), 2)
        self.assertEqual(len(result["private_prompt_audit"]), 2)
        self.assertIn("Gas flow : 0.2", result["private_prompt_audit"][1]["user"])

    def test_invalid_optional_role_is_retained_as_failed_result_without_crashing(self):
        class Database:
            @contextmanager
            def reader(inner):
                yield self.be

        raw = {"status": "INVALID_ROLE_OUTPUT", "answer": {"primary_event_id": None,
               "roles": {"last_observed_event_id": 999999}}, "sources": []}
        with patch("ai.toby.service.analyze_incident_from_db", return_value=raw):
            result = analyze_stored_incident(Database(), "job", "inc", base_url="local", model="model")
        self.assertEqual(result["status"], "INVALID_ROLE_OUTPUT")
        self.assertEqual(result["answer"]["roles"]["last_observed_event_id"], 999999)
        self.assertIsNone(result["backend_refs"]["last_observed_event_id"])
        self.assertFalse(result["backend_refs"]["valid_for_publication"])
        self.assertTrue(result["backend_refs"]["mapping_issues"])


if __name__ == "__main__":
    unittest.main()
