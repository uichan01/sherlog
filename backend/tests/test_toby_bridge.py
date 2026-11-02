"""Toby can search stored BE events without reparsing or losing source IDs."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys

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
