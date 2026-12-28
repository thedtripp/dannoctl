"""The files passed between jobs: which jobs get the key, and which files are passed.

Run: python3 -m unittest discover -s .github/scripts -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / "workflows"
KEY = "RUN_FILES_KEY: ${{ secrets.RUN_FILES_KEY }}"


def jobs(name: str) -> dict[str, str]:
    text = (WORKFLOWS / name).read_text(encoding="utf-8").split("\njobs:\n")[1]
    parts = re.split(r"^  ([a-z]+):\n", text, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


class RunFilesTests(unittest.TestCase):
    def test_only_the_steps_that_read_a_file_get_the_key(self):
        readers = {
            "daily_report.yml": {"gather": ["ci-gather"], "run": ["ci-run"], "publish": ["ci-publish-board"]},
            "often.yml": {"finish": ["ci-often-save", "ci-often-show"]},
        }
        for workflow, expected in readers.items():
            found = {}
            for job, text in jobs(workflow).items():
                for step in re.split(r"^      - ", text, flags=re.M):
                    if "RUN_FILES_KEY" in step:
                        self.assertIn(KEY, step)
                        found.setdefault(job, []).append(re.search(r"dispatch\.sh (\S+)", step)[1])
            self.assertEqual(found, expected)

    def test_no_other_workflow_mentions_the_key(self):
        users = {p.name for p in WORKFLOWS.glob("*.yml") if "RUN_FILES_KEY" in p.read_text(encoding="utf-8")}
        self.assertEqual(users, {"daily_report.yml", "often.yml"})

    def test_every_job_knows_the_setting(self):
        for workflow in ("daily_report.yml", "often.yml"):
            top = (WORKFLOWS / workflow).read_text(encoding="utf-8").split("\njobs:\n")[0]
            self.assertIn("  RUN_FILES_ENCRYPTED: ${{ vars.RUN_FILES_ENCRYPTED }}\n", top)
            self.assertIn("  RUN_FILES_CERT: ${{ vars.RUN_FILES_CERT }}\n", top)

    def test_only_files_that_can_be_encrypted_are_uploaded(self):
        """A new one has to go through hand_over in the checked-out repo's step script first."""
        uploaded = set()
        for path in WORKFLOWS.glob("*.yml"):
            for step in re.split(r"^      - ", path.read_text(encoding="utf-8"), flags=re.M):
                if "actions/upload-artifact@" in step:
                    uploaded |= {(path.name, file) for file in re.findall(r"repo/[\w./*-]+", step)}
                    self.assertRegex(step, r"path: (\||repo/)")
        self.assertEqual(
            uploaded,
            {
                ("daily_report.yml", "repo/part.json"),
                ("daily_report.yml", "repo/data.json"),
                ("often.yml", "repo/data.json"),
                ("often.yml", "repo/refused.json"),
            },
        )


if __name__ == "__main__":
    unittest.main()
