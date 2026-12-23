"""Command line: python -m artcc_charts [--force] [--cycle next]"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from . import offline
from .checks import broken_samples, problems
from .config import CENTERS
from .cycle import Cycle
from .fetch import fetch_cycle
from .parse import (combine, read_airports, read_airspace_classes, read_index, read_overrides)
from .render import write_site

# The repository folder.
ROOT = Path(__file__).resolve().parent.parent


def load_previous(out: Path) -> dict | None:
    """Read the summary of the site already in the output folder, if there is one."""
    try:
        return json.loads((out / "build.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def recover(out: Path) -> None:
    """Put the old site back if an earlier run stopped between the two renames in swap_in."""
    old = out.with_name(out.name + ".old")
    if not out.exists() and load_previous(old):
        rename(old, out)


def rename(source: Path, target: Path) -> None:
    """Rename a folder, waiting a little in case Windows has a file in it open."""
    for wait in (0.5, 1, 2, None):
        try:
            source.rename(target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def swap_in(new: Path, out: Path) -> None:
    """Replace the old site only once the new one is complete, and put it back if that fails."""
    old = out.with_name(out.name + ".old")
    if out.exists():
        # Only while the site itself is in place, because this could be the last good copy.
        shutil.rmtree(old, ignore_errors=True)
        rename(out, old)
    try:
        rename(new, out)
    except OSError:
        recover(out)
        raise
    shutil.rmtree(old, ignore_errors=True)


def main() -> int:
    """Build the site if there is a new cycle, and return the exit code: 0 for success, 1 for failure."""
    parser = argparse.ArgumentParser(prog="artcc_charts", description=(
        "Build the charts site for the current FAA cycle. Safe to run every day: "
        "it does nothing if the site is already up to date."))
    parser.add_argument("--cycle", choices=["current", "next"], default="current",
                        help="'next' builds ahead of time, to preview the coming cycle")
    parser.add_argument("--out", type=Path, help="where to write the site (default: site, or offline with --offline)")
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="where to keep FAA files")
    parser.add_argument("--force", action="store_true", help="rebuild even if up to date")
    parser.add_argument("--centers", type=lambda text: text.upper().split(","), help="build only these, for example ZOB,ZDV,ZAN (default: all)")
    parser.add_argument("--offline", action="store_true",
                        help="also save the charts of the chosen --centers, to use without a network")
    parser.add_argument("--every-chart", action="store_true",
                        help="with --offline, download unchanged charts too, for the new dates on them")
    args = parser.parse_args()
    if args.offline and not args.centers:
        parser.error("--offline needs --centers, such as --centers ZDV. One center is 120 to 290 MB.")
    if args.every_chart and not args.offline:
        parser.error("--every-chart only works with --offline")
    args.centers = args.centers or list(CENTERS)
    args.out = args.out or ROOT / ("offline" if args.offline else "site")
    unknown = set(args.centers) - set(CENTERS)
    if unknown:
        parser.error(f"unknown center: {', '.join(sorted(unknown))}")

    cycle = Cycle.current()
    if args.cycle == "next":
        cycle = cycle.next
    try:
        recover(args.out)
    except OSError as error:
        print(f"FAILED: {error}\nClose any open files from {args.out}.old and run this again.", file=sys.stderr)
        return 1
    previous = load_previous(args.out)
    if previous and previous["cycle"] == cycle.id and not args.force \
            and set(previous["centers"]) == set(args.centers) \
            and ("offline" in previous) == args.offline \
            and (not args.offline or offline.is_complete(previous, args.every_chart)):
        print(f"Cycle {cycle.id} is already built. Nothing to do.")
        return 0

    print(f"Building cycle {cycle.id}, effective {cycle.start:%Y-%m-%d %H:%MZ}")
    try:
        files = fetch_cycle(cycle, args.cache)
        data = combine(
            read_index(files["metafile"]),
            *read_airports(files["airports"]),
            read_airspace_classes(files["airspace"]),
            read_overrides(ROOT / "overrides.csv"),
        )
        data.centers = {c: a for c, a in data.centers.items() if c in args.centers}
    except RuntimeError as error:
        print(f"FAILED: {error}\nThe existing site was left as it is.", file=sys.stderr)
        return 1

    for code, count in data.unknown_types.items():
        print(f"Note: unknown FAA chart type {code!r} on {count} charts, shown under Other")
    for ident, center in data.unplaced:
        print(f"Note: {ident} left out, no matching center (FAA says {center or 'nothing'})")
    print(f"{len(data.excluded)} airports left out because they are not under an ARTCC")

    found = problems(data, cycle, previous)
    if not found and not args.offline:  # an offline copy downloads them all instead
        found = [f"chart does not open: {name}" for name in broken_samples(data)]
    if found:
        print("FAILED checks:", *found, sep="\n  ", file=sys.stderr)
        print("The existing site was left as it is.", file=sys.stderr)
        return 1

    saved = None
    if args.offline:
        try:
            saved = offline.gather(data, cycle, previous, args.out, args.cache, args.every_chart)
        except RuntimeError as error:
            print(f"FAILED: {error}\nThe existing copy was left as it is. Run this again to carry on.",
                  file=sys.stderr)
            return 1
        for name in saved.missing:
            print(f"Note: {name} is not on the FAA's server, so it was not saved")

    new = args.out.with_name(args.out.name + ".new")
    try:
        shutil.rmtree(new, ignore_errors=True)
        write_site(data, new, saved)
        if saved:
            offline.place(saved, new)
        swap_in(new, args.out)
    except OSError as error:
        print(f"FAILED: {error}\nThe existing copy was kept. If a file or folder in it is open, close it "
              "and run this again.", file=sys.stderr)
        return 1
    if saved:
        shutil.rmtree(args.cache / cycle.id / offline.FOLDER, ignore_errors=True)
    for folder in args.cache.iterdir():
        if folder.is_dir() and folder.name not in (cycle.id, Cycle.current().id):
            shutil.rmtree(folder)

    airports = sum(len(a) for a in data.centers.values())
    charts = sum(len(a.charts) for group in data.centers.values() for a in group)
    print(f"Done: {charts} charts at {airports} airports in {len(data.centers)} centers, in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
