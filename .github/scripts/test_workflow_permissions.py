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
    "often.yml": {"issues"},  # its ping job, which checks out nothing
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

    def test_jobs_that_only_open_outside_sites_do_not_keep_the_private_token(self):
        shard = self.workflows["daily_report.yml"].split("\n  shard:")[1].split("\n  gather:")[0]
        jobs = {name: self.workflows[name] for name in ("smoke.yml", "often.yml")} | {"daily_report.yml shard": shard}
        for name, job in jobs.items():
            with self.subTest(job=name):
                self.assertEqual(job.count("actions/checkout@"), 1)
                self.assertIn("persist-credentials: false", job)

    def test_often_opens_outside_sites_without_a_token_that_can_write(self):
        check, ping = self.workflows["often.yml"].split("\n  ping:")
        steps = check.split("      - name: ")
        self.assertEqual([s.splitlines()[0] for s in steps if "GH_TOKEN: ${{ secrets." in s], ["Finish"])
        self.assertTrue(steps[-1].startswith("Finish"))
        self.assertNotIn(": write", check.split("\njobs:")[1])
        self.assertNotIn("secrets.", ping)


if __name__ == "__main__":
    unittest.main()
