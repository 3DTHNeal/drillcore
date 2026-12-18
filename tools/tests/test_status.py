"""Tests for `status`: what's out of date in a workspace and what to run next, read without writing anything."""
import os
import shutil
import tempfile
import time
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, run_cli

from drillcore import identity, sourcedb, workspace

CAPTURES = CODE_ROOT / "example" / "captures" / "northbridge.jsonl"


class Status(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.ws = self.dir / "ws"
        shutil.copytree(CODE_ROOT / "example", self.ws, ignore=shutil.ignore_patterns("data"))
        for patcher in (mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.ws)}),
                        mock.patch.object(workspace, "HOME_POINTER", self.dir / identity.HOME_POINTER),
                        mock.patch.object(sourcedb.OPENER, "open", side_effect=AssertionError("went to the network")),
                        mock.patch.object(sourcedb, "polite_wait")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def status(self) -> tuple[str, str]:
        out, err, code = run_cli("status")
        self.assertEqual(code, 0, out + err)
        nexts = [line for line in out.splitlines() if line.startswith("Next:")]
        self.assertEqual(len(nexts), 1, out)
        return out, nexts[0]

    def test_a_fresh_workspace_says_to_record_the_sources_and_writes_nothing(self):
        out, next_ = self.status()
        self.assertIn(str(self.ws), out)
        self.assertIn(f"{identity.SLUG} sources", next_)
        self.assertFalse((self.ws / "data").exists())

    def test_after_sources_it_lists_what_isnt_fetched(self):
        run_cli("sources")
        out, next_ = self.status()
        self.assertIn("2 not fetched", out)
        self.assertIn(f"{identity.SLUG} fetch", next_)

    def test_made_up_addresses_point_to_import_text(self):
        run_cli("sources")
        run_cli("fetch")
        out, next_ = self.status()
        self.assertIn("2 made up", out)
        self.assertIn(f"{identity.SLUG} import-text", next_)

    def test_with_text_held_the_next_step_is_check(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        out, next_ = self.status()
        self.assertIn("2 with text", out)
        self.assertIn("index", out)  # Out of date: text was added since it was built.
        self.assertIn(f"{identity.SLUG} check", next_)

    def test_after_check_it_gives_the_last_run_and_then_the_drafts(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        out, next_ = self.status()
        self.assertRegex(out, r"check\s.*1 failed")
        self.assertIn(f"{identity.SLUG} assay", next_)

    def test_an_edited_note_makes_check_out_of_date(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        run_cli("assay")
        note = self.ws / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8").replace("$999.9M", "$999.8M"), encoding="utf-8")
        out, next_ = self.status()
        self.assertIn("changed since", out)
        self.assertIn(f"{identity.SLUG} check", next_)

    def test_a_new_address_in_a_note_makes_sources_out_of_date(self):
        run_cli("sources")
        note = self.ws / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8") + "- **S3.** More. https://example.com/northbridge/more.html\n",
                        encoding="utf-8")
        out, next_ = self.status()
        self.assertIn(f"{identity.SLUG} sources", next_)

    def test_when_everything_is_current_it_says_so(self):
        shutil.rmtree(self.ws / "drafts")
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("index")
        run_cli("check")
        out, next_ = self.status()
        self.assertIn(f"{identity.SLUG} review", next_)  # check failed, so the next thing is to look at it.

    def test_status_changes_nothing_in_the_database(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        database = self.ws / "data" / identity.DATABASE
        before = (database.read_bytes(), database.stat().st_mtime_ns)
        time.sleep(0.01)
        self.status()
        self.assertEqual((database.read_bytes(), database.stat().st_mtime_ns), before)
        self.assertEqual(sorted(p.name for p in database.parent.iterdir() if p.is_file()), [identity.DATABASE])

    def test_it_says_whether_pdftotext_is_there(self):
        with mock.patch.object(shutil, "which", return_value=None):
            out, _ = self.status()
        self.assertIn("pdftotext", out)
        self.assertIn("not found", out)

    def test_no_notes_says_where_to_put_them(self):
        shutil.rmtree(self.ws / "research")
        (self.ws / "research").mkdir()
        out, next_ = self.status()
        self.assertIn("research", next_)


if __name__ == "__main__":
    unittest.main()
