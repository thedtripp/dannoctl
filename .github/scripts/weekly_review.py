"""Put a list in the one open review issue of a private repo. Used by weekly_review.yml.

    GH_TOKEN=... python3 weekly_review.py OWNER/REPO FILE [--dry-run]

FILE starts with "# <title>"; the rest is the issue's body, with one "- [ ] **entry**" line per entry.

- An open review issue is updated, and entries already ticked there stay ticked. A new issue is opened only when
  none is open and there is something to list.
- It refuses a repo that isn't private.
- This repo's logs are public, so it prints what it did and how many entries, never an entry.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from failure_alert import Api, GitHubApi  # noqa: E402

MARKER = "<!-- weekly-review -->"  # how the open issue is found again, even if its title is edited
ENTRY = re.compile(r"- \[([ xX])\] \*\*(.+?)\*\*")


def read_list(text: str) -> tuple[str, str]:
    """The issue's title and body."""
    first, _, body = text.partition("\n")
    if not first.startswith("# ") or not body.strip():
        raise ValueError("The file doesn't start with a title and a body.")
    return first[2:].strip(), body.strip()


def count_entries(body: str) -> int:
    return sum(bool(ENTRY.match(line)) for line in body.splitlines())


def keep_ticks(new: str, old: str) -> str:
    """*new* with the entries ticked in *old* ticked, adding back a ticked one that is no longer listed."""
    ticked = {m[2]: line for line in old.splitlines() if (m := ENTRY.match(line)) and m[1] != " "}
    lines = new.splitlines()
    end = len(lines)
    for i, line in enumerate(lines):
        if m := ENTRY.match(line):
            end = i + 1
            if ticked.pop(m[2], None):
                lines[i] = line.replace("[ ]", "[x]", 1)
    lines[end:end] = ticked.values()
    return "\n".join(lines)


def open_reviews(api: Api, repo: str) -> list[dict]:
    """Newest first. Lists every open issue, because GitHub's search can miss a recent one."""
    found: list[dict] = []
    page = 1
    while True:
        issues = api.request("GET", f"/repos/{repo}/issues?state=open&per_page=100&page={page}") or []
        found += [i for i in issues if "pull_request" not in i and MARKER in (i.get("body") or "")]
        if len(issues) < 100:
            return found
        page += 1


def publish(api: Api, repo: str, title: str, body: str, *, dry_run: bool = False) -> str:
    """Returns what it did, in words that are safe to print."""
    if (api.request("GET", f"/repos/{repo}") or {}).get("private") is not True:
        raise RuntimeError("The target repo isn't private.")
    reviews = open_reviews(api, repo)
    if reviews:
        body = keep_ticks(body, reviews[0]["body"])
    elif not count_entries(body):
        return "Nothing to list, so no issue was opened."
    count = count_entries(body)
    if not dry_run:
        issue = {"title": title, "body": f"{body}\n\n{MARKER}\n"}
        if reviews:
            api.request("PATCH", f"/repos/{repo}/issues/{reviews[0]['number']}", issue)
        else:
            api.request("POST", f"/repos/{repo}/issues", issue)
    done = "Updated the open issue" if reviews else "Opened an issue"
    return f"{'[dry run, nothing sent] ' if dry_run else ''}{done}. Entries: {count}."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("repo")
    parser.add_argument("file", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="read from GitHub but change nothing")
    args = parser.parse_args(argv)
    title, body = read_list(args.file.read_text(encoding="utf-8"))
    print(publish(GitHubApi(os.environ["GH_TOKEN"]), args.repo, title, body, dry_run=args.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
