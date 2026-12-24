"""The sites for one center, such as zdv/."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import render
from artcc_charts.config import CENTERS
from tests import sample
from tests.test_build import load


class SingleSiteTest(unittest.TestCase):
    """The ZDV site that is written along with the full one."""

    def test_zdv_site_beside_the_full_one(self):
        """The full site gets a ZDV site in a folder, with no center menu and no other airports."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            data = load(sample.write(folder))
            data.centers = {center: data.centers[center] for center in ("ZAN", "ZDV", "ZOB")}
            with mock.patch.object(render, "CENTERS", {center: CENTERS[center] for center in data.centers}):
                render.write_site(data, folder / "site")
            menu = 'id="center" aria-label="Center" autocomplete="off" hidden'
            self.assertNotIn(menu, (folder / "site" / "ZDV.html").read_text())
            zdv = folder / "site" / "zdv"
            self.assertEqual([page.name for page in zdv.glob("Z*.html")], ["ZDV.html"])
            self.assertIn(menu, (zdv / "ZDV.html").read_text())
            self.assertIn("ZDV Charts", (zdv / "ZDV.html").read_text())
            self.assertNotIn("CLE", (zdv / "data" / "airports.js").read_text())
            self.assertFalse((zdv / "zdv").exists())


if __name__ == "__main__":
    unittest.main()
