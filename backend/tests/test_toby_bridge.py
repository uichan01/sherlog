"""Toby can search stored BE events without reparsing or losing source IDs."""

from api.toby_adapter import TobyStorageAdapter
from test_analyses_api import prepared
from test_evidence_pipeline import attach_baseline
from test_profiles_api import running


def test_real_backend_snapshot_enters_toby(prepared):
    _, runtime, _ = prepared
    result = TobyStorageAdapter(runtime.database).analyze("j1", "i1", dry_run=True)
    assert result["status"] == "DRY_RUN"
    assert result["backend_refs"]["process_execution_id"] is not None
    assert result["backend_refs"]["anchor_event_id"]
    assert result["tool_probes"]["process_inventory"]


def test_real_backend_applied_baseline_is_used(prepared):
    _, runtime, day = prepared
    attach_baseline(runtime, day)
    result = TobyStorageAdapter(runtime.database).analyze("j1", "i1", dry_run=True)
    assert result["backend_refs"]["baseline_id"] == "b1"
    assert result["initial_context"]["normal_source"] == "b1"
