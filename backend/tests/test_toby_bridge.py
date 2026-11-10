"""Toby can search stored BE events without reparsing or losing source IDs."""

import json
import io
from pathlib import Path
import sqlite3
import subprocess
import sys
import pytest
from unittest.mock import patch

from api.toby_adapter import TobyStorageAdapter
from api.event_repository import event_row, restore_event
from analysis.hierarchy import Segment, build_hierarchy
from storage import encode_json
from test_analyses_api import prepared as base_prepared
from test_evidence_pipeline import attach_baseline
from test_profiles_api import running


def native_fixture_messages(runtime, job_id='j1'):
    """This test uses readable native log messages, not the old 'synthetic' stub."""
    def save(unit):
        rows = unit.fetchall('SELECT event_id,event_type,status FROM parsed_event WHERE job_id=?', (job_id,))
        for row in rows:
            message = ('[FNC_PROC] ===> Run PROCESS mode R1.rcp.' if row['event_type'] == 'process_run' else
                       '[FNC_PROC] ===> End mode [' + (row['status'] or 'SUCCESS') + ']' if row['event_type'] == 'process_end' else
                       'ERROR : observed fixture failure' if row['event_type'] == 'error' else 'Fixture observation')
            unit.execute("UPDATE parsed_event SET pm='Module1',message=? WHERE job_id=? AND event_id=?",
                         (message, job_id, row['event_id']))
        unit.execute("UPDATE parsed_event SET ts='2026-10-06T18:00:00.501' WHERE job_id=? AND ts='2026-10-06T18:00:00.500001'", (job_id,))
    runtime.database.write(save)


@pytest.fixture
def prepared(base_prepared):
    native_fixture_messages(base_prepared[1])
    return base_prepared


def test_real_backend_snapshot_enters_toby(prepared):
    _, runtime, _ = prepared
    result = TobyStorageAdapter(runtime.database).analyze("j1", "i1", dry_run=True)
    assert result["status"] == "DRY_RUN"
    assert result["backend_refs"]["process_execution_id"] is not None
    assert result["backend_refs"]["anchor_event_id"]
    assert result["tool_probes"]["process_inventory"]


def test_parity_diagnostic_rejects_different_selected_incident(prepared):
    from ai.toby.native_bridge import build_snapshot
    from scripts.check_toby_input_parity import compare
    _, runtime, _ = prepared
    with runtime.database.reader() as unit:
        reference = build_snapshot(unit, 'j1', 'i1', max_events=100)
    try:
        good = compare(runtime.database, reference.db, 'j1', 'i1', None, reference.incident)
        assert good['passed'], good
        different = {**reference.incident, 'incident_id': 'another-selected-incident'}
        bad = compare(runtime.database, reference.db, 'j1', 'i1', None, different)
        assert not bad['passed']
        assert not bad['checks']['selected_incident']
    finally:
        reference.close()


def test_real_backend_applied_baseline_is_used(prepared):
    _, runtime, day = prepared
    attach_baseline(runtime, day)
    native_fixture_messages(runtime, 'normal')
    result = TobyStorageAdapter(runtime.database).analyze("j1", "i1", dry_run=True)
    assert result["backend_refs"]["baseline_id"] == "b1"
    assert result["initial_context"]["normal_source"] == "b1"


def test_missing_incident_execution_uses_unique_reconstructed_process_baseline(prepared):
    from api.analysis_repository import AnalysisRepository
    _, runtime, day = prepared
    attach_baseline(runtime, day)
    native_fixture_messages(runtime, 'normal')
    runtime.database.write(lambda u: u.execute("UPDATE incident SET execution_id=NULL WHERE job_id='j1' AND incident_id='i1'"))
    with runtime.database.reader() as unit, unit.query_budget(2), patch(
            'ai.toby.native_bridge.build_snapshot', side_effect=AssertionError('No full corpus at admission')):
        context = AnalysisRepository(runtime.database).context(unit, 'j1', 'i1', 'explanation', 1000)
    assert context.execution_id is None and context.execution is None
    assert context.comparison_scope_basis == 'unique_pm_process_interval'
    assert context.process.execution_id == 'p1'
    assert context.baseline.baseline_id == 'b1'
    result = TobyStorageAdapter(runtime.database).analyze('j1', 'i1', dry_run=True)
    assert result['backend_refs']['baseline_id'] == 'b1'
    assert result['initial_context']['normal_source'] == 'b1'
    assert result['normal_reference_resolution']['native_match'] is True


def test_native_mismatch_drops_comparison_instead_of_failing_incident(prepared):
    from ai.toby.backend_bridge import build_snapshot
    _, runtime, day = prepared
    attach_baseline(runtime, day)
    native_fixture_messages(runtime, 'normal')
    runtime.database.write(lambda u: u.execute("UPDATE incident SET execution_id=NULL WHERE job_id='j1' AND incident_id='i1'"))
    def mismatch(*args, **kwargs):
        snapshot = build_snapshot(*args, **kwargs)
        snapshot.execution_ids[snapshot.incident['process_id']] = None
        return snapshot
    with patch('ai.toby.backend_bridge.build_snapshot', side_effect=mismatch):
        result = TobyStorageAdapter(runtime.database).analyze('j1', 'i1', dry_run=True)
    assert result['status'] == 'DRY_RUN'
    assert result['backend_refs']['baseline_id'] is None
    assert result['initial_context']['normal_source'] is None
    assert result['normal_reference_resolution']['native_match'] is False


def test_fallback_baseline_remains_in_admission_fingerprint(prepared):
    from api.analysis_repository import AnalysisRepository
    from api.catalog_paging import digest
    _, runtime, day = prepared
    attach_baseline(runtime, day)
    runtime.database.write(lambda u: u.execute("UPDATE incident SET execution_id=NULL WHERE job_id='j1' AND incident_id='i1'"))
    repository = AnalysisRepository(runtime.database)
    with runtime.database.reader() as unit:
        first = repository.context(unit, 'j1', 'i1', 'explanation', 1000)
    runtime.database.write(lambda u: u.execute("UPDATE baseline_execution SET reason='changed provenance' WHERE baseline_id='b1'"))
    with runtime.database.reader() as unit:
        changed = repository.context(unit, 'j1', 'i1', 'explanation', 1000)
    assert digest(first.model_dump()) != digest(changed.model_dump())


@pytest.mark.parametrize('variant', ['other_pm', 'ambiguous_process', 'no_selection', 'missing_end'])
def test_missing_execution_does_not_borrow_unrelated_baseline(prepared, variant):
    from api.analysis_repository import AnalysisRepository
    _, runtime, day = prepared
    attach_baseline(runtime, day)
    native_fixture_messages(runtime, 'normal')
    def change(u):
        u.execute("UPDATE incident SET execution_id=NULL WHERE job_id='j1' AND incident_id='i1'")
        if variant == 'other_pm':
            u.execute("UPDATE parsed_event SET pm='PM-other' WHERE job_id='j1' AND event_type='error'")
        elif variant == 'ambiguous_process':
            u.execute("""INSERT INTO execution SELECT job_id,'duplicate',parent_execution_id,execution_type,
                ordinal,step_no,wafer_run_id,start_event_id,end_event_id,pairing_status,baseline_id,metrics_json
                FROM execution WHERE job_id='j1' AND execution_id='p1'""")
        elif variant == 'missing_end':
            u.execute("UPDATE execution SET end_event_id=NULL,pairing_status='missing_end' WHERE job_id='j1' AND execution_id='p1'")
        else:
            config = json.loads(u.scalar("SELECT config_json FROM analysis_job WHERE job_id='j1'"))
            config['baselines'] = []
            u.execute("UPDATE analysis_job SET config_json=? WHERE job_id='j1'", (encode_json(config),))
    runtime.database.write(change)
    with runtime.database.reader() as unit:
        context = AnalysisRepository(runtime.database).context(unit, 'j1', 'i1', 'explanation', 1000)
    assert context.baseline is None and context.process is None


def test_actual_hierarchy_metadata_reaches_toby(prepared):
    _, runtime, _ = prepared
    with runtime.database.reader() as unit:
        ids = unit.fetchall("SELECT event_id FROM parsed_event WHERE job_id='j1' ORDER BY byte_offset")
        # The API fixture stores its miniature original stream as sequence;
        # hierarchy deliberately ignores sequence duplicates, so mark these
        # input rows as originals before invoking the real hierarchy producer.
        events = [restore_event(event_row(unit, 'j1', row['event_id'])).model_copy(
            update={'log_type': 'submodule'}) for row in ids]
    hierarchy = build_hierarchy([Segment(events, True)])
    process = next(item for item in hierarchy.executions if item.execution_type == 'process')
    assert isinstance(process.metrics['metadata_refs'], dict)
    runtime.database.write(lambda unit: unit.execute(
        "UPDATE execution SET metrics_json=? WHERE job_id='j1' AND execution_id='p1'",
        (encode_json(process.metrics),)))
    result = TobyStorageAdapter(runtime.database).analyze('j1', 'i1', dry_run=True)
    assert result['status'] == 'DRY_RUN'


def test_backend_worker_database_can_be_analyzed_from_a_separate_process(prepared, tmp_path):
    _, runtime, _ = prepared
    output = tmp_path / "toby.json"
    snapshot = tmp_path / "offline-results"
    snapshot.mkdir()
    with sqlite3.connect(runtime.database.path) as source, sqlite3.connect(snapshot / "sherlog.db") as target:
        source.backup(target)
    root = Path(__file__).resolve().parents[2]
    completed = subprocess.run([
        sys.executable, str(root / "scripts/run_toby_backend.py"),
        "--result-directory", str(snapshot),
        "--job-id", "j1", "--incident-id", "i1", "--dry-run", "--output", str(output),
    ], cwd=root, capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stderr
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["status"] == "DRY_RUN"
    assert saved["backend_refs"]["anchor_event_id"]
    assert "private_prompt_audit" not in saved


def test_real_backend_incident_completes_toby_search_with_mock_model(prepared):
    _, runtime, _ = prepared
    requests = []

    class Response:
        def __init__(self, content):
            self.stream = io.BytesIO(json.dumps({
                "model": "test-model", "usage": {"prompt_tokens": 10, "completion_tokens": 10},
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(content)}}],
            }).encode("utf-8"))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.stream.close()

        def read(self, size=-1):
            return self.stream.read(size)

    def respond(request, timeout):
        payload = json.loads(request.data)
        requests.append(payload)
        if len(requests) == 1:
            answer = {"phase": "search", "requests": [{"tool": "get_process_inventory"}],
                      "reason": "Inspect process"}
        else:
            final = json.loads(payload["messages"][1]["content"].split('\n[PREVIOUS ANSWER]')[0])
            event_id = final["anchor"]["id"]
            answer = {"primary_event_id": event_id, "findings": [{
                "event_id": event_id, "evidence_event_ids": [event_id],
                "observation_status": "directly_observed", "incident_relation": "plausible",
                "recovery_status": "unknown", "description": "Stored incident boundary"}],
                "physical_cause_confirmed": False, "limitations": ["No physical cause"],
                "roles": {"first_observed_signal_id": event_id,
                          "abort_observation_event_ids": [], "last_observed_event_id": None,
                          "parallel_context_event_ids": [], "cause_status": "unknown"}}
        return Response(answer)

    with patch("ai.toby.incident_analyzer.urllib.request.urlopen", side_effect=respond):
        result = TobyStorageAdapter(runtime.database).analyze("j1", "i1", base_url="http://localhost/v1",
                                                              model="test-model", rounds=1,
                                                              count_tokens=lambda model, messages: 10)
    assert result["status"] == "VALID_CITATIONS"
    assert len(requests) == len(result["private_prompt_audit"]) == 3  # Includes one repair of the anchor-only answer.
    assert result['answer']['roles']['cause_status']=='unknown'
    assert not result['answer']['cause_candidates']
    assert result["backend_refs"]["valid_for_publication"] is True
    assert result["backend_refs"]["sources"][0]["event_id"] == result["backend_refs"]["anchor_event_id"]
