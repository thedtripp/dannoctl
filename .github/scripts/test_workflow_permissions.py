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
    "often.yml": {"issues", "actions"},  # its ping and clean jobs, which check out nothing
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
        often = self.workflows["often.yml"].split("\n  check:")[1].split("\n  finish:")[0]
        jobs = {"smoke.yml": self.workflows["smoke.yml"], "often.yml check": often, "daily_report.yml shard": shard}
        for name, job in jobs.items():
            with self.subTest(job=name):
                self.assertEqual(job.count("actions/checkout@"), 1)
                self.assertIn("persist-credentials: false", job)

    def test_only_the_steps_that_use_the_private_repos_get_their_token(self):
        users = {
            "weekly_repair.yml": ["Check", "Publish", "Report failure", "Resolve failure tracker on success"],
            "review.yml": ["Read", "Publish", "Report failure", "Resolve failure tracker on success"],
            "e2e_nightly.yml": ["Setup", "Check"],
            "run_archie.yml": ["Read", "Run", "Report failure", "Resolve failure tracker on success"],
        }
        for workflow, expected in users.items():
            with self.subTest(workflow=workflow):
                text = self.workflows[workflow]
                before, *steps = re.split(r"^      - ", text, flags=re.M)
                image = "        password: ${{ secrets.PRIVATE_REPO_TOKEN }}\n"  # to pull a job's container
                self.assertNotIn("PRIVATE_REPO_TOKEN }}", before.replace(image, ""))
                checkout, *others = [step for step in steps if "PRIVATE_REPO_TOKEN }}" in step]
                self.assertIn("persist-credentials: false", checkout)
                self.assertEqual([re.match(r"name: (.+)", step)[1] for step in others], expected)

    def test_the_publish_job_gives_the_private_token_only_to_its_last_step(self):
        job = self.workflows["daily_report.yml"].split("\n  publish:")[1].split("\n  clean:")[0]
        *steps, last = re.split(r"^      - ", job, flags=re.M)
        private = [step for step in steps if "PRIVATE_REPO_TOKEN }}" in step]
        self.assertEqual(len(private), 2)
        for step in private:
            self.assertIn("actions/checkout@", step)
            self.assertIn("persist-credentials: false", step)
        self.assertIn("ci-publish-push", last)
        self.assertNotIn("RUN_FILES_KEY", last)

    def test_often_gives_the_private_token_only_to_a_clean_machine(self):
        jobs = self.workflows["often.yml"].split("\njobs:")[1]
        check, rest = jobs.split("\n  finish:")
        finish, rest = rest.split("\n  clean:")
        self.assertNotIn("GH_TOKEN: ${{ secrets.", check)
        for words in ("setup", "pip install", "npm", "curl"):
            self.assertNotIn(words, finish.replace("actions/setup-python@", ""))
        self.assertNotIn(": write", check + finish)
        self.assertNotIn("secrets.", rest)
        self.assertNotIn("checkout@", rest)

    def test_a_slow_often_setup_leaves_the_check_its_full_time(self):
        """One that is cut off halfway stops every check for a day."""
        check = self.workflows["often.yml"].split("\n  check:")[1].split("\n  finish:")[0]
        setup = check.split("- name: Setup\n")[1].split("\n      - ")[0]
        fetch = check.split("- name: Check\n")[1].split("\n      - ")[0]
        self.assertNotIn("continue-on-error", setup)  # a failed setup must end the job
        self.assertNotIn(" if:", fetch)
        job, *steps = (int(n) for n in re.findall(r"timeout-minutes: (\d+)", check))
        self.assertEqual(len(steps), 2)
        self.assertLess(sum(steps), job)

    def test_often_keeps_the_step_names_the_checked_out_code_looks_for(self):
        text = self.workflows["often.yml"]
        names = re.findall(r"- name: (.+)", text)
        for name in ("Check", "Save", "Finish"):
            self.assertEqual(names.count(name), 1)
        self.assertLess(names.index("Save"), names.index("Finish"))


if __name__ == "__main__":
    unittest.main()
