"""The cycle dates, the FAA file reader, the checks and the build command."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli
from artcc_charts import checks, fetch, parse
from artcc_charts.cycle import Cycle, parse_faa_date
from tests import sample

UTC = timezone.utc
# The moment the tests pretend it is, during cycle 2612.
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def load(files, overrides=None):
    """Read a set of FAA files the way the build command does."""
    return parse.sort_airports_into_centers(parse.read_index(files["metafile"]),
                         *parse.read_airports(files["airports"]),
                         parse.read_airspace_classes(files["airspace"]), overrides or {})


class CycleTest(unittest.TestCase):
    """Cycle names and dates."""

    def test_known_cycles(self):
        """Dates map to the right cycle, including the minute one takes over."""
        for moment, expected in [
            (datetime(2026, 11, 26, 9, 0, tzinfo=UTC), "2611"),
            (datetime(2026, 11, 26, 9, 1, tzinfo=UTC), "2612"),
            (datetime(2026, 12, 24, 9, 1, tzinfo=UTC), "2613"),
            (datetime(2027, 1, 21, 9, 1, tzinfo=UTC), "2701"),
            (datetime(2024, 9, 5, 12, 0, tzinfo=UTC), "2409"),
        ]:
            self.assertEqual(Cycle.at(moment).id, expected)

    def test_bad_date(self):
        """A date in an unknown format is refused."""
        with self.assertRaises(ValueError):
            parse_faa_date("Nov 26, 2026")


class ParseTest(unittest.TestCase):
    """Reading the FAA files, and the checks on the result."""

    def setUp(self):
        """Make a temporary folder for the made-up files."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_centers_order_and_charts(self):
        """Airports and charts land in the right center, order, type and airspace class."""
        data = load(sample.write(self.folder))
        self.assertEqual([a.ident for a in data.centers["ZDV"]], ["DEN", "COS", "AKO", "9V5"])
        self.assertEqual([c.type for c in data.centers["ZDV"][0].charts],
                         ["iap", "star", "star", "dp", "apd", "dau", "min"])
        self.assertEqual(data.centers["ZDV"][1].charts[0].type, "star")  # the FAA's new STR code
        self.assertEqual([a.airspace_class for a in data.centers["ZDV"]], ["B", "C", "D", "E"])  # AKO has a tower
        self.assertEqual(data.excluded, [("HNL", "ZHN")])
        self.assertEqual(data.unplaced, [("NWR", "")])
        self.assertEqual(data.unknown_types["XYZ"], 1)

    def test_override_and_capital_cycle(self):
        """Overrides move an airport, and a capitalized 'Cycle' attribute still works."""
        data = load(sample.write(self.folder, cycle_name="Cycle"), {"AKO": "ZOB"})
        self.assertIn("AKO", [a.ident for a in data.centers["ZOB"]])

    def test_self_closing_tags(self):
        """Empty tags written the short way are read like any others."""
        files = sample.write(self.folder, index_edit=lambda t: t.replace("<useraction></useraction>", "<useraction/>"))
        self.assertEqual(len(load(files).centers["ZDV"]), 4)

    def test_missing_column_is_clear(self):
        """A column the FAA has removed is named in the error."""
        files = sample.write(self.folder)
        with self.assertRaisesRegex(RuntimeError, "RESP_ARTCC_ID"):
            parse.read_csv(files["airspace"], "CLS_ARSP.csv", ["RESP_ARTCC_ID"])

    def test_checks_catch_shrinking_and_wrong_cycle(self):
        """The checks pass good data, and report lost charts and the wrong cycle."""
        data = load(sample.write(self.folder))
        data.centers = {"ZDV": data.centers["ZDV"]}
        with mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
            self.assertEqual(checks.find_problems(data, Cycle.at(NOW), None), [])
            found = checks.find_problems(data, Cycle.at(NOW).next, {"centers": {"ZDV": {"charts": 100}}})
        self.assertEqual(len(found), 2)


class CommandTest(unittest.TestCase):
    """The build command from start to finish."""

    def test_build_then_skip_then_keep_old_site_on_failure(self):
        """A repeat run does nothing, and a failed build leaves the old site alone."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            files = sample.write(folder / "cache" / "2612")
            out = folder / "site"

            def run(*extra, fetched=files, broken=()):
                """Run the command with made-up files, and return its exit code and whether it asked for FAA files."""
                argv = ["x", "--out", str(out), "--cache", str(folder / "cache"), "--centers", "ZOB,ZDV,ZAN", *extra]
                with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                        mock.patch.object(cli, "fetch_cycle", return_value=fetched) as fetch, \
                        mock.patch.object(cli, "find_broken_charts", return_value=list(broken)), \
                        mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                    return cli.main(), fetch.called

            self.assertEqual(run(), (0, True))
            self.assertEqual(sorted(p.name for p in out.glob("Z*.html")), ["ZAN.html", "ZDV.html", "ZOB.html"])
            self.assertEqual(run(), (0, False))
            before = (out / "ZDV.html").read_text()
            self.assertEqual(run("--force", broken=["ZDV DEN"]), (1, True))
            self.assertEqual((out / "ZDV.html").read_text(), before)

    def test_refuses_a_folder_with_other_files(self):
        """A folder this script did not write is left alone, and so are the ones beside it that a build uses."""
        with tempfile.TemporaryDirectory() as name:
            for used in ("mine", "mine.new", "mine.old"):
                with self.subTest(used=used):
                    folder = Path(name) / used
                    folder.mkdir()
                    (folder / "taxes.txt").write_text("keep")
                    argv = ["x", "--out", str(Path(name) / "mine")]
                    with mock.patch("sys.argv", argv), mock.patch.object(cli, "fetch_cycle") as fetched, \
                            mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                        cli.main()
                    self.assertFalse(fetched.called)
                    self.assertTrue((folder / "taxes.txt").exists())
                    (folder / "taxes.txt").unlink()

    def test_knows_its_own_folders(self):
        """Missing, empty, finished and half-written sites can be replaced. Other build.json files do not count."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "site"
            self.assertTrue(cli.is_safe_to_replace(folder))
            folder.mkdir()
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "build.json").write_text('{"scripts": {}}')
            self.assertFalse(cli.is_safe_to_replace(folder))
            (folder / "build.json").write_text('{"cycle": "2612", "centers": {}, "offline": {}}')
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "build.json").unlink()
            (folder / "data").mkdir()
            (folder / "data" / "site.js").write_text("window.SITE={};")
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "data" / "site.js").write_text("window.SITE={")  # stopped during the write
            self.assertTrue(cli.is_safe_to_replace(folder))

    def test_added_files_in_generated_folders_are_not_deleted(self):
        """A site marker does not make later files in site, site.new or site.old disposable."""
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "site"
            for used in (out, out.with_name("site.new"), out.with_name("site.old")):
                with self.subTest(folder=used.name):
                    (used / "data").mkdir(parents=True)
                    (used / "build.json").write_text('{"cycle": "2612", "centers": {}}')
                    (used / "data" / "site.js").write_text('window.SITE={"centers":{}};')
                    self.assertTrue(cli.is_safe_to_replace(used))  # an older build with no manifest
                    (used / "personal.txt").write_text("keep")
                    self.assertFalse(cli.is_safe_to_replace(used))
                    self.assertIn(used, cli.find_unsafe_folders(out))
                    with mock.patch("sys.argv", ["x", "--out", str(out)]), \
                            mock.patch.object(cli, "fetch_cycle") as fetched, \
                            mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                        cli.main()
                    self.assertFalse(fetched.called)
                    self.assertEqual((used / "personal.txt").read_text(), "keep")
                    (used / "personal.txt").unlink()
                    cli.mark_site_files(used)
                    self.assertTrue(cli.is_safe_to_replace(used))
                    (used / "data" / "personal.txt").write_text("keep")
                    self.assertFalse(cli.is_safe_to_replace(used))
                    (used / "data" / "personal.txt").unlink()
                    self.assertTrue(cli.is_safe_to_replace(used))

    def test_older_offline_copy_accepts_only_its_listed_charts(self):
        """An existing offline copy can update, but not delete a file added to charts."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "offline"
            (folder / "data").mkdir(parents=True)
            (folder / "charts").mkdir()
            (folder / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}},"offline":{}}')
            (folder / "data" / "site.js").write_text('window.SITE={"centers":{"ZDV":"Denver"},"faa":"https://aeronav.faa.gov/"};')
            (folder / "data" / "ZDV.js").write_text(
                '(window.CHARTS=window.CHARTS||{}).ZDV={"DEN":{"charts":[["iap","ILS","A.PDF"]]}};')
            (folder / "charts" / "A.PDF").write_bytes(b"%PDF")
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "charts" / "personal.pdf").write_text("keep")
            self.assertFalse(cli.is_safe_to_replace(folder))

    def test_generated_subsites_are_checked_too(self):
        """An older single-center site and a later dev preview remain replaceable without losing added files."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "site"
            (folder / "data").mkdir(parents=True)
            centers = {code: {} for code in cli.CENTERS}
            (folder / "build.json").write_text(json.dumps({"cycle": "2612", "centers": centers}))
            (folder / "data" / "site.js").write_text('window.SITE={"centers":{}};')
            sub = folder / "zdv"
            (sub / "data").mkdir(parents=True)
            (sub / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}}}')
            (sub / "data" / "site.js").write_text('window.SITE={"centers":{"ZDV":"Denver"}};')
            self.assertTrue(cli.is_safe_to_replace(folder))
            cli.mark_site_files(folder)
            dev = folder / "dev"
            dev.mkdir()
            (dev / "index.html").write_text(
                "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment.\n")
            self.assertTrue(cli.is_safe_to_replace(folder))
            (dev / "personal.txt").write_text("keep")
            self.assertFalse(cli.is_safe_to_replace(folder))

    def test_clears_only_old_cycles_from_the_cache(self):
        """Old FAA files are deleted, and other folders are kept, even one named like a cycle."""
        with tempfile.TemporaryDirectory() as name:
            cache = Path(name)
            for cycle in ("2611", "2612"):
                sample.write(cache / cycle)
            for other in ("photos", "2019"):
                (cache / other).mkdir()
            cli.clear_old_cycles(cache, {"2612"})
            self.assertEqual(sorted(p.name for p in cache.iterdir()), ["2019", "2612", "photos"])


class SampleTest(unittest.TestCase):
    """Asking the FAA whether sample charts open."""

    def test_asks_again_only_about_failures(self):
        """A chart that fails once passes on the second try, and one that keeps failing is reported."""
        with tempfile.TemporaryDirectory() as name:
            data = load(sample.write(Path(name)))
        asked = []

        def answer(url):
            """Fail one chart the first time, and another every time."""
            asked.append(url)
            return not (url.endswith("CLEAD.PDF") or url.endswith("DBRRY.PDF") and asked.count(url) == 1
                        or url.endswith("09077AD.PDF") and asked.count(url) == 1)

        with mock.patch.object(checks, "is_pdf", side_effect=answer), mock.patch.object(checks.time, "sleep"):
            found = checks.find_broken_charts(data)
        self.assertEqual(found, ["ZOB CLE AIRPORT DIAGRAM (CLEAD.PDF)"])
        self.assertEqual(len([url for url in asked if url.endswith("09077AD.PDF")]), 2)
        self.assertEqual(len([url for url in asked if url.endswith("ANCAD.PDF")]), 1)


class FetchTest(unittest.TestCase):
    """What happens to FAA files of the wrong kind."""

    def test_error_page_is_not_kept(self):
        """An error page in place of any FAA file is deleted and reported. Good files are accepted."""
        for wrong in (None, "metafile", "airports", "airspace"):
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as name:
                files = sample.write(Path(name) / "2612")
                if wrong:
                    files[wrong].write_text("<html>Down for maintenance</html>")
                with mock.patch.object(fetch, "download", side_effect=lambda url, target: target):
                    if not wrong:
                        self.assertEqual(fetch.fetch_cycle(Cycle.at(NOW), Path(name)), files)
                        continue
                    with self.assertRaisesRegex(RuntimeError, files[wrong].name):
                        fetch.fetch_cycle(Cycle.at(NOW), Path(name))
                self.assertFalse(files[wrong].exists())


if __name__ == "__main__":
    unittest.main()
