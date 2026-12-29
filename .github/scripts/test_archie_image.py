"""archie's tests render PDFs in the image that real runs use, and may not skip those tests.

Run: python3 -m unittest discover -s .github/scripts -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / "workflows"


def _images(name: str) -> list[str]:
    return re.findall(r"^ +image: (\S+)$", (WORKFLOWS_DIR / name).read_text(encoding="utf-8"), re.M)


class ArchieImageTests(unittest.TestCase):
    def test_tests_use_the_image_of_real_runs(self):
        self.assertEqual(len(_images("run_archie.yml")), 1)
        self.assertEqual(_images("archie_tests.yml"), _images("run_archie.yml"))

    def test_a_skipped_pdf_test_fails(self):
        text = (WORKFLOWS_DIR / "archie_tests.yml").read_text(encoding="utf-8")
        self.assertRegex(text, r'(?m)^ +ARCHIE_REQUIRE_PDF: "1"$')

    def test_nothing_runs_here_while_it_runs_elsewhere(self):
        text = (WORKFLOWS_DIR / "run_archie.yml").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^  archie:\n(    #.*\n)*    if: vars\.ARCHIE_VIA != 'plan'$")
        text = (WORKFLOWS_DIR / "weekly_check.yml").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^  check:\n(    #.*\n)*    if: vars\.WEEKLY_CHECK_VIA != 'plan'$")


if __name__ == "__main__":
    unittest.main()
