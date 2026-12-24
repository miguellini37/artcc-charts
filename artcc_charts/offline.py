"""Save chart PDFs next to the site, so that it works without a network.

Only used with --offline. The live website never runs this. main() calls collect_charts() to get the
PDFs, and copy_charts_into_site() to put them in the new site's charts/ folder.

Most of the code here avoids downloads. A chart that did not change is kept from the old copy:

    find_reusable_charts()    Which saved charts are still good, going by the FAA's "changed" marks
    find_corrected_charts()   Which of those the FAA corrected without a mark, going by file dates

A chart kept from an earlier cycle is still valid, but the dates printed in its margin are
old. build.json and data/site.js list these as "carried", and the viewer tells the visitor.
"""

from __future__ import annotations

import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median

from .config import CHART_BASE, CORRECTION_AFTER_SECONDS, MAX_MISSING_CHARTS, ALWAYS_DOWNLOAD_TYPES
from .cycle import Cycle
from .fetch import Connection, NotAtFAA, download, last_changed
from .parse import SiteData

# The folder for the PDFs, inside the offline copy and inside the cache.
FOLDER = "charts"


@dataclass
class SavedCharts:
    """The PDFs for one offline copy, and what is imperfect about them."""

    files: dict[str, Path]  # PDF name, and where its copy is now
    kept_from_earlier_cycle: list[str]  # kept from an earlier cycle, so the dates printed on them are old
    missing: list[str]  # in the index, but not on the FAA's server
    downloaded: int  # how many are new in this run

    @property
    def summary(self) -> dict:
        """What build.json records, for the next run to compare with."""
        return {"carried": self.kept_from_earlier_cycle, "missing": self.missing}


def find_reusable_charts(data: SiteData, cycle: Cycle, previous: dict | None, old: Path) -> tuple[set[str], set[str]]:
    """Charts in the old copy that are still current, and those of them with old dates."""
    # There is no old copy, or it is a normal site without PDFs.
    if not previous or "offline" not in previous:
        return set(), set()
    have = {path.name for path in (old / FOLDER).glob("*")}
    # Same cycle: everything is good, and the old dates are the ones already recorded.
    if previous["cycle"] == cycle.id:
        return have, have & set(previous["offline"]["carried"])
    # The FAA marks what changed since the cycle before. After a longer gap, that is not enough.
    if Cycle(datetime.fromisoformat(previous["start"])).next == cycle:
        have -= data.changed_pdfs
        have -= {c.pdf for airports in data.centers.values() for a in airports for c in a.charts
                 if c.type in ALWAYS_DOWNLOAD_TYPES}
        return have, have  # all of them now come from an earlier cycle
    return set(), set()  # more than one cycle behind, so start again


def find_corrected_charts(dates: dict[str, float | None], has_old_dates: set[str], folder: Path) -> set[str]:
    """Charts that the FAA corrected after we saved them, going by when it last changed each file.

    dates has the FAA's date for each chart, or None if its server has no such file. has_old_dates is
    the charts we kept from an earlier cycle. folder is where our saved PDFs are.
    """
    known = [date for date in dates.values() if date is not None]
    if not known:
        return set()
    # The FAA posts a whole cycle within an hour, weeks ahead. A file with a later date is a correction.
    posted = median(known)
    found = set()
    for name, date in dates.items():
        if date is None:
            continue
        if name in has_old_dates:  # our file is from an earlier cycle, so its own date says nothing
            corrected = date > posted + CORRECTION_AFTER_SECONDS
        else:  # downloads keep the FAA's date. Some drives round it to 2 seconds.
            corrected = abs(date - (folder / name).stat().st_mtime) > 2
        if corrected:
            found.add(name)
    return found


def collect_charts(data: SiteData, cycle: Cycle, previous: dict | None, old: Path, cache: Path,
                   every_chart: bool) -> SavedCharts:
    """Download the charts that the old copy cannot supply. The old copy is left as it is."""
    # wanted: every chart this copy needs. keep: the ones to take from the old copy.
    # has_old_dates: the ones in keep with an earlier cycle's dates printed on them.
    wanted = {c.pdf for airports in data.centers.values() for a in airports for c in a.charts}
    keep, has_old_dates = find_reusable_charts(data, cycle, previous, old)
    if every_chart:
        keep -= has_old_dates
    keep &= wanted
    base = CHART_BASE.format(cycle=cycle.id)
    folder = cache / cycle.id / FOLDER  # kept if this run fails, so that the next one carries on
    files, missing = {}, []
    # Eight downloads run at once. Each thread sees its own `worker.connection`.
    worker = threading.local()
    connections = []

    def connect() -> None:
        """Give each worker its own connection, for all of its charts."""
        worker.connection = Connection()
        connections.append(worker.connection)

    def ask(url: str) -> float | None:
        """Get the date of one chart on the FAA's server."""
        return last_changed(url, worker.connection)

    def get(name: str) -> Path:
        """Download one chart, unless a run that failed already got the latest one."""
        return download(base + name, folder / name, quiet=True, starts_with=b"%PDF", connection=worker.connection)

    with ThreadPoolExecutor(max_workers=8, initializer=connect) as pool:
        try:
            if keep:
                print(f"Asking the FAA whether it corrected any of {len(keep)} saved charts", flush=True)
                names = sorted(keep)
                dates = dict(zip(names, pool.map(ask, [base + n for n in names])))
                corrected = find_corrected_charts(dates, has_old_dates, old / FOLDER)
                if previous["cycle"] != cycle.id:
                    # Also look for corrections to the cycle we saved, in case the new marks leave them out.
                    before = CHART_BASE.format(cycle=previous["cycle"])
                    dates = dict(zip(names, pool.map(ask, [before + n for n in names])))
                    corrected |= find_corrected_charts(dates, set(previous["offline"]["carried"]), old / FOLDER)
                keep -= corrected
                if corrected:
                    print(f"Corrected: {', '.join(sorted(corrected))}")
            files = {name: old / FOLDER / name for name in keep}
            to_get = sorted(wanted - keep)
            print(f"{len(wanted)} charts: {len(keep)} already here, {len(to_get)} to download")
            # Start all downloads, and handle each as it finishes, in whatever order that is.
            jobs = {pool.submit(get, name): name for name in to_get}
            for done, job in enumerate(as_completed(jobs), 1):
                try:
                    files[jobs[job]] = job.result()
                except NotAtFAA:
                    missing.append(jobs[job])
                    if len(missing) > MAX_MISSING_CHARTS:
                        raise RuntimeError(f"more than {MAX_MISSING_CHARTS} charts are not on the FAA's "
                                           f"server, such as {missing[0]}") from None
                if done % 100 == 0:
                    print(f"  {done} of {len(to_get)}", flush=True)
        except BaseException:
            # Also on Ctrl+C: drop the downloads that have not started, so that the script stops soon.
            pool.shutdown(cancel_futures=True)
            raise
    for connection in connections:
        connection.close()
    return SavedCharts(files, sorted(keep & has_old_dates), sorted(missing), len(to_get) - len(missing))


def copy_charts_into_site(saved: SavedCharts, site: Path) -> set[str]:
    """Put the gathered PDFs into the new site folder and return their relative names."""
    folder = site / FOLDER
    folder.mkdir()
    written = {f"{FOLDER}/"}
    for name, source in saved.files.items():
        try:
            os.link(source, folder / name)  # a second name for the same file, which takes no extra space
        except OSError:  # some drives cannot do that, so make a real copy
            shutil.copy2(source, folder / name)
        written.add(f"{FOLDER}/{name}")
    return written
