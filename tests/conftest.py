import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import util  # noqa: E402


@pytest.fixture
def sysroot(tmp_path, monkeypatch):
    """A fake filesystem root. Call it with {relative_path: content} to create files."""
    monkeypatch.setattr(util, "SYS_ROOT", str(tmp_path))

    def make(files: dict):
        for rel, content in files.items():
            f = tmp_path / rel.lstrip("/")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(str(content))
        return tmp_path
    return make
