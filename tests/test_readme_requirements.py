"""The README's "System requirements" names the library versions that are locked.

The installers are built and the tests are run with ``requirements-lock.txt``;
the README says which versions those are, so it has to follow the file.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Lock-file name -> the name as the README writes it.
NAMED = {
    "pyside6": "PySide6", "numpy": "numpy", "scipy": "scipy", "pandas": "pandas",
    "pillow": "Pillow", "openpyxl": "openpyxl", "python-pptx": "python-pptx",
}


class ReadmeRequirementsTests(unittest.TestCase):
    def test_readme_names_the_locked_library_versions(self) -> None:
        locked = {}
        for line in (ROOT / "requirements-lock.txt").read_text(encoding="utf-8").splitlines():
            match = re.match(r"^([A-Za-z0-9_.-]+)==([0-9][^\s;#]*)", line.strip())
            if match:
                locked[match.group(1).lower()] = match.group(2)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.split("## System requirements", 1)[1].split("\n## ", 1)[0]
        text = " ".join(section.split())
        for name, shown in NAMED.items():
            self.assertIn(name, locked)
            self.assertIn(f"{shown} {locked[name]}", text)

    def test_readme_names_the_python_version_the_tests_run_on(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        version = re.search(r'python-version:\s*"([0-9.]+)"', workflow).group(1)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.split("## System requirements", 1)[1].split("\n## ", 1)[0]
        self.assertIn(f"Python {version}", section)


if __name__ == "__main__":
    unittest.main()
