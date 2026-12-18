"""Tests for `status`: what's out of date in a workspace and what to run next, read without writing anything."""
import contextlib
import os
import shutil
import tempfile
import time
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, run_cli

from drillcore import identity, sourcedb, workspace
from drillcore import status as workspace_status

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

    def test_with_everything_current_a_failed_assay_isnt_all_clear(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("index")
        run_cli("check")
        run_cli("assay")
        run_cli("proof")
        out, next_ = self.status()
        self.assertRegex(out, r"assay\s.*judged, [1-9]\d* failed")
        self.assertIn(f"{identity.SLUG} review", next_)  # check's failures come first.
        # With check's failures dealt with, what the assay failed is next, not "nothing is out of date".
        kept = workspace_status.last_check

        def passed(con):
            ran = kept(con)
            return ran and (ran[0], {**ran[1], "failed": 0}, ran[2])
        with mock.patch.object(workspace_status, "last_check", passed):
            out, next_ = self.status()
        self.assertIn(f"{identity.SLUG} assay --all", next_)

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

    def test_new_text_for_a_source_makes_check_out_of_date(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        run_cli("assay")
        page = self.dir / "annual.txt"
        page.write_text("Revenue, $ millions 551.1 and 999.9", encoding="utf-8")
        run_cli("import-text", "https://example.com/northbridge/annual-2025.html", str(page))
        _, next_ = self.status()
        self.assertIn(f"{identity.SLUG} check", next_)

    def test_next_names_the_address_to_load_and_the_form_that_runs(self):
        run_cli("sources")
        run_cli("fetch")
        _, next_ = self.status()
        self.assertIn(f"{identity.SLUG} import-text https://example.com/northbridge/", next_)

    def test_a_file_source_points_to_import_file(self):
        shutil.rmtree(self.ws / "drafts")
        note = self.ws / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8").replace("(S2).", "(S2, S4).")
                        + "- **S4.** A deck. file:deck.pdf\n", encoding="utf-8")
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        out, next_ = self.status()
        self.assertIn("1 file to import", out)
        self.assertIn(f"{identity.SLUG} import-file", next_)
        self.assertIn("--key S4", next_)

    def test_a_filing_document_cited_by_hand_doesnt_loop(self):
        run_cli("sources")
        database = self.ws / "data" / identity.DATABASE
        import sqlite3
        with contextlib.closing(sqlite3.connect(database)) as con:
            con.execute("INSERT INTO sources(note_file, source_key, url, origin) VALUES "
                        "('01_northbridge.md', 'S1', 'https://example.com/northbridge/doc.htm', 'filing_document')")
            con.commit()
        note = self.ws / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8").replace(
            "annual-2025.html", "annual-2025.html https://example.com/northbridge/doc.htm"), encoding="utf-8")
        run_cli("sources")
        _, next_ = self.status()
        self.assertNotIn(f"{identity.SLUG} sources`", next_)

    def test_an_older_database_with_fewer_tables_is_read(self):
        import sqlite3
        (self.ws / "data").mkdir()
        with contextlib.closing(sqlite3.connect(self.ws / "data" / identity.DATABASE)) as con:
            con.execute("CREATE TABLE sources (id INTEGER PRIMARY KEY, note_file TEXT, source_key TEXT, url TEXT, "
                        "origin TEXT, line_no INTEGER, citation TEXT)")
            con.commit()
        self.status()

    def test_a_database_it_cant_read_is_said_plainly(self):
        (self.ws / "data").mkdir()
        (self.ws / "data" / identity.DATABASE).write_bytes(b"not a database at all" * 50)
        out, err, code = run_cli("status")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertIn(identity.DATABASE, err)

    def test_one_warning_is_singular(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        out, _ = self.status()
        self.assertNotRegex(out, r"\b1 warnings\b")

    def test_run_ends_with_what_status_says_next(self):
        run_cli("sources")
        out, _, _ = run_cli("run", "--offline")
        self.assertIn("Next:", out.split("Summary")[-1])
        self.assertNotIn(f"{identity.SLUG} review", out.split("Summary")[-1])  # Nothing was judged, so nothing to review.

    def test_a_draft_no_longer_there_isnt_counted(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        run_cli("assay")
        draft = self.ws / "drafts" / "01_northbridge.md"
        draft.rename(self.ws / "drafts" / "02_renamed.md")
        out, _ = self.status()
        self.assertIn("0 of 1 draft judged", out)

    def test_a_check_run_before_counts_were_kept_isnt_never_run(self):
        run_cli("sources")
        import sqlite3
        with contextlib.closing(sqlite3.connect(self.ws / "data" / identity.DATABASE)) as con:
            con.execute("CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, command TEXT NOT NULL, ran_at TEXT NOT NULL)")
            con.execute("INSERT INTO runs(command, ran_at) VALUES ('check', '2026-11-15T09:00:00Z')")
            con.commit()
        out, next_ = self.status()
        self.assertNotIn("never run", out.split("check", 1)[-1].splitlines()[0])
        self.assertIn("2026-11-15", out)

    def test_a_json_source_with_no_text_points_to_read_json(self):
        run_cli("sources")
        def answer(url):
            if url.endswith("orders.html"):
                return 200, "application/json", url, b'{"orders": 95.4}', None
            return 200, "text/html", url, b"<html><body><p>Revenue 551.1</p></body></html>", None
        with mock.patch.object(sourcedb, "http_get", side_effect=answer):
            run_cli("fetch")
        shutil.rmtree(self.ws / "drafts")
        run_cli("check")
        out, next_ = self.status()
        self.assertIn("1 JSON not listed under read_json", out)
        self.assertIn(f"{identity.SLUG} review", next_)  # check's failures come first.
        # With nothing failed, it's what's next.
        with mock.patch("drillcore.status.last_check", return_value=("2026-12-18T00:00:00Z", {"failed": 0}, {})):
            _, next_ = self.status()
        # Left unread is often meant: it's said beside the sources, and isn't a step to take.
        self.assertNotIn("read_json", next_)
        self.assertNotIn("import-text", next_)

    def test_failures_to_review_come_before_a_source_with_no_text(self):
        run_cli("sources")
        def answer(url):
            if url.endswith("orders.html"):
                return 403, "text/html", url, b"", "HTTP 403"
            return 200, "text/html", url, b"<html><body><p>Revenue 551.1 and 572.5</p></body></html>", None
        with mock.patch.object(sourcedb, "http_get", side_effect=answer):
            run_cli("fetch")
        shutil.rmtree(self.ws / "drafts")
        run_cli("check")
        _, next_ = self.status()
        self.assertIn(f"{identity.SLUG} review", next_)

    def test_the_not_judged_count_says_what_it_counts(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        run_cli("check")
        out, _ = self.status()
        self.assertIn("not judged across every check", out)

    def test_an_empty_text_isnt_text(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        import sqlite3
        with contextlib.closing(sqlite3.connect(self.ws / "data" / identity.DATABASE)) as con:
            con.execute("UPDATE documents SET text='', text_chars=0 WHERE url LIKE '%orders.html'")
            con.commit()
        out, _ = self.status()
        self.assertIn("1 with text", out)

    def test_a_json_source_left_unread_doesnt_hold_up_next(self):
        shutil.rmtree(self.ws / "drafts")
        run_cli("sources")
        def answer(url):
            if url.endswith("orders.html"):
                return 200, "application/json", url, b'{"orders": 95.4}', None
            return 200, "text/html", url, b"<html><body><p>Revenue 551.1 and 572.5 and 41.2% and 44.9%</p></body></html>", None
        with mock.patch.object(sourcedb, "http_get", side_effect=answer):
            run_cli("fetch")
        with mock.patch("drillcore.status.last_check", return_value=("2026-12-18T00:00:00Z", {"failed": 0}, {})):
            out, next_ = self.status()
        self.assertIn("read_json", out)
        self.assertNotIn("read_json", next_)

    def test_a_draft_proof_never_read_is_next(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        with mock.patch("drillcore.status.last_check", return_value=("2026-12-18T00:00:00Z", {"failed": 0}, {})):
            run_cli("assay")
            _, next_ = self.status()
        self.assertIn(f"{identity.SLUG} proof", next_)

    def test_no_notes_says_where_to_put_them(self):
        shutil.rmtree(self.ws / "research")
        (self.ws / "research").mkdir()
        out, next_ = self.status()
        self.assertIn("research", next_)


if __name__ == "__main__":
    unittest.main()
