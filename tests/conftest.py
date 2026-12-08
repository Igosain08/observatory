import subprocess
from pathlib import Path

import pytest

DEMO_FILES = {
    "CLAUDE.md": "# Notes app\n\n- Test: `python3 -m unittest -q`\n",
    "README.md": "# Notes\n",
    "docs/api.md": "# Notes API\n",
    "notes/__init__.py": "",
    "notes/models.py": "class Note: ...\n",
    "notes/store.py": "class NoteStore: ...\n",
    "notes/api.py": "def make_app(store): ...\n",
    "tests/__init__.py": "",
    "tests/test_store.py": "",
    "tests/test_api.py": "",
}


def git(root: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout


@pytest.fixture
def repo(tmp_path) -> Path:
    """A temporary git repo shaped like the demo app, on branch main, one commit."""
    root = tmp_path / "repo"
    root.mkdir()
    for rel, text in DEMO_FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Notes app")
    return root
