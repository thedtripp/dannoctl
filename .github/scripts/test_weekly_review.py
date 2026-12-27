"""Tests for weekly_review.py and its workflow. No network calls.

Run: python3 -m unittest discover -s .github/scripts -v
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import weekly_review as wr  # noqa: E402

REPO = "owner/private"
WORKFLOW = Path(__file__).resolve().parents[1] / "workflows" / "weekly_review.yml"
BODY = "Intro.\n\n- [ ] **Alpha**: 3\n- [ ] **Beta**: 2\n\nOutro."


class FakeGitHub:
    """Keeps issues in memory, so a second run sees what the first one did."""

    def __init__(self, private=True):
        self.private = private
        self.issues: list[dict] = []
        self.writes: list[tuple[str, str]] = []

    def request(self, method, path, body=None):
        if method == "GET":
            if "/issues?" not in path:
                return {"private": self.private}
            page = int(re.search(r"&page=(\d+)", path)[1])
            opened = [i for i in reversed(self.issues) if i["state"] == "open"]
            return opened[(page - 1) * 100 : page * 100]
        self.writes.append((method, path))
        if method == "POST":
            self.issues.append({"number": len(self.issues) + 1, "state": "open", **body})
            return self.issues[-1]
        issue = self.issues[int(path.rsplit("/", 1)[1]) - 1]
        issue.update(body)
        return issue


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeGitHub()

    def test_updates_the_open_issue_instead_of_opening_another(self):
        self.assertEqual(wr.publish(self.api, REPO, "Week 1", BODY), "Opened an issue. Entries: 2.")
        self.assertEqual(wr.publish(self.api, REPO, "Week 2", BODY), "Updated the open issue. Entries: 2.")
        self.assertEqual([i["title"] for i in self.api.issues], ["Week 2"])

    def test_opens_a_new_issue_once_the_last_one_is_closed(self):
        wr.publish(self.api, REPO, "Week 1", BODY)
        self.api.issues[0]["state"] = "closed"
        wr.publish(self.api, REPO, "Week 2", BODY)
        self.assertEqual([(i["title"], i["state"]) for i in self.api.issues], [("Week 1", "closed"), ("Week 2", "open")])

    def test_finds_the_open_issue_behind_a_full_page_and_a_new_title(self):
        wr.publish(self.api, REPO, "Week 1", BODY)
        self.api.issues[0]["title"] = "Renamed"
        self.api.issues += [
            {"number": n, "state": "open", "title": "Other", "body": None} for n in range(2, 150)
        ]
        self.assertIn("Updated", wr.publish(self.api, REPO, "Week 2", BODY))

    def test_leaves_other_issues_and_pull_requests_alone(self):
        self.api.issues = [
            {"number": 1, "state": "open", "title": "Week 1", "body": "Someone else's"},
            {"number": 2, "state": "open", "title": "PR", "body": wr.MARKER, "pull_request": {}},
        ]
        self.assertIn("Opened", wr.publish(self.api, REPO, "Week 1", BODY))
        self.assertEqual(self.api.writes, [("POST", f"/repos/{REPO}/issues")])

    def test_ticks_survive_an_update(self):
        wr.publish(self.api, REPO, "Week 1", BODY)
        issue = self.api.issues[0]
        # GitHub saves edits made on its site with Windows line ends.
        issue["body"] = issue["body"].replace("[ ]", "[x]").replace("\n", "\r\n")
        wr.publish(self.api, REPO, "Week 2", "Intro.\n\n- [ ] **Gamma**: 9\n- [ ] **Beta**: 4\n\nOutro.")
        self.assertEqual(
            issue["body"],
            f"Intro.\n\n- [ ] **Gamma**: 9\n- [x] **Beta**: 4\n- [x] **Alpha**: 3\n\nOutro.\n\n{wr.MARKER}\n",
        )

    def test_opens_nothing_when_there_is_nothing_to_list(self):
        self.assertIn("Nothing", wr.publish(self.api, REPO, "Week 1", "Nothing new."))
        self.assertEqual(self.api.writes, [])

    def test_refuses_a_public_repo(self):
        with self.assertRaisesRegex(RuntimeError, "isn't private"):
            wr.publish(FakeGitHub(private=False), REPO, "Week 1", BODY)

    def test_dry_run_changes_nothing(self):
        self.assertTrue(wr.publish(self.api, REPO, "Week 1", BODY, dry_run=True).startswith("[dry run"))
        self.assertEqual(self.api.writes, [])

    def test_prints_no_title_and_no_entry(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "list.md"
            path.write_text(f"# Week 1\n\n{BODY}\n", encoding="utf-8")
            with (
                mock.patch.object(wr, "GitHubApi", lambda token: self.api),
                mock.patch.dict(os.environ, {"GH_TOKEN": "t"}),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(out),
            ):
                for _ in range(2):  # opens, then updates
                    self.assertEqual(wr.main([REPO, str(path)]), 0)
        self.assertEqual(self.api.issues[0]["title"], "Week 1")
        for private in ("Week 1", "Alpha", "Beta", "Intro"):
            self.assertNotIn(private, out.getvalue())

    def test_refuses_a_file_without_a_title(self):
        with self.assertRaises(ValueError):
            wr.read_list(BODY)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_off_unless_the_setting_is_on(self):
        jobs = self.text.split("\njobs:\n")[1]
        self.assertEqual(len(re.findall(r"^  \w+:$", jobs, re.M)), 1)
        self.assertIn("\n    if: vars.WEEKLY_REVIEW == 'on'\n", jobs)

    def test_starts_only_on_its_schedule_or_by_hand(self):
        triggers = self.text.split("\non:\n")[1].split("\npermissions:")[0]
        self.assertEqual(re.findall(r"^  (\w+):", triggers, re.M), ["schedule", "workflow_dispatch"])

    def test_the_list_is_never_printed_or_uploaded(self):
        self.assertRegex(self.text, r"keyword_gaps\.py --out \S+ > /dev/null 2>&1 ")
        self.assertNotRegex(self.text, r"upload-artifact|STEP_SUMMARY|\bcat\b|\btee\b")


if __name__ == "__main__":
    unittest.main()
