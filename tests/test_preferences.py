"""The Preferences page and the scripts that use its settings."""

import re
import unittest

from artcc_charts import render

STATIC = render.HERE / "static"


class ApproachKindsTest(unittest.TestCase):
    """The kinds of approach are written in three files, which must agree."""

    def test_page_lists_the_kinds_in_app_js(self):
        """The Preferences page has a checkbox for each switch that app.js can show, in the same order."""
        order = re.search(r"KIND_ORDER = \[(.*?)\]", (STATIC / "app.js").read_text()).group(1)
        page = (render.HERE / "templates" / "preferences.html").read_text()
        loop = re.search(r"for kind, words in \[(.*?)\] %}", page, re.DOTALL).group(1)
        self.assertEqual(re.findall(r'\("(\w+)",', loop), re.findall(r'"(\w+)"', order))

    def test_same_default_in_both_scripts(self):
        """Both scripts start with the same kinds switched on."""
        defaults = {re.search(r"DEFAULT_APPROACH_KINDS = \[.*?\]", (STATIC / name).read_text()).group()
                    for name in ("app.js", "preferences.js")}
        self.assertEqual(len(defaults), 1)


if __name__ == "__main__":
    unittest.main()
