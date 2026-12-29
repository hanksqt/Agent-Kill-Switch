"""Every test gets the marker of its folder, so `-m local` selects tests/local and nothing else.

Copied from Agent-Border-Router tests/conftest.py, commit 1e014c5. Changed: only the markers are
left.
"""

from pathlib import Path

import pytest

TESTS = Path(__file__).parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        item.add_marker(item.path.relative_to(TESTS).parts[0])
