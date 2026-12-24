"""Command line: python -m artcc_charts [--force] [--cycle next]

main(), at the end of this file, runs a build from start to finish:

    1. Read the options, and refuse to write over a folder that is not ours
    2. Stop if the site already has the current FAA cycle
    3. Download the FAA's files and read them
    4. Check the result, and stop if it looks wrong
    5. With --offline, download the chart PDFs
    6. Write the new site beside the old one, then swap them

The functions above it protect the files on disk. While a build runs there can be three
folders: site (the good one), site.new (being written) and site.old (the previous one, for the
moment of the swap). Whatever goes wrong, one complete site is left.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

from . import offline
from .cache_cleanup import prune_chart_copies, prune_old_cycles as clear_old_cycles
from .checks import find_broken_charts, find_problems
from .config import CENTERS, CENTERS_PER_BROKEN_CHART, DEFAULT_CENTER, SINGLE_CENTER_SITES
from .cycle import Cycle
from .fetch import fetch_cycle
from .parse import (PDF_NAME, sort_airports_into_centers, read_airports, read_airspace_classes,
                    read_index, read_overrides)
from .render import write_site

# The repository folder.
ROOT = Path(__file__).resolve().parent.parent
MANIFEST_KEY = "files"
DIR_FD_CLEANUP = os.name != "nt" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") \
    and {os.open, os.unlink, os.rmdir} <= os.supports_dir_fd
ATOMIC_SUMMARY = DIR_FD_CLEANUP and os.rename in os.supports_dir_fd
# Files added by file browsers. Other names still block replacement.
OS_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}


# build.json records the cycle and each center's counts. Once all files are in place,
# mark_site_files adds their names so a later build can protect files added by the user.
def load_previous(out: Path) -> dict | None:
    """Read the summary of the site already in the output folder, if there is a usable one."""
    try:
        summary = json.loads((out / "build.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:  # damaged
        summary = None
    if isinstance(summary, dict) and {"cycle", "centers"} <= summary.keys():
        return summary
    print(f"Note: {out / 'build.json'} is damaged, so this build is not compared with the last one")
    return None


def site_entries(folder: Path) -> set[str]:
    """List all files and folders in a site, including system metadata and empty folders."""
    entries = set()
    pending = [folder]
    while pending:
        for path in pending.pop().iterdir():
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError("a site contains a link or special file")
            name = path.relative_to(folder).as_posix()
            if path.is_dir():
                entries.add(name + "/")
                pending.append(path)
            else:
                entries.add(name)
    return entries


def disposable_entries(entries: set[str]) -> set[str]:
    """Regular browser metadata files may be removed, but are never claimed as site output."""
    return {name for name in entries if not name.endswith("/") and name.rsplit("/", 1)[-1] in OS_FILES}


def mark_site_files(folder: Path, expected: set[str]) -> None:
    """Record only files this build wrote, never a file added while it was running."""
    try:
        actual = site_entries(folder)
    except ValueError as error:
        raise OSError(str(error)) from error
    if disposable_entries(expected) or actual - disposable_entries(actual) != expected:
        raise OSError(f"{folder} changed while the site was being written")
    summary_path = folder / "build.json"

    def with_manifest(summary: dict | None) -> str:
        if not isinstance(summary, dict) or "build.json" not in expected:
            raise OSError(f"{folder} has no finished build summary")
        summary[MANIFEST_KEY] = sorted(expected - {"build.json"})
        return json.dumps(summary, indent=2) + "\n"

    if ATOMIC_SUMMARY:
        root_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        temporary = None
        try:
            try:
                with os.fdopen(os.open("build.json", os.O_RDONLY | os.O_NOFOLLOW,
                                       dir_fd=root_fd), "r", encoding="utf-8") as source:
                    contents = with_manifest(json.load(source))
            except ValueError as error:
                raise OSError(f"{summary_path} changed while the site was being written") from error
            temporary = f".build-{secrets.token_hex(8)}"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(temporary, flags, 0o600, dir_fd=root_fd), "w", encoding="utf-8") as target:
                target.write(contents)
            os.rename(temporary, "build.json", src_dir_fd=root_fd, dst_dir_fd=root_fd)
        finally:
            if temporary:
                try:
                    os.unlink(temporary, dir_fd=root_fd)
                except FileNotFoundError:
                    pass
            os.close(root_fd)
    else:
        if summary_path.is_symlink():
            raise OSError(f"{summary_path} changed while the site was being written")
        try:
            contents = with_manifest(load_previous(folder))
        except ValueError as error:
            raise OSError(f"{summary_path} changed while the site was being written") from error
        fd, temporary = tempfile.mkstemp(prefix=".build-", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as target:
                target.write(contents)
            os.replace(temporary, summary_path)
        finally:
            Path(temporary).unlink(missing_ok=True)


def is_dev_placeholder(folder: Path) -> bool:
    """Recognize the page the publish job writes when its dev preview fails."""
    try:
        entries = site_entries(folder)
        return entries - disposable_entries(entries) == {"index.html"} and (folder / "index.html").read_text(
            encoding="utf-8").strip() == (
                "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment.")
    except (OSError, ValueError):
        return False


def legacy_site_entries(folder: Path, summary: dict | None, entries: set[str]) -> set[str] | None:
    """Recognize files written by older builds, which did not record a manifest."""
    # The publish job also stages only last-build.json as build.json before a new build.
    if entries - disposable_entries(entries) == {"build.json"}:
        return entries if summary is not None else None
    try:
        text = (folder / "data" / "site.js").read_text(encoding="utf-8")
        if not text.startswith("window.SITE="):
            return None
        try:
            site = json.loads(text[len("window.SITE="):].strip().removesuffix(";"))
        except ValueError:
            # An interrupted write may have left this file incomplete, before build.json exists.
            if summary is not None:
                return None
            site = {"centers": CENTERS}
        if not isinstance(site, dict):
            return None
        centers = (summary or {}).get("centers", site.get("centers", {}))
        if not isinstance(centers, dict) or not centers.keys() <= CENTERS.keys():
            return None
        allowed = {"data/", "data/site.js", "data/airports.js", "index.html", "about.html", "preferences.html"}
        if "build.json" in entries:
            allowed.add("build.json")
        allowed.update(path.name for path in (ROOT / "artcc_charts" / "static").iterdir() if path.is_file())
        for center in centers:
            allowed.update((f"{center}.html", f"data/{center}.js"))
        if (summary and "offline" in summary) or "faa" in site:
            allowed.add("charts/")
            for center in centers:
                path = folder / "data" / f"{center}.js"
                if not path.exists():
                    continue  # a build that stopped partway may have no charts yet
                prefix = f"(window.CHARTS=window.CHARTS||{{}}).{center}="
                contents = path.read_text(encoding="utf-8")
                if not contents.startswith(prefix):
                    return None
                airports = json.loads(contents[len(prefix):].strip().removesuffix(";"))
                for airport in airports.values():
                    for chart in airport["charts"]:
                        pdf = chart[2]
                        if not isinstance(pdf, str) or not PDF_NAME.fullmatch(pdf):
                            return None
                        allowed.add(f"charts/{pdf}")
        # Single-center sites and the dev preview are sites in their own right.
        subfolders = [code.lower() for code in SINGLE_CENTER_SITES if code in centers] \
            if len(centers) == len(CENTERS) and "faa" not in site else []
        if "dev/" in entries:
            subfolders.append("dev")
        for name in subfolders:
            sub = folder / name
            if not sub.is_dir() or sub.is_symlink():
                continue
            sub_entries = checked_site_entries(sub)
            if sub_entries is None and name == "dev" and is_dev_placeholder(sub):
                sub_entries = {"index.html"}
            if sub_entries is None:
                return None
            allowed.add(f"{name}/")
            allowed.update(f"{name}/{entry}" for entry in sub_entries)
        return allowed
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def checked_site_entries(folder: Path) -> set[str] | None:
    """A snapshot of validated generated entries, or None if the folder has other files."""
    if folder.is_symlink():
        return None
    if not folder.exists():
        return set()
    if not folder.is_dir():
        return None
    if not any(folder.iterdir()):
        return set()
    try:
        entries = site_entries(folder)
    except (OSError, ValueError):
        return None
    system = disposable_entries(entries)
    if entries == system:
        return entries
    try:
        summary = json.loads((folder / "build.json").read_text(encoding="utf-8"))
        if not isinstance(summary, dict) or not {"cycle", "centers"} <= summary.keys():
            return None
    except (FileNotFoundError, ValueError):
        summary = None  # missing or damaged; site.js can identify an older build
    except OSError:
        return None
    if summary and MANIFEST_KEY in summary:
        listed = summary[MANIFEST_KEY]
        if not isinstance(listed, list) or not all(
                isinstance(name, str) and name and name != "build.json"
                and all(part not in ("", ".", "..") for part in name.rstrip("/").split("/"))
                and "\\" not in name for name in listed):
            return None
        allowed = set(listed) | {"build.json"}
        # Publishing adds the dev preview after the main site's own build is finished.
        dev = folder / "dev"
        if "dev/" in entries and "dev/" not in allowed and dev.is_dir():
            dev_entries = checked_site_entries(dev)
            if dev_entries is None and is_dev_placeholder(dev):
                dev_entries = {"index.html"}
            if dev_entries is not None:
                allowed.add("dev/")
                allowed.update(f"dev/{entry}" for entry in dev_entries)
        return entries if entries <= allowed | system else None
    allowed = legacy_site_entries(folder, summary, entries)
    return entries if allowed is not None and entries <= allowed | system else None


def is_safe_to_replace(folder: Path) -> bool:
    """True if replacing this folder would remove only files written by this script."""
    return checked_site_entries(folder) is not None


def remove_generated(folder: Path, entries: set[str] | None = None) -> None:
    """Remove only validated generated paths; leave a file added later in place."""
    if entries is None:
        entries = checked_site_entries(folder)
    if entries is None:
        raise OSError(f"{folder} contains files this script did not write")
    if not folder.exists():
        return

    root_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW) if DIR_FD_CLEANUP else None

    def plain_parents(name: str) -> None:
        """Check ancestors on systems without descriptor-relative operations."""
        parent = folder
        if parent.is_symlink():
            raise OSError(f"{parent} changed while removing generated files")
        for part in name.rstrip("/").split("/")[:-1]:
            parent /= part
            if parent.is_symlink():
                raise OSError(f"{parent} changed while removing generated files")

    def remove_one(name: str, directory: bool) -> None:
        """Remove one expected entry without following a replaced parent link."""
        parts = name.rstrip("/").split("/")
        if root_fd is None:
            plain_parents(name)
            path = folder / name.rstrip("/")
            if directory:
                path.rmdir()
            else:
                path.unlink()
            return
        parent_fd = os.dup(root_fd)
        try:
            for part in parts[:-1]:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                  dir_fd=parent_fd)
                os.close(parent_fd)
                parent_fd = next_fd
            if directory:
                os.rmdir(parts[-1], dir_fd=parent_fd)
            else:
                os.unlink(parts[-1], dir_fd=parent_fd)
        finally:
            os.close(parent_fd)

    # The list was captured before cleanup. A new file will never become a deletion target.
    try:
        for directory in (False, True):
            names = sorted((name for name in entries if name.endswith("/") == directory),
                           key=lambda name: (name.count("/"), name), reverse=True)
            for name in names:
                try:
                    remove_one(name, directory)
                except FileNotFoundError:
                    pass
    finally:
        if root_fd is not None:
            os.close(root_fd)
    folder.rmdir()


def find_unsafe_folders(out: Path) -> list[Path]:
    """List the folders a build would replace or delete that this script did not write."""
    beside = [out.with_name(out.name + ending) for ending in (".new", ".old")]
    return [folder for folder in (out, *beside) if not is_safe_to_replace(folder)]


def restore_interrupted_swap(out: Path) -> None:
    """Put the old site back if an earlier run stopped between the two renames in replace_site."""
    old = out.with_name(out.name + ".old")
    if not out.exists() and load_previous(old):
        rename(old, out)


def rename(source: Path, target: Path) -> None:
    """Rename a folder, waiting a little in case Windows has a file in it open."""
    # Seconds to wait after each failed try. None marks the last try, which gives up.
    for wait in (0.5, 1, 2, None):
        try:
            source.rename(target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def replace_site(new: Path, out: Path) -> bool:
    """Swap in the new site. Return true if added files kept the old folder from being removed."""
    old = out.with_name(out.name + ".old")
    if checked_site_entries(new) is None:
        raise OSError(f"{new} contains files this script did not write")
    old_entries = checked_site_entries(old)
    out_entries = checked_site_entries(out)
    if old_entries is None or out_entries is None:
        raise OSError("an output folder now contains files this script did not write")
    remove_generated(old, old_entries)
    if out.exists():
        # Only while the site itself is in place, because this could be the last good copy.
        rename(out, old)
        # A file may have arrived in the old site between the last check and its rename.
        if checked_site_entries(old) is None:
            rename(old, out)
            raise OSError(f"{out} changed while the site was being replaced")
    try:
        rename(new, out)
    except OSError:
        restore_interrupted_swap(out)
        raise
    try:
        remove_generated(old, out_entries)
    except OSError:
        # The new site is already in place. Leave a newly added file in the backup.
        return True
    return False


def main() -> int:
    """Build the site if there is a new cycle, and return the exit code: 0 for success, 1 for failure."""
    # ---- 1. Options ----
    # To add one, add it here, use it below as args.name, and describe it in BUILDING.md.
    parser = argparse.ArgumentParser(prog="artcc_charts", description=(
        "Build the charts site for the current FAA cycle. Safe to run every day: "
        "it does nothing if the site is already up to date."))
    parser.add_argument("--cycle", choices=["current", "next"], default="current",
                        help="'next' builds ahead of time, to preview the coming cycle")
    parser.add_argument("--out", type=Path, help="where to write the site (default: site, or offline with --offline)")
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="where to keep FAA files")
    parser.add_argument("--force", action="store_true", help="rebuild even if up to date")
    parser.add_argument("--centers", type=lambda text: text.upper().split(","), help="build only these, for example ZDV or ZDV,ZLC (default: all, or ZDV with --offline)")
    parser.add_argument("--offline", action="store_true",
                        help="also save the charts, to use without a network. One center is 120 to 290 MB")
    parser.add_argument("--every-chart", action="store_true",
                        help="with --offline, download unchanged charts too, for the new dates on them")
    args = parser.parse_args()
    if args.every_chart and not args.offline:
        parser.error("--every-chart only works with --offline")
    # Fill in the defaults that depend on --offline.
    args.centers = args.centers or ([DEFAULT_CENTER] if args.offline else list(CENTERS))
    args.out = args.out or ROOT / ("offline" if args.offline else "site")
    unknown = set(args.centers) - set(CENTERS)
    if unknown:
        parser.error(f"unknown center: {', '.join(sorted(unknown))}")
    args.out = args.out.resolve()
    blocked = find_unsafe_folders(args.out)
    if blocked:
        parser.error(f"{', '.join(map(str, blocked))} holds files that this script did not write, and building "
                     "would delete them. Choose a new or empty folder for --out.")

    # ---- 2. Is there anything to do? ----
    cycle = Cycle.current()
    if args.cycle == "next":
        cycle = cycle.next
    try:
        restore_interrupted_swap(args.out)
    except OSError as error:
        print(f"FAILED: {error}\nClose any open files from {args.out}.old and run this again.", file=sys.stderr)
        return 1
    previous = load_previous(args.out)
    # True if the site in the output folder is what this run would build: the same cycle, the same
    # centers and the same kind, offline or not. --force always counts as different.
    already_built = bool(previous) and previous["cycle"] == cycle.id and not args.force \
        and set(previous["centers"]) == set(args.centers) and ("offline" in previous) == args.offline
    if already_built and not args.offline:  # an offline copy first looks for corrected charts
        print(f"Cycle {cycle.id} is already built. Nothing to do.")
        return 0

    # ---- 3. Download and read the FAA's files ----
    print(f"Building cycle {cycle.id}, effective {cycle.start:%Y-%m-%d %H:%MZ}")
    try:
        files = fetch_cycle(cycle, args.cache)
        # read_airports returns two things, and the * passes them on as two arguments.
        data = sort_airports_into_centers(
            read_index(files["metafile"]),
            *read_airports(files["airports"]),
            read_airspace_classes(files["airspace"]),
            read_overrides(ROOT / "overrides.csv"),
        )
        # Everything is read, and then only the centers asked for are kept.
        data.centers = {c: a for c, a in data.centers.items() if c in args.centers}
    except RuntimeError as error:
        print(f"FAILED: {error}\nThe existing site was left as it is.", file=sys.stderr)
        return 1

    # Things worth knowing that do not stop the build. The GitHub run's log shows them too.
    for code, count in data.unknown_types.items():
        print(f"Note: unknown FAA chart type {code!r} on {count} charts, shown under Other")
    for ident, center in data.unplaced:
        print(f"Note: {ident} left out, no matching center (FAA says {center or 'nothing'})")
    for ident in data.unused_overrides:
        print(f"Note: overrides.csv moves {ident}, but the FAA lists no charts there. Use the FAA identifier, such as DEN")
    print(f"{len(data.excluded)} airports left out because they are not under an ARTCC")

    # ---- 4. Checks ----
    found = find_problems(data, cycle, previous)
    if not found and not args.offline:  # an offline copy downloads them all instead
        broken = [f"chart does not open: {name}" for name in find_broken_charts(data)]
        if len(broken) > len(data.centers) // CENTERS_PER_BROKEN_CHART:
            found = broken
        else:
            for text in broken:
                print(f"Note: {text!r}")  # !r keeps text from the FAA on one line of the log
    if found:
        print("FAILED checks:", *found, sep="\n  ", file=sys.stderr)
        print("The existing site was left as it is.", file=sys.stderr)
        return 1

    # ---- 5. The chart PDFs, only for an offline copy ----
    saved = None
    if args.offline:
        try:
            saved = offline.collect_charts(data, cycle, previous, args.out, args.cache, args.every_chart)
        except RuntimeError as error:
            print(f"FAILED: {error}\nThe existing copy was left as it is. Run this again to carry on.",
                  file=sys.stderr)
            return 1
        for name in saved.missing:
            print(f"Note: {name} is not on the FAA's server, so it was not saved")
        # Same cycle, no new charts and the same list of old and missing ones: leave the folder alone.
        if already_built and not saved.downloaded and saved.summary == previous["offline"]:
            print(f"The offline copy of cycle {cycle.id} is up to date. Nothing to do.")
            return 0

    # ---- 6. Write the new site, then swap it in ----
    new = args.out.with_name(args.out.name + ".new")
    try:
        # Clear away what a run that stopped partway may have left.
        if blocked := find_unsafe_folders(args.out):
            raise OSError(f"{', '.join(map(str, blocked))} now contains files this script did not write")
        remove_generated(new)
        expected = write_site(data, new, saved)
        if saved:
            expected.update(offline.copy_charts_into_site(saved, new))
        mark_site_files(new, expected)
        # A file may have been added to an old site while this build was running.
        if blocked := find_unsafe_folders(args.out):
            raise OSError(f"{', '.join(map(str, blocked))} now contains files this script did not write")
        backup_kept = replace_site(new, args.out)
    except OSError as error:
        print(f"FAILED: {error}\nThe existing copy was kept. If a file or folder in it is open, close it "
              "and run this again.", file=sys.stderr)
        return 1
    if backup_kept:
        print(f"Note: {args.out}.old could not be fully removed and was kept", file=sys.stderr)
    if saved:
        # The charts are in the finished copy now, so the ones in the cache are spare.
        cache_charts = args.cache / cycle.id / offline.FOLDER
        prune_chart_copies(cache_charts, {name for name, source in saved.files.items()
                                          if source.parent == cache_charts})
    # Both, because with "--cycle next" the cycle just built is not the current one.
    clear_old_cycles(args.cache, {cycle.id, Cycle.current().id})

    airports = sum(len(a) for a in data.centers.values())
    charts = sum(len(a.charts) for group in data.centers.values() for a in group)
    print(f"Done: {charts} charts at {airports} airports in {len(data.centers)} centers, in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
