import shutil
from pathlib import Path

import pytest

FIXTURE_APP = Path(__file__).parent / "fixtures" / "library_app"


@pytest.fixture
def app(tmp_path, monkeypatch):
    """A copy of the fixture app as its own project (a .git marks the root),
    with the auto-index cache inside tmp_path."""
    root = tmp_path / "app"
    shutil.copytree(FIXTURE_APP, root)
    (root / ".git").mkdir()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.chdir(root)
    return root
