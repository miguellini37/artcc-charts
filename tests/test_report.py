"""The failure report, .github/report-update.sh, with a stand-in for GitHub's command line tool."""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "report-update.sh"

# A pretend "gh". It writes down what it was asked, and answers "issue list" with the open issue.
FAKE_GH = """#!/usr/bin/env bash
echo "$1 $2 ${3:-}" >> "$CALLS"
if [ "$2" = list ]; then cat "$OPEN_ISSUE"; fi
if [ "$2" = create ]; then echo 7 > "$OPEN_ISSUE"; fi
"""


@unittest.skipUnless(shutil.which("bash"), "needs bash, which GitHub's runners have")
class ReportTest(unittest.TestCase):
    """Which issue commands each outcome of a publish run leads to."""

    def run_script(self, build, deploy, open_issue="", dev_failed="") -> list[str]:
        """Run the script after a pretend publish run, and return the gh commands it made."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            gh = folder / "gh"
            gh.write_text(FAKE_GH)
            gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
            (folder / "open").write_text(open_issue)
            (folder / "calls").write_text("")
            env = {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
                   "CALLS": str(folder / "calls"), "OPEN_ISSUE": str(folder / "open"),
                   "BUILD": build, "DEPLOY": deploy, "DEV_FAILED": dev_failed,
                   "STARTED_BY": "schedule", "RUN_URL": "https://example.com/run", "OWNER": "someone"}
            subprocess.run(["bash", str(SCRIPT)], env=env, check=True, capture_output=True)
            return [line.strip() for line in (folder / "calls").read_text().splitlines()
                    if not line.startswith("issue list")]

    def test_first_failure_opens_an_issue_for_the_owner(self):
        """A failed or timed-out build, or a failed publish, opens one issue and assigns it."""
        for build, deploy in (("failure", "skipped"), ("cancelled", "skipped"), ("success", "failure")):
            with self.subTest(build=build, deploy=deploy):
                self.assertEqual(self.run_script(build, deploy), ["issue create --title", "issue edit 7"])

    def test_repeat_failure_comments_on_the_open_issue(self):
        """A second failure adds to the issue that is already open."""
        self.assertEqual(self.run_script("failure", "skipped", open_issue="7"), ["issue comment 7"])

    def test_success_closes_the_open_issue(self):
        """Publishing again closes the report."""
        self.assertEqual(self.run_script("success", "success", open_issue="7"), ["issue close 7"])

    def test_nothing_to_report(self):
        """A good run with no open issue does nothing, and so does a run that had no new cycle to build."""
        self.assertEqual(self.run_script("success", "success"), [])
        self.assertEqual(self.run_script("success", "skipped"), [])
        # The site is still out of date, so the report stays open.
        self.assertEqual(self.run_script("success", "skipped", open_issue="7"), [])

    def test_missing_dev_copy_is_reported(self):
        """The live site was published without the dev copy, which is reported and not closed."""
        self.assertEqual(self.run_script("success", "success", dev_failed="true"),
                         ["issue create --title", "issue edit 7"])
        self.assertEqual(self.run_script("success", "success", open_issue="7", dev_failed="true"),
                         ["issue comment 7"])


if __name__ == "__main__":
    unittest.main()
