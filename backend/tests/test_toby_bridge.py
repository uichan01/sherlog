"""Toby can search stored BE events without reparsing or losing source IDs."""

from api.toby_adapter import TobyStorageAdapter
from test_analyses_api import prepared
from test_profiles_api import running


def test_real_backend_snapshot_enters_toby(prepared):
    _, runtime, _ = prepared
    result = TobyStorageAdapter(runtime.database).analyze("j1", "i1", dry_run=True)
    assert result["status"] == "DRY_RUN"
    assert result["backend_refs"]["process_execution_id"] is not None
    assert result["backend_refs"]["anchor_event_id"]
    assert result["tool_probes"]["process_inventory"]
