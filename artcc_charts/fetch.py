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
from base64 import b64encode
from contextlib import contextmanager
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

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


class Connection:
    """One connection to one server, kept open between requests. For many small files, that is
    about twice as fast as a new connection each time. Not for sharing between threads."""

    def __init__(self):
        """Wait to connect until the first request."""
        self.http = None

    def _connect(self, url: str) -> http.client.HTTPConnection:
        """Prepare a connection, through a proxy if this computer uses one."""
        site = urlsplit(url)
        kind = http.client.HTTPSConnection if site.scheme == "https" else http.client.HTTPConnection
        proxy = None if urllib.request.proxy_bypass(site.netloc) else urllib.request.getproxies().get(site.scheme)
        if not proxy:
            return kind(site.netloc, timeout=120)
        via = urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        login = f"{unquote(via.username)}:{unquote(via.password or '')}" if via.username else ""
        connection = kind(via.hostname, via.port or 80, timeout=120)
        connection.set_tunnel(site.netloc, headers={
            "Proxy-Authorization": f"Basic {b64encode(login.encode()).decode()}"} if login else {})
        return connection

    def _send(self, url: str, method: str, headers: dict[str, str]) -> http.client.HTTPResponse:
        """Send a request on the open connection, or on a new one if there is none."""
        if self.http is None:
            self.http = self._connect(url)
        site = urlsplit(url)
        self.http.request(method, site.path + (f"?{site.query}" if site.query else ""), headers={**HEADERS, **headers})
        return self.http.getresponse()

    @contextmanager
    def open(self, url: str, method: str = "GET", **headers: str):
        """Give the open response, like _open. After any problem, the next request connects again."""
        try:
            reused = self.http is not None
            try:
                response = self._send(url, method, headers)
            except ConnectionError:
                if not reused:
                    raise
                self.close()  # servers drop idle connections, so that is no failure yet
                response = self._send(url, method, headers)
            if response.status != 200:
                response.read()
                raise urllib.error.HTTPError(url, response.status, response.reason, response.headers, None)
            yield response
            response.read()  # anything left over would get in the way of the next answer
        except urllib.error.HTTPError:
            raise  # an answer like any other, so the connection is still good
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """Hang up, if connected."""
        if self.http:
            self.http.close()
            self.http = None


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


def download(url: str, target: Path, quiet: bool = False, starts_with: bytes = b"",
             connection: Connection | None = None) -> Path:
    """Download a file, unless the copy already here is still the FAA's latest."""
    open_url = connection.open if connection else _open
    headers = {"Accept-Encoding": "gzip"}  # the chart index is 16 MB, or 0.6 MB zipped
    if target.exists():
        headers["If-Modified-Since"] = formatdate(target.stat().st_mtime, usegmt=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with open_url(url, **headers) as response:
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
                if not quiet:
                    print(f"No change to {url}")
                return target
            _wait_or_give_up(url, attempt, error)
    raise AssertionError("unreachable")


def _wait_or_give_up(url: str, attempt: int, error: Exception) -> None:
    """After a failed try, wait before the next one, or raise if there is no point in one."""
    if isinstance(error, urllib.error.HTTPError) and error.code in (403, 404):
        raise NotAtFAA(f"could not download {url}: {error}") from error
    if attempt == ATTEMPTS:
        raise RuntimeError(f"could not download {url}: {error}") from error
    time.sleep(5 * attempt)


def last_changed(url: str, connection: Connection) -> float | None:
    """Ask when the FAA last changed a file, without downloading it. None if it has no such file."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with connection.open(url, "HEAD") as response:
                return parsedate_to_datetime(response.headers["Last-Modified"]).timestamp()
        except (OSError, http.client.HTTPException, TypeError, ValueError) as error:  # the last two: no date
            try:
                _wait_or_give_up(url, attempt, error)
            except NotAtFAA:
                return None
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
