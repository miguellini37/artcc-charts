"""Command line: python -m artcc_charts [--force] [--cycle next]"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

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


def is_ours(folder: Path) -> bool:
    """True if a folder can be replaced: it is missing, empty, or holds a site this script wrote."""
    if not folder.exists():
        return True
    if not folder.is_dir():
        return False
    if not any(folder.iterdir()):
        return True
    try:
        summary = json.loads((folder / "build.json").read_text(encoding="utf-8"))
        return isinstance(summary, dict) and {"cycle", "centers"} <= summary.keys()
    except (OSError, ValueError):
        pass
    # A build that stopped partway has no build.json yet.
    try:
        return (folder / "data" / "site.js").read_text(encoding="utf-8").startswith("window.SITE=")
    except (OSError, ValueError):
        return False


def not_ours(out: Path) -> list[Path]:
    """List the folders a build would replace or delete that this script did not write."""
    beside = [out.with_name(out.name + ending) for ending in (".new", ".old")]
    return [folder for folder in (out, *beside) if not is_ours(folder)]


def clear_old_cycles(cache: Path, keep: set[str]) -> None:
    """Delete the FAA files of other cycles, and leave anything else in the cache folder alone."""
    for folder in cache.iterdir():
        if re.fullmatch(r"\d{4}", folder.name) and folder.name not in keep and (folder / "metafile.xml").is_file():
            shutil.rmtree(folder)


def swap_in(new: Path, out: Path) -> None:
    """Replace the old site only once the new one is complete."""
    old = out.with_name(out.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if out.exists():
        out.rename(old)
    new.rename(out)
    shutil.rmtree(old, ignore_errors=True)


def main() -> int:
    """Build the site if there is a new cycle, and return the exit code: 0 for success, 1 for failure."""
    parser = argparse.ArgumentParser(prog="artcc_charts", description=(
        "Build the charts site for the current FAA cycle. Safe to run every day: "
        "it does nothing if the site is already up to date."))
    parser.add_argument("--cycle", choices=["current", "next"], default="current",
                        help="'next' builds ahead of time, to preview the coming cycle")
    parser.add_argument("--out", type=Path, default=ROOT / "site", help="where to write the site")
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="where to keep FAA files")
    parser.add_argument("--force", action="store_true", help="rebuild even if up to date")
    parser.add_argument("--centers", type=lambda text: text.upper().split(","), default=list(CENTERS),
                        help="build only these, for example ZOB,ZDV,ZAN (default: all)")
    args = parser.parse_args()
    unknown = set(args.centers) - set(CENTERS)
    if unknown:
        parser.error(f"unknown center: {', '.join(sorted(unknown))}")
    args.out = args.out.resolve()
    blocked = not_ours(args.out)
    if blocked:
        parser.error(f"{', '.join(map(str, blocked))} holds files that this script did not write, and building "
                     "would delete them. Choose a new or empty folder for --out.")

    cycle = Cycle.current()
    if args.cycle == "next":
        cycle = cycle.next
    previous = load_previous(args.out)
    if previous and previous["cycle"] == cycle.id and not args.force \
            and set(previous["centers"]) == set(args.centers):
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
    if not found:
        found = [f"chart does not open: {name}" for name in broken_samples(data)]
    if found:
        print("FAILED checks:", *found, sep="\n  ", file=sys.stderr)
        print("The existing site was left as it is.", file=sys.stderr)
        return 1

    new = args.out.with_name(args.out.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    write_site(data, new)
    swap_in(new, args.out)
    clear_old_cycles(args.cache, {cycle.id, Cycle.current().id})

    airports = sum(len(a) for a in data.centers.values())
    charts = sum(len(a.charts) for group in data.centers.values() for a in group)
    print(f"Done: {charts} charts at {airports} airports in {len(data.centers)} centers, in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
