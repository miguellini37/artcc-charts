"""The cycle dates, the FAA file reader, the checks and the build command."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli
from artcc_charts import checks, parse
from artcc_charts.cycle import Cycle, parse_faa_date
from tests import sample

UTC = timezone.utc
# The moment the tests pretend it is, during cycle 2612.
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def load(files, overrides=None):
    """Read a set of FAA files the way the build command does."""
    return parse.combine(parse.read_index(files["metafile"]),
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
                         ["apd", "min", "star", "star", "iap", "dp", "dau"])
        self.assertEqual(data.centers["ZDV"][1].charts[0].type, "star")  # the FAA's new STR code
        self.assertEqual([a.airspace for a in data.centers["ZDV"]], ["B", "C", "D", "E"])  # AKO has a tower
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
            self.assertEqual(checks.problems(data, Cycle.at(NOW), None), [])
            found = checks.problems(data, Cycle.at(NOW).next, {"centers": {"ZDV": {"charts": 100}}})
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
                        mock.patch.object(cli, "broken_samples", return_value=list(broken)), \
                        mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                    return cli.main(), fetch.called

            self.assertEqual(run(), (0, True))
            self.assertEqual(sorted(p.name for p in out.glob("Z*.html")), ["ZAN.html", "ZDV.html", "ZOB.html"])
            self.assertEqual(run(), (0, False))
            before = (out / "ZDV.html").read_text()
            self.assertEqual(run("--force", broken=["ZDV DEN"]), (1, True))
            self.assertEqual((out / "ZDV.html").read_text(), before)


if __name__ == "__main__":
    unittest.main()
