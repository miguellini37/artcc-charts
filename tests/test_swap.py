"""Replacing the old site when Windows, or anything else, has a file in it open."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli


class SwapTest(unittest.TestCase):
    """Whatever fails, a complete copy must be left, and be found by the next run."""

    def setUp(self):
        """Make an old site, a new one, and skip the waiting."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "offline"
        self.new, self.old = (self.out.with_name("offline" + end) for end in (".new", ".old"))
        self.make(self.out, "2612")
        self.make(self.new, "2613")
        patch = mock.patch.object(cli.time, "sleep")
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, folder: Path, cycle: str):
        """Write a site folder with just its summary and one chart."""
        (folder / "charts").mkdir(parents=True)
        (folder / "build.json").write_text(f'{{"cycle": "{cycle}", "centers": {{}}}}')
        (folder / "charts" / "A.PDF").write_text(cycle)

    def cycle(self) -> str:
        """The cycle of the site in place."""
        return cli.load_previous(self.out)["cycle"]

    def block(self, *sources: Path, times=99):
        """Make renaming these folders fail, as Windows does while a file in them is open."""
        # Keep the real rename, and count down how many more times each folder should fail.
        real, left = Path.rename, {source: times for source in sources}

        def rename(source, target):
            """Fail for a blocked folder, and otherwise rename it."""
            if left.get(source, 0) > 0:
                left[source] -= 1
                raise PermissionError(13, "in use", str(source))
            return real(source, target)
        return mock.patch.object(Path, "rename", rename)

    def test_replaces_the_old_site(self):
        """Nothing is left over after a normal swap."""
        cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2613")
        self.assertFalse(self.old.exists() or self.new.exists())

    def test_waits_for_a_file_that_is_open_briefly(self):
        """A virus scanner may hold a file for a moment."""
        with self.block(self.out, self.new, times=2):
            cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2613")

    def test_old_site_stays_when_either_folder_is_busy(self):
        """Both renames can fail, and neither may lose the old site."""
        for busy in (self.out, self.new):
            with self.subTest(busy=busy.name), self.block(busy), self.assertRaises(PermissionError):
                cli.replace_site(self.new, self.out)
            self.assertEqual(self.cycle(), "2612")

    def test_next_run_recovers_a_swap_that_stopped_halfway(self):
        """If even putting it back fails, the next run does so before anything is deleted."""
        with self.block(self.new, self.old), self.assertRaises(PermissionError):
            cli.replace_site(self.new, self.out)
        self.assertFalse(self.out.exists())
        cli.restore_interrupted_swap(self.out)
        self.assertEqual(self.cycle(), "2612")

    def test_recovery_ignores_other_folders(self):
        """A folder that only happens to end in .old is not a site."""
        self.out.rename(self.old)
        (self.old / "build.json").unlink()
        cli.restore_interrupted_swap(self.out)
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(os.name == "nt", "only Windows refuses this")
    def test_really_open_files_on_windows(self):
        """The same, with files that really are open."""
        for busy in (self.out, self.new):
            with self.subTest(busy=busy.name), open(busy / "charts" / "A.PDF"), self.assertRaises(PermissionError):
                cli.replace_site(self.new, self.out)
            self.assertEqual(self.cycle(), "2612")
        cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2613")


if __name__ == "__main__":
    unittest.main()
