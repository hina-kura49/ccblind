import pytest


@pytest.fixture(autouse=True)
def _no_moved_hint(monkeypatch):
    """Tests check exact output; the 'moved to agent-door' line has its own test."""
    monkeypatch.setenv("CCBLIND_NO_MOVED_HINT", "1")
