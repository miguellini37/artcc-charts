#!/usr/bin/env bash
# Downloads build.json, the summary of the site that is online: its cycle, and how many airports and
# charts each center has. publish.yml runs this before a build, to see if there is a new cycle and
# to compare the new number of charts with. The site itself is the only record of what is published.
#
#   get-live-summary.sh ADDRESS FILE
#
# If nothing is published at that address yet, it writes no file, and the build then has nothing to
# compare with. For any other answer it stops with an error, so that a site is never replaced
# without the comparison. tests/test_live_summary.py tries each case.
set -euo pipefail

new="$2.new"
trap 'rm -f "$new"' EXIT

# The part after the ? asks for a fresh copy, not one that was kept on the way. GitHub's servers
# keep a file for 10 minutes.
status=$(curl --silent --show-error --location --max-time 30 --retry "${RETRIES:-5}" --retry-connrefused \
  --output "$new" --write-out '%{http_code}' "${1%/}/build.json?at=$(date +%s)")

if [ "$status" = 404 ]; then
  echo "Nothing is published at $1 yet"
elif [ "$status" = 200 ] && jq --exit-status '(.cycle | type) == "string" and (.centers | type) == "object"' "$new" > /dev/null; then
  mv "$new" "$2"
  echo "Cycle $(jq '.cycle' "$2") is online at $1"
else
  echo "::error::Could not read the summary of the site that is online (HTTP status $status)"
  exit 1
fi
