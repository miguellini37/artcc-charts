"""Download FAA files, keeping a copy so a repeat run does not download again."""

from __future__ import annotations

import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import METAFILE_URL, NASR_URL
from .cycle import Cycle

HEADERS = {"User-Agent": "artcc-charts/1.0"}
ATTEMPTS = 4


def _open(url: str, method: str = "GET"):
    request = urllib.request.Request(url, headers=HEADERS, method=method)
    return urllib.request.urlopen(request, timeout=120)


def download(url: str, target: Path) -> Path:
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with _open(url) as response, open(partial, "wb") as out:
                shutil.copyfileobj(response, out)
                expected = response.headers.get("Content-Length")
            if expected and partial.stat().st_size != int(expected):
                raise OSError(f"incomplete download of {url}")
            partial.replace(target)
            return target
        except OSError as error:
            missing = isinstance(error, urllib.error.HTTPError) and error.code in (403, 404)
            if missing or attempt == ATTEMPTS:
                raise RuntimeError(f"could not download {url}: {error}") from error
            time.sleep(5 * attempt)
    raise AssertionError("unreachable")


def fetch_cycle(cycle: Cycle, cache: Path) -> dict[str, Path]:
    folder = cache / cycle.id
    date = f"{cycle.start:%d_%b_%Y}"
    return {
        "metafile": download(METAFILE_URL.format(cycle=cycle.id), folder / "metafile.xml"),
        "airports": download(NASR_URL.format(date=date, group="APT"), folder / "apt.zip"),
        "airspace": download(NASR_URL.format(date=date, group="CLS_ARSP"), folder / "cls_arsp.zip"),
    }


def is_pdf(url: str) -> bool:
    """True if the FAA serves a PDF at this address."""
    try:
        with _open(url, "HEAD") as response:
            return response.status == 200 and "pdf" in response.headers.get("Content-Type", "").lower()
    except OSError:
        return False
