"""Every workflow states what its built-in token may do, and only the listed ones may write.

Run: python3 -m unittest discover -s .github/scripts -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / "workflows"

# Add a permission here only when a step uses the built-in token (github.token) for it.
ALLOWED_WRITES = {
    "cleanup_runs.yml": {"actions"},  # deletes old runs
    "daily_report.yml": {"actions"},  # starts review.yml
    "failure_alerts.yml": {"issues"},  # opens and closes this repo's trackers
}


class WorkflowPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.workflows = {p.name: p.read_text(encoding="utf-8") for p in WORKFLOWS_DIR.glob("*.yml")}
        self.assertTrue(self.workflows)

    def test_every_workflow_has_a_top_level_permissions_block(self):
        missing = [name for name, text in self.workflows.items() if not re.search(r"^permissions:", text, re.M)]
        self.assertEqual(missing, [])

    def test_only_listed_workflows_can_write(self):
        for name, text in self.workflows.items():
            with self.subTest(workflow=name):
                writes = set(re.findall(r"^\s+([a-z-]+): write\b", text, re.M))
                self.assertEqual(writes, ALLOWED_WRITES.get(name, set()))
                self.assertNotIn("write-all", text)


if __name__ == "__main__":
    unittest.main()
