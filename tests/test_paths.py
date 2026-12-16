"""bars.paths finds the model/report JSON both in a git checkout and in an
installed wheel.

The API loads models/grade_v0.json and reports/phase0_results.json at
runtime. Those folders sit at the repo root, outside the ``bars`` package,
so a built wheel used to leave them out (outside review). setup.py now copies
them into the wheel as ``bars/_data/{models,reports}/``; bars.paths prefers
that copy and falls back to the repo folders.
"""

import json
import zipfile
from pathlib import Path

import pytest

from bars import paths

REPO = Path(__file__).resolve().parents[1]


def test_checkout_falls_back_to_repo_folders():
    assert paths.model_path("grade_v0.json") == REPO / "models" / "grade_v0.json"
    assert paths.report_path("phase0_results.json") == REPO / "reports" / "phase0_results.json"
    assert isinstance(json.loads(paths.model_path("grade_v0.json").read_text()), dict)


def test_installed_copy_wins(tmp_path, monkeypatch):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "grade_v0.json").write_text("{}")
    monkeypatch.setattr(paths, "PACKAGE_DATA", tmp_path)
    assert paths.model_path("grade_v0.json") == tmp_path / "models" / "grade_v0.json"
    # A file not shipped in the package still falls back to the repo copy.
    assert paths.model_path("grade_xv1.json") == REPO / "models" / "grade_xv1.json"


def test_rejects_paths_outside_the_folder():
    with pytest.raises(ValueError):
        paths.model_path("../reports/phase0_results.json")


def test_every_shipped_file_exists_in_the_repo():
    """setup.py ships exactly paths.SHIPPED; each must exist or the wheel build fails."""
    for folder, names in paths.SHIPPED.items():
        for n in names:
            assert (REPO / folder / n).is_file(), f"{folder}/{n}"
    assert "grade_v0.json" in paths.SHIPPED["models"]
    assert "phase0_results.json" in paths.SHIPPED["reports"]


@pytest.mark.network
def test_wheel_contains_data(tmp_path):
    """Build a wheel and check its contents. Marked network: pip fetches
    setuptools from PyPI into an isolated build env. The source is copied to
    tmp_path first so the build does not leave build/ in the checkout."""
    import shutil
    import subprocess
    import sys
    src = tmp_path / "src"
    ignore = shutil.ignore_patterns("__pycache__", "*.egg-info")
    for d in ("bars", "models", "reports"):
        shutil.copytree(REPO / d, src / d, ignore=ignore)
    for f in ("pyproject.toml", "setup.py", "MANIFEST.in", "README.md"):
        if (REPO / f).exists():
            shutil.copy(REPO / f, src / f)
    r = subprocess.run([sys.executable, "-m", "pip", "wheel", str(src), "--no-deps", "-q",
                        "-w", str(tmp_path / "dist")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    names = zipfile.ZipFile(next((tmp_path / "dist").glob("*.whl"))).namelist()
    for folder, files in paths.SHIPPED.items():
        for n in files:
            assert f"bars/_data/{folder}/{n}" in names
