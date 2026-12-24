#!/usr/bin/env bash
# Tells the site's owner when an update fails, by opening an issue on GitHub, which GitHub then
# sends as a notification. The last job of publish.yml runs this after every run. It uses the
# copy of this file on main.
#
#   A run failed            Opens an issue named "The site update failed", assigned to the owner.
#   It fails again          Adds a comment to that issue, so there is never more than one.
#   A later run publishes   Closes the issue with a comment.
#
# publish.yml passes in: BUILD and DEPLOY (how each job ended), DEV_FAILED (true if only the dev
# copy failed), STARTED_BY (schedule, push or workflow_dispatch), RUN_URL (the run's log) and
# OWNER (who to assign). "gh" is GitHub's command line tool, which every GitHub runner has.
# tests/test_report.py tries each case with a stand-in for gh.
set -euo pipefail

TITLE="The site update failed"

# A job that ran out of time ends as "cancelled". A run that a person cancels never gets here.
failed() { [ "$1" = failure ] || [ "$1" = cancelled ]; }

if failed "$BUILD"; then
  problem="The build failed, so the site that is online was left as it was. Its charts may be out of date."
elif failed "$DEPLOY"; then
  problem="The site was built, but publishing it or recording the new cycle failed."
elif [ "${DEV_FAILED:-}" = true ]; then
  problem="The live site was published, but the dev branch does not build, so the dev copy is offline."
else
  problem=""
fi

# Picks our own report out of a list of issues: the right title, and opened by this workflow.
# Anyone may open an issue with the same title, and that one must not be taken for ours.
OURS="[.[] | select(.title == \"$TITLE\" and ((.author.login // \"\") | test(\"^(app/)?github-actions(\\\\[bot\\\\])?$\")))][0].number // empty"

# The number of the issue that is already open, or nothing.
open=$(gh issue list --state open --limit 200 --json number,title,author --jq "$OURS")

if [ -n "$problem" ]; then
  body="$problem

- Started by: $STARTED_BY
- Log: $RUN_URL

MAINTAINING.md lists the usual causes under \"If a build fails\". This issue closes by itself after the next update that works."
  if [ -n "$open" ]; then
    gh issue comment "$open" --body "It failed again. $body"
  else
    gh issue create --title "$TITLE" --body "$body"
    # Assigned people are notified even if they do not watch the repository. Not vital, so a failure here is ignored.
    new=$(gh issue list --state open --limit 200 --json number,title,author --jq "$OURS")
    if [ -n "$new" ]; then gh issue edit "$new" --add-assignee "$OWNER" || true; fi
  fi
elif [ "$DEPLOY" = success ] && [ -n "$open" ]; then
  gh issue close "$open" --comment "The site was published again: $RUN_URL"
fi
