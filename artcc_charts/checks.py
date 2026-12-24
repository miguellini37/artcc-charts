"""Checks a build must pass before it replaces the site that is already up."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from .config import (CHART_BASE, CHECK_WAITS, MAX_CENTER_SHRINK, MAX_UNPLACED_AIRPORTS,
                     MIN_CHARTS_PER_CENTER)
from .cycle import Cycle
from .fetch import is_pdf
from .parse import SiteData


def summarize(data: SiteData) -> dict:
    """Return the cycle and each center's airport and chart counts, as saved in build.json."""
    return {
        "cycle": data.cycle,
        "start": data.start.isoformat(),
        "end": data.end.isoformat(),
        "centers": {
            center: {"airports": len(airports), "charts": sum(len(a.charts) for a in airports)}
            for center, airports in data.centers.items()
        },
    }


def problems(data: SiteData, cycle: Cycle, previous: dict | None) -> list[str]:
    """List the reasons not to publish: wrong cycle, too few charts, or airports without a center."""
    found = []
    if data.cycle != cycle.id or data.start != cycle.start:
        found.append(f"asked for cycle {cycle.id} but the FAA index is cycle {data.cycle}, "
                     f"effective {data.start:%Y-%m-%d}")
    counts = summarize(data)["centers"]
    for center in data.centers:
        now = counts[center]["charts"]
        if now < MIN_CHARTS_PER_CENTER:
            found.append(f"{center} has only {now} charts, expected at least {MIN_CHARTS_PER_CENTER}")
            continue
        before = (previous or {}).get("centers", {}).get(center, {}).get("charts", 0)
        if now < before * (1 - MAX_CENTER_SHRINK):
            found.append(f"{center} dropped from {before} charts to {now}")
    if len(data.unplaced) > MAX_UNPLACED_AIRPORTS:
        names = ", ".join(ident for ident, _ in data.unplaced[:20])
        found.append(f"{len(data.unplaced)} airports have no center: {names}")
    return found


def broken_samples(data: SiteData) -> list[str]:
    """Ask the FAA server for one chart of each type from every center."""
    base = CHART_BASE.format(cycle=data.cycle)
    samples = []
    for center, airports in data.centers.items():
        by_type = {}
        for airport in airports:
            for chart in airport.charts:
                by_type.setdefault(chart.type, (center, airport.ident, chart))
        samples += by_type.values()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for wait in (0, *CHECK_WAITS):  # ask again only about the charts that failed
            if samples:
                time.sleep(wait)
            works = list(pool.map(lambda sample: is_pdf(base + sample[2].pdf), samples))
            samples = [sample for sample, ok in zip(samples, works) if not ok]
    return [f"{center} {ident} {chart.name} ({chart.pdf})" for center, ident, chart in samples]
