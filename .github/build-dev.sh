#!/usr/bin/env bash
# Builds the dev branch into site/dev, beside the live site that was just built from main.
# If dev does not build, the live site is published without it, unless DEV_REQUIRED is true.
set -uo pipefail

build() {
  git fetch --quiet --depth 1 origin dev &&
    git worktree add --quiet --force --detach dev-copy FETCH_HEAD &&
    cp -a cache dev-copy/cache && # dev gets its own copy of the FAA files
    cd dev-copy &&
    pip install --quiet -r requirements.txt &&
    python -m unittest &&
    python -m artcc_charts --force
}

if (build) && mv dev-copy/site site/dev; then
  echo "Dev copy added"
elif [ "${DEV_REQUIRED:-}" = true ]; then
  echo "::error::The dev branch did not build. The dev copy and the live site were left as they were."
  exit 1
else
  echo "::warning::The dev branch did not build. Publishing the live site without it."
  rm -rf site/dev && mkdir site/dev
  echo "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment." > site/dev/index.html
fi
