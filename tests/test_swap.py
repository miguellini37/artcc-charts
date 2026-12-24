"""Replacing the old site when Windows, or anything else, has a file in it open."""

import os
import shutil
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
        (folder / "data").mkdir()
        (folder / "build.json").write_text(
            f'{{"cycle":"{cycle}","centers":{{"ZDV":{{}}}},"offline":{{}}}}')
        (folder / "data" / "site.js").write_text(
            'window.SITE={"centers":{"ZDV":"Denver"},"faa":"https://aeronav.faa.gov/"};')
        (folder / "data" / "ZDV.js").write_text(
            '(window.CHARTS=window.CHARTS||{}).ZDV={"DEN":{"charts":[["iap","ILS","A.PDF"]]}};')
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
        self.assertFalse(cli.replace_site(self.new, self.out))
        self.assertEqual(self.cycle(), "2613")
        self.assertFalse(self.old.exists() or self.new.exists())

    def test_file_added_just_before_old_site_rename_is_kept(self):
        """A last-moment addition to the live site aborts and restores that site."""
        real = cli.rename

        def add_then_rename(source, target):
            if source == self.out and target == self.old:
                (self.out / "personal.txt").write_text("keep")
            real(source, target)

        with mock.patch.object(cli, "rename", side_effect=add_then_rename), self.assertRaises(OSError):
            cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2612")
        self.assertEqual((self.out / "personal.txt").read_text(), "keep")
        self.assertTrue(self.new.exists())

    def test_file_added_just_before_backup_cleanup_is_kept(self):
        """Cleanup removes listed generated paths only, leaving a late file in the backup."""
        real = cli.remove_generated

        def add_then_remove(folder, entries=None):
            if folder == self.old and folder.exists() and self.out.exists():
                (folder / "personal.txt").write_text("keep")
            real(folder, entries)

        with mock.patch.object(cli, "remove_generated", side_effect=add_then_remove):
            self.assertTrue(cli.replace_site(self.new, self.out))
        self.assertEqual(self.cycle(), "2613")
        self.assertEqual((self.old / "personal.txt").read_text(), "keep")

    def test_manifest_does_not_claim_file_added_while_writing(self):
        """The generated-file list must come from the writer, not a late directory scan."""
        expected = cli.site_entries(self.new)
        (self.new / "personal.txt").write_text("keep")
        with self.assertRaisesRegex(OSError, "changed while"):
            cli.mark_site_files(self.new, expected)
        self.assertEqual((self.new / "personal.txt").read_text(), "keep")
        self.assertNotIn("files", cli.load_previous(self.new))

    @unittest.skipUnless(os.name != "nt", "symlink creation requires special permission on Windows")
    def test_cleanup_does_not_follow_a_swapped_parent_link(self):
        """A nested generated path cannot point cleanup into another folder."""
        nested = self.out / "zdv" / "data"
        nested.mkdir(parents=True)
        (nested / "site.js").write_text("old")
        entries = cli.site_entries(self.out)
        outside = self.out.parent / "outside"
        (outside / "data").mkdir(parents=True)
        (outside / "data" / "site.js").write_text("keep")
        shutil.rmtree(self.out / "zdv")
        (self.out / "zdv").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            cli.remove_generated(self.out, entries)
        self.assertEqual((outside / "data" / "site.js").read_text(), "keep")

    @unittest.skipUnless(os.name != "nt", "descriptor-relative cleanup is available on POSIX")
    def test_cleanup_stays_in_open_directory_after_a_swap(self):
        """Replacing a parent after it is opened cannot redirect deletion outside the site."""
        nested = self.out / "zdv" / "data"
        nested.mkdir(parents=True)
        (nested / "site.js").write_text("old")
        entries = cli.site_entries(self.out)
        outside = self.out.parent / "outside"
        (outside / "data").mkdir(parents=True)
        (outside / "data" / "site.js").write_text("keep")
        real_open, swapped = os.open, False

        def swap_after_open(path, flags, **kwargs):
            nonlocal swapped
            fd = real_open(path, flags, **kwargs)
            if path == "zdv" and not swapped:
                swapped = True
                (self.out / "zdv").rename(self.out / "holding")
                (self.out / "zdv").symlink_to(outside, target_is_directory=True)
            return fd

        with mock.patch.object(cli.os, "open", side_effect=swap_after_open), self.assertRaises(OSError):
            cli.remove_generated(self.out, entries)
        self.assertTrue(swapped)
        self.assertEqual((outside / "data" / "site.js").read_text(), "keep")

    @unittest.skipUnless(os.name != "nt", "symlink creation requires special permission on Windows")
    def test_manifest_write_does_not_follow_a_swapped_summary_link(self):
        """A link inserted after entry validation cannot redirect the build summary write."""
        expected = cli.site_entries(self.new)
        outside = self.out.parent / "outside.json"
        outside.write_text('{"private":"keep"}')
        real = cli.site_entries

        def swap_summary(folder):
            entries = real(folder)
            if folder == self.new:
                (folder / "build.json").unlink()
                (folder / "build.json").symlink_to(outside)
            return entries

        with mock.patch.object(cli, "site_entries", side_effect=swap_summary), self.assertRaises(OSError):
            cli.mark_site_files(self.new, expected)
        self.assertEqual(outside.read_text(), '{"private":"keep"}')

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
