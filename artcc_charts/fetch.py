"""Download FAA files, keeping copies so that a repeat run only asks whether they changed."""

from __future__ import annotations

import gzip
import http.client
import os
import shutil
import time
import urllib.error
import urllib.request
import zipfile
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path

from .config import METAFILE_URL, NASR_URL
from .cycle import Cycle

# How the script names itself to the FAA, and how often it tries a failed download.
HEADERS = {"User-Agent": "artcc-charts/1.0"}
ATTEMPTS = 4


class NotAtFAA(RuntimeError):
    """The FAA has no file at this address."""


def _open(url: str, method: str = "GET", **headers: str):
    """Send a request to the FAA and return the open response."""
    request = urllib.request.Request(url, headers={**HEADERS, **headers}, method=method)
    return urllib.request.urlopen(request, timeout=120)


def _save(response, partial: Path) -> None:
    """Write a response to a file, unzipped, and give the file the date the FAA last changed it."""
    zipped = response.headers.get("Content-Encoding") == "gzip"
    with open(partial, "wb") as out:
        # A download cut short raises EOFError when zipped. Otherwise the size shows it.
        shutil.copyfileobj(gzip.GzipFile(fileobj=response) if zipped else response, out)
    expected = response.headers.get("Content-Length")
    if expected and not zipped and partial.stat().st_size != int(expected):
        raise OSError("incomplete download")
    changed = response.headers.get("Last-Modified")
    if changed:
        moment = parsedate_to_datetime(changed).timestamp()
        os.utime(partial, (moment, moment))


def download(url: str, target: Path, quiet: bool = False, starts_with: bytes = b"") -> Path:
    """Download a file, unless the copy already here is still the FAA's latest."""
    headers = {"Accept-Encoding": "gzip"}  # the chart index is 16 MB, or 0.6 MB zipped
    if target.exists():
        headers["If-Modified-Since"] = formatdate(target.stat().st_mtime, usegmt=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with _open(url, **headers) as response:
                _save(response, partial)
            with open(partial, "rb") as file:
                if file.read(len(starts_with)) != starts_with:
                    raise OSError("not the expected kind of file")
            partial.replace(target)
            if not quiet:
                print(f"Downloaded {url}")
            return target
        except (OSError, EOFError, http.client.HTTPException) as error:
            code = error.code if isinstance(error, urllib.error.HTTPError) else None
            if code == 304:  # not modified
                print(f"No change to {url}")
                return target
            if code in (403, 404):
                raise NotAtFAA(f"could not download {url}: {error}") from error
            if attempt == ATTEMPTS:
                raise RuntimeError(f"could not download {url}: {error}") from error
            time.sleep(5 * attempt)
    raise AssertionError("unreachable")


def check_kind(path: Path) -> None:
    """Delete a file that is not what the FAA should have sent, such as an error page, so a later run gets it again."""
    if path.suffix == ".zip":
        good = zipfile.is_zipfile(path)
    else:
        with open(path, "rb") as file:
            good = b"<digital_tpp" in file.read(1000)
    if not good:
        path.unlink()
        raise RuntimeError(f"the FAA sent something else in place of {path.name}. Run this again later.")


def fetch_cycle(cycle: Cycle, cache: Path) -> dict[str, Path]:
    """Get a cycle's three FAA files and return where each one is."""
    folder = cache / cycle.id
    date = f"{cycle.start:%d_%b_%Y}"
    files = {
        "metafile": download(METAFILE_URL.format(cycle=cycle.id), folder / "metafile.xml"),
        "airports": download(NASR_URL.format(date=date, group="APT"), folder / "apt.zip"),
        "airspace": download(NASR_URL.format(date=date, group="CLS_ARSP"), folder / "cls_arsp.zip"),
    }
    for path in files.values():
        check_kind(path)
    return files


def is_pdf(url: str) -> bool:
    """True if the FAA serves a PDF at this address."""
    try:
        with _open(url, "HEAD") as response:
            return response.status == 200 and "pdf" in response.headers.get("Content-Type", "").lower()
    except (OSError, http.client.HTTPException):
        return False
