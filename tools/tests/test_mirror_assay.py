"""The assay and the rest of this tool are kept here and mirrored into Pyrite. The mirror copies each package whole,
stamps it, and won't overwrite an edit made on the other side."""
import contextlib
import hashlib
import io
import shutil
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT

import mirror_assay
from drillcore import identity

ASSAY, DRILLCORE = mirror_assay.PACKAGES
# The real one, kept before each test puts a stand-in in its place.
UNCOMMITTED = mirror_assay.uncommitted


class Mirror(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clone = Path(self.tmp.name) / "pyrite"
        (self.clone / "tools" / "pyrite").mkdir(parents=True)
        self.target = self.clone / "tools" / "assay"
        self.whole = self.clone / "tools" / identity.SLUG
        # Whether the packages here are committed is this checkout's business, not the test's.
        patcher = mock.patch.object(mirror_assay, "uncommitted", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_mirror(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mirror_assay.main([str(self.clone), *argv])
        return code, out.getvalue() + err.getvalue()

    def names(self, folder: Path) -> list[str]:
        return [mirror_assay.inside(folder, path) for path in mirror_assay.files(folder)]

    def test_it_copies_every_module_and_stamps_them(self):
        self.assertEqual(self.run_mirror()[0], 0)
        self.assertEqual(self.names(self.target), self.names(ASSAY.source))
        stamp = (self.target / mirror_assay.STAMP).read_text(encoding="utf-8")
        self.assertIn(f"sha256 {mirror_assay.digest(ASSAY.source)}", stamp)
        self.assertIn(f"version {mirror_assay.version(ASSAY.source)}", stamp)
        self.assertTrue(stamp.startswith("# tools/assay is a mirror"))
        code, said = self.run_mirror("--check")
        self.assertEqual(code, 0)
        self.assertIn(f"Pyrite's tools/assay matches this one, version {mirror_assay.version(ASSAY.source)}.\n", said)

    def test_it_copies_the_whole_tool_with_its_own_stamp(self):
        self.assertEqual(self.run_mirror()[0], 0)
        names = self.names(self.whole)
        self.assertEqual(names, self.names(DRILLCORE.source))
        self.assertIn("sessions.py", names)
        self.assertIn("static/review.js", names)  # The files beside the modules come too.
        self.assertFalse(any("__pycache__" in name for name in names))
        stamp = (self.whole / mirror_assay.STAMP).read_text(encoding="utf-8")
        self.assertTrue(stamp.startswith(f"# tools/{identity.SLUG} is a mirror"))
        self.assertIn(f"sha256 {mirror_assay.digest(DRILLCORE.source)}", stamp)
        self.assertIn(f"version {mirror_assay.version(DRILLCORE.source)}", stamp)
        self.assertNotEqual(mirror_assay.digest(DRILLCORE.source), mirror_assay.digest(ASSAY.source))
        # It names the assay it was mirrored with, so Pyrite can check its assay is the one this package expects.
        self.assertIn(f"\nassay {mirror_assay.digest(ASSAY.source)}\n", stamp)
        self.assertNotIn("\nassay ", (self.target / mirror_assay.STAMP).read_text(encoding="utf-8"))
        code, said = self.run_mirror("--check")
        self.assertEqual(code, 0)
        self.assertIn(f"Pyrite's tools/{identity.SLUG} matches this one", said)

    def test_a_file_git_ignores_here_isnt_mirrored(self):
        # A database, a .env or anything else the checkout ignores may sit in a package's folder here, and must never
        # reach a public clone of Pyrite or its digest.
        for folder, name in ((ASSAY.source, "scratch.db"), (DRILLCORE.source / "static", ".env")):
            ignored = folder / name
            self.assertFalse(ignored.exists())
            ignored.write_text("private\n", encoding="utf-8")
            self.addCleanup(ignored.unlink)
        before = (mirror_assay.digest(ASSAY.source), mirror_assay.digest(DRILLCORE.source))
        self.assertEqual(self.run_mirror()[0], 0)
        self.assertNotIn("scratch.db", self.names(self.target))
        self.assertNotIn("static/.env", self.names(self.whole))
        self.assertNotIn("scratch.db", self.names(ASSAY.source))
        self.assertEqual(before, (mirror_assay.digest(self.target), mirror_assay.digest(self.whole)))
        self.assertEqual(self.run_mirror("--check")[0], 0)

    def test_a_module_dropped_here_is_dropped_there(self):
        self.run_mirror()
        (self.target / "gone.py").write_text("x = 1\n", encoding="utf-8")
        (self.whole / "static" / "gone.css").write_text("p {}\n", encoding="utf-8")
        (self.whole / "old").mkdir()
        (self.whole / "old" / "gone.py").write_text("x = 1\n", encoding="utf-8")
        code, said = self.run_mirror("--check")
        self.assertEqual(code, 1)
        self.assertIn("tools/assay differs", said)
        self.assertIn(f"tools/{identity.SLUG} differs", said)
        self.assertEqual(self.run_mirror("--force")[0], 0)
        self.assertFalse((self.target / "gone.py").exists())
        self.assertFalse((self.whole / "static" / "gone.css").exists())
        self.assertFalse((self.whole / "old").exists())  # A folder left empty goes too.
        self.assertEqual(self.run_mirror("--check")[0], 0)

    def test_an_edit_made_in_pyrite_isnt_overwritten(self):
        self.run_mirror()
        edited = self.target / "links.py"
        edited.write_text(edited.read_text(encoding="utf-8") + "# changed in Pyrite\n", encoding="utf-8")
        code, said = self.run_mirror()
        self.assertEqual(code, 1)
        self.assertIn("changed in Pyrite since it was last mirrored", said)
        self.assertTrue(edited.read_text(encoding="utf-8").endswith("# changed in Pyrite\n"))
        self.assertEqual(self.run_mirror("--force")[0], 0)
        self.assertEqual(self.run_mirror("--check")[0], 0)

    def test_an_edit_to_either_copy_stops_both(self):
        self.run_mirror()
        edited = self.whole / "static" / "review.css"
        edited.write_text(edited.read_text(encoding="utf-8") + "/* changed in Pyrite */\n", encoding="utf-8")
        stale = self.target / mirror_assay.STAMP
        stale.write_text(stale.read_text(encoding="utf-8").replace("version ", "version 0."), encoding="utf-8")
        code, said = self.run_mirror()
        self.assertEqual(code, 1)
        self.assertIn(f"tools/{identity.SLUG} was changed in Pyrite", said)
        # The package is named by its place in the clone, with /, so the message reads the same on every system.
        self.assertNotIn(self.tmp.name, said)
        # Nothing was written, so the assay's stale stamp is still there to show it.
        self.assertIn("version 0.", stale.read_text(encoding="utf-8"))
        self.assertTrue(edited.read_text(encoding="utf-8").endswith("/* changed in Pyrite */\n"))

    def test_a_change_to_the_assay_alone_reaches_both_stamps(self):
        # The tool's own files are the same, but its stamp names the assay it goes with, which a test in Pyrite reads.
        self.run_mirror()
        for target, line in ((self.target, "sha256"), (self.whole, "assay")):  # As the last mirror left them, of an older assay.
            older = "0" * 64
            if line == "sha256":
                (target / "links.py").write_text("# as it was\n", encoding="utf-8", newline="\n")
                older = mirror_assay.digest(target)
            stamp = target / mirror_assay.STAMP
            text = stamp.read_text(encoding="utf-8")
            stamp.write_text(text.replace(f"\n{line} {mirror_assay.digest(ASSAY.source)}", f"\n{line} {older}"), encoding="utf-8", newline="\n")
        code, said = self.run_mirror("--check")
        self.assertEqual(code, 1)
        self.assertIn(f"Pyrite's tools/{identity.SLUG} differs from this one.", said)
        code, said = self.run_mirror()  # No --force: nobody edited either copy.
        self.assertEqual(code, 0)
        self.assertNotIn("already matches", said)
        self.assertIn(f"\nassay {mirror_assay.digest(ASSAY.source)}\n", (self.whole / mirror_assay.STAMP).read_text(encoding="utf-8"))
        self.assertEqual(self.run_mirror("--check")[0], 0)
        # And with its own files alone out of step with nothing but that line.
        stamp = self.whole / mirror_assay.STAMP
        stamp.write_text(stamp.read_text(encoding="utf-8").replace("\nassay ", "\nassay 0"), encoding="utf-8", newline="\n")
        code, said = self.run_mirror("--check")
        self.assertEqual(code, 1)
        self.assertIn("Pyrite's tools/assay matches this one", said)
        self.assertEqual(self.run_mirror()[0], 0)
        self.assertEqual(self.run_mirror("--check")[0], 0)

    def test_a_stamp_checked_out_with_other_line_endings_still_matches(self):
        self.run_mirror()
        for target in (self.target, self.whole):
            stamp = target / mirror_assay.STAMP
            stamp.write_bytes(stamp.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.run_mirror("--check")[0], 0)
        self.assertIn("already matches", self.run_mirror()[1])

    def test_a_copy_never_mirrored_needs_force(self):
        shutil.copytree(DRILLCORE.source, self.whole, ignore=shutil.ignore_patterns("__pycache__"))
        code, said = self.run_mirror()
        self.assertEqual(code, 1)
        self.assertIn(f"tools/{identity.SLUG} has never been mirrored", said)
        self.assertNotIn(self.tmp.name, said)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.run_mirror("--force")[0], 0)
        self.assertEqual(self.run_mirror("--check")[0], 0)

    def test_uncommitted_changes_arent_mirrored(self):
        with mock.patch.object(mirror_assay, "uncommitted", return_value=[f" M tools/{identity.SLUG}/sessions.py"]) as asked:
            code, said = self.run_mirror()
        self.assertEqual(code, 1)
        self.assertIn(f"tools/{identity.SLUG}/sessions.py", said)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.whole.exists())
        asked.assert_called_once_with()

    def test_uncommitted_asks_git_about_both_packages(self):
        done = mock.Mock(stdout=" M tools/assay/text.py\n?? tools/assay/__pycache__/\n")
        with mock.patch.object(mirror_assay.subprocess, "run", return_value=done) as run:
            found = UNCOMMITTED()
        self.assertEqual(found, [" M tools/assay/text.py"])
        self.assertEqual(run.call_args.args[0][-2:], ["tools/assay", f"tools/{identity.SLUG}"])

    def test_only_a_pyrite_clone_is_a_target(self):
        shutil.rmtree(self.clone / "tools" / "pyrite")
        self.assertEqual(self.run_mirror()[0], 2)

    def test_line_endings_dont_change_the_digest(self):
        self.run_mirror()
        for folder in (self.target, self.whole):
            for path in mirror_assay.files(folder):
                path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(mirror_assay.digest(self.target), mirror_assay.digest(ASSAY.source))
        self.assertEqual(mirror_assay.digest(self.whole), mirror_assay.digest(DRILLCORE.source))

    def test_the_assays_digest_is_the_one_pyrite_already_checks(self):
        # Pyrite's test for its copy of the assay hashes the modules beside each other by name. The assay has no
        # folders, so the digest that reads folders gives the same value and that test needn't change.
        whole = hashlib.sha256()
        for path in sorted(ASSAY.source.glob("*.py"), key=lambda path: path.name):
            whole.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
        self.assertEqual(mirror_assay.digest(ASSAY.source), whole.hexdigest())

    def test_the_script_names_this_repositorys_packages(self):
        self.assertEqual(ASSAY.source, CODE_ROOT / "tools" / "assay")
        self.assertEqual(DRILLCORE.source, CODE_ROOT / "tools" / identity.SLUG)
        self.assertEqual([package.name for package in mirror_assay.PACKAGES], ["assay", identity.SLUG])



if __name__ == "__main__":
    unittest.main()
