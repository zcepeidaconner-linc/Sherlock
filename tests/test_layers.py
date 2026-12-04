"""The layer rules in pyproject.toml hold: a feature's route that imports the
data layer itself breaks a contract (Stage 2 holds domain and data apart)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINT_IMPORTS = Path(sys.executable).with_name("lint-imports")


def lint(project: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(LINT_IMPORTS), "--no-cache"], cwd=project, capture_output=True,
                          text=True, timeout=120, env={"PYTHONPATH": str(project), "PATH": ""})


def copy_of_the_server(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "server", tmp_path / "server", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    return tmp_path


def test_the_server_keeps_every_contract(tmp_path):
    out = lint(copy_of_the_server(tmp_path))
    assert out.returncode == 0, out.stdout + out.stderr


def test_a_route_that_reaches_the_database_itself_breaks_a_contract(tmp_path):
    project = copy_of_the_server(tmp_path)
    # The account router, which every project keeps (notes may be removed).
    router = project / "server" / "api" / "account" / "router.py"
    router.write_text(router.read_text() + "\nfrom server.data import db  # noqa: E402,F401\n")
    out = lint(project)
    assert out.returncode != 0
    assert "a feature's routes reach the database only through its service BROKEN" in out.stdout
