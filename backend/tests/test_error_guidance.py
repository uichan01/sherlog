"""-569: every error a user can act on says what to do next, and QUERY_BUDGET_EXCEEDED says which limit hit."""
import json

import pytest

from pathlib import Path

from api.catalog_runner import WORKER, timeout_error
from api.errors import ACTIONS, ApiError, error_response
from api.execution_repository import budget_exceeded
from storage.errors import StorageError


def body(error):
    return json.loads(error_response('r1', error).body)['error']


def test_default_action_comes_from_the_code_table():
    assert body(ApiError(503, 'AI_UNAVAILABLE', 'x'))['action'] == ACTIONS['AI_UNAVAILABLE']


def test_raise_site_action_wins_and_unknown_codes_have_none():
    assert body(ApiError(503, 'AI_UNAVAILABLE', 'x', action='직접 안내'))['action'] == '직접 안내'
    assert body(ApiError(403, 'ORIGIN_NOT_ALLOWED', 'x'))['action'] is None


def test_budget_cause_is_size_limit_outside_a_db_timeout():
    with pytest.raises(ApiError) as caught:
        budget_exceeded()
    assert body(caught.value)['details'] == [{'field': 'budget', 'reason': 'size_limit'}]


def test_budget_cause_is_query_timeout_while_translating_a_db_timeout():
    with pytest.raises(ApiError) as caught:
        try:
            raise StorageError('DB_QUERY_TIMEOUT')
        except StorageError:
            budget_exceeded()
    error = body(caught.value)
    assert error['details'] == [{'field': 'budget', 'reason': 'query_timeout'}]
    assert error['action'] == ACTIONS['QUERY_BUDGET_EXCEEDED']


def test_other_storage_errors_are_not_mistaken_for_a_timeout():
    with pytest.raises(ApiError) as caught:
        try:
            raise StorageError('DB_BUSY')
        except StorageError:
            budget_exceeded()
    assert body(caught.value)['details'][0]['reason'] == 'size_limit'


@pytest.mark.parametrize('worker, cause', [
    (WORKER, 'path_timeout'), (Path('module_discovery_worker.py'), 'path_timeout'),
    (Path('profile_probe_worker.py'), 'sample_timeout'), (Path('proposal_sample_worker.py'), 'sample_timeout'),
    (Path('source_worker.py'), 'source_timeout')])
def test_a_runner_timeout_names_the_work_that_ran(worker, cause):
    error = body(timeout_error(worker))
    assert error['details'] == [{'field': 'budget', 'reason': cause}]
    assert error['action']


def test_timeout_table_names_real_workers():
    from api.catalog_runner import TIMEOUTS
    assert all((WORKER.parent / name).is_file() for name in TIMEOUTS)
