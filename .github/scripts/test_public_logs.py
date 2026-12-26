"""The lint jobs check private repos in a public log, so they name files and rules, not code.

Run: python3 -m unittest discover -s .github/scripts -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / "workflows"


class PublicLogTests(unittest.TestCase):
    def test_lint_steps_do_not_print_code(self):
        checked = 0
        for path in WORKFLOWS_DIR.glob("*.yml"):
            for command in re.findall(r"^\s+run: ((?:black|ruff) .*)$", path.read_text(encoding="utf-8"), re.M):
                with self.subTest(workflow=path.name, command=command):
                    checked += 1
                    self.assertNotIn("--diff", command)
                    if command.startswith("ruff"):
                        self.assertIn("--output-format=concise", command)
        self.assertEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
