"""Remove cached FAA files without deleting files added to the cache by someone else."""

from __future__ import annotations

import re
from pathlib import Path

from .parse import PDF_NAME, read_index

_CYCLE = re.compile(r"[0-9]{4}")
_CYCLE_FILES = {"metafile.xml", "apt.zip", "cls_arsp.zip"}


def _plain_file(path: Path) -> bool:
    return not path.is_symlink() and path.is_file()


def _plain_dir(path: Path) -> bool:
    return not path.is_symlink() and path.is_dir()


def prune_chart_copies(folder: Path, names: set[str]) -> None:
    """Remove known copied PDFs, leaving any other files in this cache folder."""
    if not _plain_dir(folder):
        return
    for name in names:
        if not PDF_NAME.fullmatch(name):
            continue
        path = folder / name
        try:
            if _plain_file(path):
                path.unlink()
        except OSError:
            pass  # cache cleanup must not turn a finished build into a failure
    try:
        folder.rmdir()  # an added file keeps the folder in place
    except OSError:
        pass


def prune_old_cycles(cache: Path, keep: set[str]) -> None:
    """Remove complete old FAA cache folders only when every entry is recognized."""
    if not _plain_dir(cache):
        return
    try:
        folders = list(cache.iterdir())
    except OSError:
        return
    for folder in folders:
        if not _CYCLE.fullmatch(folder.name) or folder.name in keep or not _plain_dir(folder):
            continue
        index_path = folder / "metafile.xml"
        if not _plain_file(index_path):
            continue
        try:
            index = read_index(index_path)
            if index.cycle != folder.name:
                continue
            pdf_names = {chart.pdf for airport in index.airports.values() for chart in airport.charts}
            top = list(folder.iterdir())
            if any(path.name not in _CYCLE_FILES | {"charts"} or path.is_symlink()
                   or (not path.is_dir() if path.name == "charts" else not path.is_file()) for path in top):
                continue
            charts = folder / "charts"
            chart_files = list(charts.iterdir()) if charts.exists() else []
            if any(path.name not in pdf_names or not _plain_file(path) for path in chart_files):
                continue
            # Only names read from the validated index are unlinked. A file added during this
            # cleanup makes rmdir fail and remains available to its owner.
            for path in chart_files:
                path.unlink()
            if charts.exists():
                charts.rmdir()
            if any(path.name not in _CYCLE_FILES or not _plain_file(path) for path in folder.iterdir()):
                continue
            for name in ("apt.zip", "cls_arsp.zip", "metafile.xml"):
                path = folder / name
                if path.exists():
                    path.unlink()
            folder.rmdir()
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError):
            # A partial, changed or inaccessible cache is left for the next run or manual review.
            continue
