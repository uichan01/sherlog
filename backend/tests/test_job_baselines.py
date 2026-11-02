"""Selected references survive the executor boundary; no model is called."""
import asyncio
from functools import partial

import pytest

from api.errors import ApiError
from api.job_baselines import attach_selected_baselines
from api.job_service import JobContext
from api.toby_adapter import TobyStorageAdapter
from test_evidence_pipeline import attach_baseline
from test_toby_bridge import native_fixture_messages, prepared, base_prepared, running  # noqa: F401


def start(runtime):
    def save(unit):
        unit.execute("UPDATE execution SET baseline_id=NULL WHERE job_id='j1'")
        unit.execute("UPDATE analysis_job SET status='analyzing',finished_at=NULL WHERE job_id='j1'")
    runtime.database.write(save)
    return JobContext(runtime.jobs, 'j1', asyncio.Event())


def test_selected_baseline_reaches_native_toby_without_cloning_result_rows(prepared):
    client, runtime, day = prepared
    attach_baseline(runtime, day)
    native_fixture_messages(runtime, 'normal')
    context = start(runtime)
    client.portal.call(partial(attach_selected_baselines, context, page_size=1))
    with runtime.database.reader() as unit:
        assert unit.scalar("SELECT baseline_id FROM execution WHERE job_id='j1' AND execution_id='p1'") == 'b1'
        assert unit.scalar('SELECT count(*) FROM ai_analysis') == 0
    runtime.database.write(lambda u: u.execute("UPDATE analysis_job SET status='completed',finished_at=created_at WHERE job_id='j1'"))
    result = TobyStorageAdapter(runtime.database).analyze('j1', 'i1', dry_run=True)
    assert result['initial_context']['normal_source'] == 'b1'


@pytest.mark.parametrize('variant', ['recipe', 'rules'])
def test_invalid_selected_reference_fails_without_silent_baseline_removal(prepared, variant):
    client, runtime, day = prepared
    attach_baseline(runtime, day, variant=variant)
    context = start(runtime)
    with pytest.raises(ApiError):
        client.portal.call(attach_selected_baselines, context)
    with runtime.database.reader() as unit:
        assert unit.scalar("SELECT baseline_id FROM execution WHERE job_id='j1' AND execution_id='p1'") is None
        assert 'BASELINE_ATTACHMENT_FAILED' in unit.scalar("SELECT error_json FROM analysis_job WHERE job_id='j1'")
