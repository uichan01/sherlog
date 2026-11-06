"""tests/slow_tests.txt에 적힌 오래 걸리는 테스트에 slow 표시를 붙인다 → MR의 기본 pytest에서 빠지고 backend-slow가 돌린다 (-350)."""

from pathlib import Path

import pytest

SLOW = {line.strip() for line in Path(__file__).with_name('slow_tests.txt').read_text(encoding='utf-8').splitlines()
        if line.strip() and not line.startswith('#')}


@pytest.hookimpl(tryfirst=True)  # pytest.ini의 -m "not slow"가 거르기 전에 붙여야 한다
def pytest_collection_modifyitems(items):
    for item in items:
        if item.nodeid in SLOW:
            item.add_marker(pytest.mark.slow)
