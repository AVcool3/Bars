"""Build hook: put the runtime JSON (models/, reports/) inside the wheel.

All project metadata lives in pyproject.toml; this file only exists because
the model and report files sit at the repo root, outside the ``bars``
package, and setuptools' package-data can only ship files inside a package.
We copy the files named in ``bars.paths.SHIPPED`` to ``bars/_data/`` in the
build directory; ``bars.paths.model_path`` / ``report_path`` find them there
after ``pip install``. MANIFEST.in puts the same files in the sdist so a
wheel built from the sdist gets them too.

Editable installs (``pip install -e .``) skip the copy and read the repo
files directly, so there is never a stale second copy.
"""

import runpy
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

HERE = Path(__file__).resolve().parent
# Read SHIPPED without importing the bars package (its dependencies are not
# installed in the isolated build environment).
SHIPPED = runpy.run_path(str(HERE / "bars" / "paths.py"))["SHIPPED"]


class build_py_with_data(build_py):
    def run(self):
        super().run()
        if getattr(self, "editable_mode", False):
            return
        for folder, names in SHIPPED.items():
            dest = Path(self.build_lib) / "bars" / "_data" / folder
            dest.mkdir(parents=True, exist_ok=True)
            for name in names:
                src = HERE / folder / name
                if not src.is_file():
                    raise FileNotFoundError(f"{src} is listed in bars/paths.py SHIPPED but missing")
                self.copy_file(str(src), str(dest / name))


setup(cmdclass={"build_py": build_py_with_data})
