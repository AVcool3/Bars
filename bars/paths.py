"""Where the model and report JSON files are, in a checkout or an install.

The API reads two kinds of non-Python files at runtime:

* ``models/grade_v0.json``   - the frozen grade model (bars/live.py)
* ``reports/phase0_results.json`` - Phase 0 results (bars/api/app.py, bars/mcp_server.py)

Both folders live at the repo root, OUTSIDE the ``bars`` package, so a plain
wheel left them out and ``pip install .`` gave a server that could not find
its model. Now ``setup.py`` copies the files listed in ``SHIPPED`` into the
wheel as ``bars/_data/models/...`` and ``bars/_data/reports/...``.

Lookup order for ``model_path(name)`` / ``report_path(name)``:
1. ``bars/_data/<folder>/<name>`` - the copy inside an installed wheel;
2. ``<repo root>/<folder>/<name>`` - the file in a git checkout (or an
   editable install, which never gets a ``_data`` copy).

In a checkout ``bars/_data`` does not exist, so you always read the
committed file; there is no second copy to keep in sync.

To ship another file: add its name to ``SHIPPED`` below and rebuild. Keep
this module stdlib-only - setup.py reads ``SHIPPED`` from it while building,
before any dependency is installed.
"""

from __future__ import annotations

from pathlib import Path

_HERE = Path(__file__).resolve().parent
PACKAGE_DATA = _HERE / "_data"   # filled in by setup.py inside a built wheel
REPO_ROOT = _HERE.parent         # the git checkout (only meaningful there)

# Files copied into the wheel, by repo-root folder. setup.py fails the build
# if one of them is missing, so a typo here cannot ship a broken wheel.
SHIPPED: dict[str, tuple[str, ...]] = {
    "models": ("grade_v0.json", "grade_xv1.json"),
    "reports": ("phase0_results.json",),
}


def _find(folder: str, name: str) -> Path:
    # Only plain file names: "../x" would escape the folder.
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError(f"expected a plain file name, got {name!r}")
    installed = PACKAGE_DATA / folder / name
    return installed if installed.is_file() else REPO_ROOT / folder / name


def model_path(name: str) -> Path:
    """Path of ``models/<name>``, e.g. ``model_path("grade_v0.json")``.

    May not exist (e.g. a model not trained yet); callers check ``.exists()``.
    """
    return _find("models", name)


def report_path(name: str) -> Path:
    """Path of ``reports/<name>``, e.g. ``report_path("phase0_results.json")``."""
    return _find("reports", name)
