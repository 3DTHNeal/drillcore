"""Runs that used to pass, or say nothing, when there was nothing behind them: `check` with no notes or nothing to judge,
a `search` of an index older than the text, and commands with nothing to work on. Every workspace here is a throwaway."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import WORKSPACE, run_cli

from drillcore import identity


class Workspaces(unittest.TestCase):
    """Each test gets a copy of the example workspace of its own, named by the environment variable."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "workspace"
        shutil.copytree(WORKSPACE, self.root, ignore=shutil.ignore_patterns("data"))
        (self.root / "data").mkdir()
        patch = mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)

    def note(self, name: str, text: str) -> None:
        (self.root / "research" / name).write_text(text, encoding="utf-8")


class CheckWithNothingToJudge(Workspaces):
    def test_no_notes_at_all_fails_and_says_where_it_looked(self):
        for note in (self.root / "research").glob("*.md"):
            note.unlink()
        out, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("There are no notes in", err)
        self.assertIn(str(self.root / "research"), err)

    def test_a_notes_folder_that_isnt_there_fails(self):
        config = self.root / identity.CONFIG
        config.write_text(config.read_text(encoding="utf-8").replace('folder = "research"', 'folder = "reserch"'), encoding="utf-8")
        _, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("There are no notes in", err)

    def test_notes_with_no_claim_to_judge_fail(self):
        for note in (self.root / "research").glob("*.md"):
            note.unlink()
        self.note("01_plain.md", "# Plain\n\nA note with prose and nothing to hold to a source.\n")
        _, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("Nothing in the notes was judged against a source", err)


if __name__ == "__main__":
    unittest.main()
