#!/usr/bin/env bash
# Builds the dev branch into site/dev, beside the live site that was just built from main.
# If dev does not build, the live site is published without it, unless DEV_REQUIRED is true.
# publish.yml runs this, and sets DEV_REQUIRED when a change to dev started the run. It uses the
# copy of this file on main.
#
# There is no "set -e", because a failure in build() is dealt with at the bottom.
set -uo pipefail

# Puts dev in a folder of its own, tests it, and builds it there. && stops at the first step that fails.
build() {
  git fetch --quiet --depth 1 origin dev &&
    git worktree add --quiet --force --detach dev-copy FETCH_HEAD &&
    cp -a cache dev-copy/cache && # dev gets its own copy of the FAA files
    cd dev-copy &&
    pip install --quiet -r requirements.txt &&
    python -m unittest &&
    python -m artcc_charts --force
}

# The brackets around build keep its cd from changing the folder here.
if (build) && mv dev-copy/site site/dev; then
  echo "Dev copy added"
elif [ "${DEV_REQUIRED:-}" = true ]; then
  echo "::error::The dev branch did not build. The dev copy and the live site were left as they were."
  exit 1
else
  echo "::warning::The dev branch did not build. Publishing the live site without it."
  echo "dev_failed=true" >> "${GITHUB_OUTPUT:-/dev/null}" # so that publish.yml reports it
  # A short page in place of the dev copy, so that its address still says something.
  rm -rf site/dev && mkdir site/dev
  echo "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment." > site/dev/index.html
fi
