"""daily_report.yml's clean job: when it runs, and what its script deletes.

Run: python3 -m unittest discover -s .github/scripts -v
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / "workflows" / "daily_report.yml"

FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$CALLS"
case "$*" in
  *DELETE*) [[ "$*" != *"/$FAIL_ID "* ]] ;;
  *) printf '11\\n22\\n33\\n' ;;
esac
"""


def clean_job() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    return re.search(r"^  clean:\n(.*?)^  alert:\n", text, re.M | re.S).group(1)


class CleanFilesTests(unittest.TestCase):
    def run_script(self, fail_id="none"):
        script = textwrap.dedent(clean_job().split("run: |\n", 1)[1])
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp) / "gh"
            gh.write_text(FAKE_GH, encoding="utf-8")
            gh.chmod(0o755)
            calls = Path(tmp) / "calls"
            env = {
                "PATH": f"{tmp}:{os.environ['PATH']}",
                "CALLS": str(calls),
                "FAIL_ID": fail_id,
                "GITHUB_REPOSITORY": "o/r",
                "GITHUB_RUN_ID": "5",
            }
            # The shell GitHub uses for `run:` on Linux.
            result = subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True, text=True, check=False)
            return result, calls.read_text(encoding="utf-8").splitlines()

    def test_deletes_every_file_of_this_run_only(self):
        result, calls = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("actions/runs/5/artifacts", calls[0])
        deleted = [c for c in calls if "DELETE" in c]
        self.assertEqual([c.split("artifacts/")[1].split()[0] for c in deleted], ["11", "22", "33"])
        self.assertRegex(result.stdout, r"Files: +3, not deleted: 0")

    def test_one_failure_does_not_stop_the_rest(self):
        result, calls = self.run_script(fail_id="22")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sum("DELETE" in c for c in calls), 3)
        self.assertIn("not deleted: 1", result.stdout)

    def test_waits_for_every_job_that_reads_the_files_and_keeps_them_on_failure(self):
        job = clean_job()
        self.assertIn("needs: [gather, run, publish]", job)
        for condition in (
            "needs.run.result == 'success'",
            "needs.publish.result == 'success'",
            "needs.gather.outputs.partial != 'true'",
        ):
            self.assertIn(condition, job)
        self.assertIn("continue-on-error: true", job)


if __name__ == "__main__":
    unittest.main()
