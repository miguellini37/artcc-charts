"""Save chart PDFs next to the site, so that it works without a network."""

from __future__ import annotations

import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import CHART_BASE, MAX_MISSING_CHARTS, UNMARKED_TYPES
from .cycle import Cycle
from .fetch import Connection, NotAtFAA, download
from .parse import SiteData

FOLDER = "charts"


@dataclass
class SavedCharts:
    """The PDFs for one offline copy, and what is imperfect about them."""

    files: dict[str, Path]  # PDF name, and where its copy is now
    carried: list[str]  # kept from an earlier cycle, so the dates printed on them are old
    missing: list[str]  # in the index, but not on the FAA's server

    @property
    def summary(self) -> dict:
        """What build.json records, for the next run to compare with."""
        return {"carried": self.carried, "missing": self.missing}


def is_complete(previous: dict, every_chart: bool) -> bool:
    """False if running the same cycle again could still improve this copy."""
    saved = previous["offline"]
    return not saved["missing"] and not (every_chart and saved["carried"])


def reusable(data: SiteData, cycle: Cycle, previous: dict | None, old: Path) -> tuple[set[str], set[str]]:
    """Charts in the old copy that are still current, and those of them with old dates."""
    if not previous or "offline" not in previous:
        return set(), set()
    have = {path.name for path in (old / FOLDER).glob("*")}
    if previous["cycle"] == cycle.id:
        return have, have & set(previous["offline"]["carried"])
    # The FAA marks what changed since the cycle before. After a longer gap, that is not enough.
    if Cycle(datetime.fromisoformat(previous["start"])).next == cycle:
        have -= data.changed
        have -= {c.pdf for airports in data.centers.values() for a in airports for c in a.charts
                 if c.type in UNMARKED_TYPES}
        return have, have
    return set(), set()


def gather(data: SiteData, cycle: Cycle, previous: dict | None, old: Path, cache: Path,
           every_chart: bool) -> SavedCharts:
    """Download the charts that the old copy cannot supply. The old copy is left as it is."""
    wanted = {c.pdf for airports in data.centers.values() for a in airports for c in a.charts}
    keep, dated = reusable(data, cycle, previous, old)
    if every_chart:
        keep -= dated
    keep &= wanted
    files = {name: old / FOLDER / name for name in keep}
    to_get = sorted(wanted - keep)
    print(f"{len(wanted)} charts: {len(keep)} already here, {len(to_get)} to download")

    base = CHART_BASE.format(cycle=cycle.id)
    folder = cache / cycle.id / FOLDER  # kept if this run fails, so that the next one carries on
    missing = []
    worker = threading.local()
    connections = []

    def connect() -> None:
        """Give each worker its own connection, for all of its charts."""
        worker.connection = Connection()
        connections.append(worker.connection)

    def get(name: str) -> Path:
        """Download one chart, unless a run that failed already got it."""
        target = folder / name
        if not target.exists():
            download(base + name, target, quiet=True, starts_with=b"%PDF", connection=worker.connection)
        return target

    with ThreadPoolExecutor(max_workers=4, initializer=connect) as pool:
        jobs = {pool.submit(get, name): name for name in to_get}
        try:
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
            pool.shutdown(cancel_futures=True)
            raise
    for connection in connections:
        connection.close()
    return SavedCharts(files, sorted(keep & dated), sorted(missing))


def place(saved: SavedCharts, site: Path) -> None:
    """Put the gathered PDFs into the new site folder."""
    folder = site / FOLDER
    folder.mkdir()
    for name, source in saved.files.items():
        try:
            os.link(source, folder / name)  # takes no extra space
        except OSError:  # some drives cannot
            shutil.copy2(source, folder / name)
