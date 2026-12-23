"""Downloads, against a small web server on this machine."""

import contextlib
import gzip
import io
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from artcc_charts import fetch

# The file the server offers, and the dates of its first and second versions.
BODY = b"<charts/>" * 1000
FIRST = "Tue, 03 Nov 2026 16:07:44 GMT"
REVISED = "Wed, 04 Nov 2026 10:00:00 GMT"


class Server(BaseHTTPRequestHandler):
    """A stand-in for the FAA's server that records its answers."""

    def do_GET(self):
        """Send the file, or 304 if the caller already has the latest one. Can cut the file short."""
        site = self.server
        if self.headers.get("If-Modified-Since") == site.changed:
            site.answers.append(304)
            self.send_response(304)
            self.end_headers()
            return
        site.answers.append(200)
        zipped = site.zips and "gzip" in self.headers.get("Accept-Encoding", "")
        body = gzip.compress(site.body) if zipped else site.body
        self.send_response(200)
        self.send_header("Last-Modified", site.changed)
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        else:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        cut = site.cuts.pop() if site.cuts else 0
        self.wfile.write(body[:len(body) - cut])

    def log_message(self, *args):
        """Keep the server's request log out of the test output."""
        pass


class DownloadTest(unittest.TestCase):
    """When files are downloaded, and when they are not."""

    def setUp(self):
        """Start the server and make a temporary folder."""
        self.site = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.site.body, self.site.changed, self.site.zips = BODY, FIRST, True
        self.site.answers, self.site.cuts = [], []
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "2612" / "file"

    def get(self) -> bytes:
        """Download the file from the server and return its contents."""
        url = f"http://127.0.0.1:{self.site.server_port}/file"
        with mock.patch.object(fetch.time, "sleep"), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1"}):
            return fetch.download(url, self.target).read_bytes()

    def test_downloads_again_only_after_a_change(self):
        """A file is downloaded once, then again only when the server has a newer one."""
        self.assertEqual(self.get(), BODY)
        self.assertEqual(self.get(), BODY)
        self.assertEqual(self.site.answers, [200, 304])
        self.site.body, self.site.changed = b"new", REVISED
        self.assertEqual(self.get(), b"new")

    def test_retries_a_download_cut_short(self):
        """An incomplete download is tried again, zipped or not."""
        for zips in (True, False):
            with self.subTest(zips=zips):
                self.site.zips, self.site.cuts = zips, [20]
                self.target.unlink(missing_ok=True)
                self.assertEqual(self.get(), BODY)


if __name__ == "__main__":
    unittest.main()
