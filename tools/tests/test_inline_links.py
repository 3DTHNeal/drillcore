"""Notes that cite their sources with inline links and no Sources list, as many people write them: a link on a line
cites the page it names, as a key would; a label such as F1 or R1a is no source key unless a Sources list defines it;
a bot check a site answers with in place of the page is recorded as a refusal, not stored as the page; and `status`
says what to do when nothing was judged. Every workspace here is a throwaway, and nothing reaches the network: each
fetch is answered by a stand-in. Everything in them is fictional."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import WORKSPACE, run_cli

from drillcore import identity, research, sourcedb
from drillcore.workspace import Workspace

PAPER = "https://example.com/papers/drift-survey.html"
CODE = "https://example.com/code/scanner-readme.html"
OTHER = "https://example.com/papers/other.html"
BLOCKED = "https://example.com/journal/abstract-17.html"

PAGES = {
    PAPER: (200, b"<html><head><title>A drift survey</title></head><body><p>The survey covered 1,284 stars over six "
                 b"years. Each candidate had 42 hits. A narrowband signal repeats every 27 days.</p></body></html>"),
    CODE: (200, b"<html><head><title>Scanner</title></head><body><p>The scanner reads 512 channels and flags a hit "
                b"above 3.5 sigma.</p></body></html>"),
    OTHER: (200, b"<html><body><p>The array has 64 dishes.</p></body></html>"),
    BLOCKED: (200, b"<html><head><title>Client Challenge</title></head><body><p>A required part of this site couldn't "
                   b"load. Please enable JavaScript to continue.</p></body></html>"),
}


class Links(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "workspace"
        shutil.copytree(WORKSPACE, self.root, ignore=shutil.ignore_patterns("data", "drafts"))
        (self.root / "data").mkdir()
        for old in (self.root / "research").glob("*.md"):
            old.unlink()
        patch = mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(sourcedb, "dns_works", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def notes(self, **texts: str) -> None:
        for name, text in texts.items():
            (self.root / "research" / f"{name}.md").write_text(text, encoding="utf-8")

    def run_with(self, *argv: str, pages: dict | None = None) -> tuple[str, str, int]:
        """Run a command, with each address answering as `pages` says, or as PAGES does: (status, body), 404 when it isn't there."""
        answers = PAGES if pages is None else pages

        def get(url):
            code, body = answers.get(url, (404, b""))
            return code, "text/html", url, body, None if code == 200 else f"HTTP {code}"
        with mock.patch.object(sourcedb, "http_get", get):
            return run_cli(*argv)

    def fetched(self, pages: dict | None = None) -> None:
        self.run_with("sources", pages=pages)
        self.run_with("fetch", pages=pages)

    def connect(self) -> sqlite3.Connection:
        con = sourcedb.connect(Workspace(self.root))
        self.addCleanup(con.close)
        return con


LABELS = f"""# Lens notes

The survey is the starting point ([survey]({PAPER})).

## Predictions

- R1a. A narrowband signal repeats every 27 days.
- **F1.** The first grammar rule holds.
- F0. The null rule.

## Findings

- R1a held in 3 of 4 runs, and F1 in all of them ([survey]({PAPER})).
- F0 stays open.
"""


class Labels(Links):
    """A label shaped like a key, in a note with no Sources list, is no citation, and fails nothing."""

    def test_labels_in_a_note_that_cites_by_links_fail_nothing(self):
        self.notes(**{"01_lens": LABELS, "02_more": "# More\n\n- F0 and R2b come back in 2 runs.\n- See F1.\n"})
        self.fetched()
        out, _, code = self.run_with("citations")
        self.assertEqual(code, 0, out)
        for said in ("F1", "R1a", "F0", "R2b", "no URL", "without an address"):
            self.assertNotIn(said, out)
        out, err, _ = self.run_with("check")
        self.assertNotIn("FAIL citations", out)
        self.assertNotIn("entry with its address", err)

    def test_a_labelled_point_is_no_sources_entry(self):
        for text in ("- **F1.** The first rule.", "- F1. The first rule.", f"- R1a. A repeat ([survey]({PAPER}))."):
            with self.subTest(text=text):
                self.assertEqual(sourcedb.source_entries(f"# Notes\n\n## Rules\n\n{text}\n"), [])
        # A Sources heading makes it an entry, with an address or without one; elsewhere, a bare address does.
        self.assertEqual(sourcedb.source_entries("# N\n\n## Sources\n\n- **S1.** A book.\n- F2. A page.\n"), [(5, "S1"), (6, "F2")])
        self.assertEqual(sourcedb.source_entries(f"# N\n\n- S7. The filing: {PAPER}\n"), [(3, "S7")])

    def test_a_typo_in_a_note_that_defines_keys_still_fails(self):
        self.notes(**{"01_keyed": f"# Keyed\n\n- Hits: 42 (S1).\n- Stars: 1,284 (S3).\n- Dishes: 64 (R2).\n\n"
                                  f"## Sources\n\n- **S1.** Survey. {PAPER}\n- **R1.** Array. {OTHER}\n"})
        self.fetched()
        out, _, code = self.run_with("citations")
        self.assertEqual(code, 1)
        self.assertIn("S3 is cited, but no Sources list this note can use defines it", out)
        self.assertIn("R2 is cited", out)

    def test_an_entry_under_a_sources_heading_with_no_address_still_fails(self):
        self.notes(**{"01_keyed": f"# Keyed\n\n- Hits: 42 (S1).\n- Rule (S2).\n\n## Sources\n\n- **S1.** Survey. {PAPER}\n"
                                  "- **S2.** A book with no address.\n"})
        self.fetched()
        out, _, code = self.run_with("citations")
        self.assertEqual(code, 1)
        self.assertIn("The entry for S2 gives no URL", out)

    def test_a_note_without_a_list_in_a_keyed_workspace_still_reads_another_notes_key(self):
        self.notes(**{"01_keyed": f"# Keyed\n\n- Hits: 42 (S1).\n\n## Sources\n\n- **S1.** Survey. {PAPER}\n",
                      "02_borrower": "# Borrower\n\n- Stars: 1,284 (S1).\n- Label F1 holds, and S9 too.\n"})
        families = sourcedb.key_families(sourcedb.note_files(Workspace(self.root)), {})
        self.assertTrue(sourcedb.reads_as_key("S1", families["02_borrower.md"]))
        self.assertTrue(sourcedb.reads_as_key("S9", families["02_borrower.md"]))
        self.assertFalse(sourcedb.reads_as_key("F1", families["02_borrower.md"]))
        self.fetched()
        out, _, code = self.run_with("citations")
        self.assertEqual(code, 1)
        self.assertIn("01_keyed.md defines it", out)
        self.assertNotIn("F1", out)

    def test_s_shaped_labels_are_no_keys_where_no_note_cites_by_keys(self):
        self.notes(**{"01_lens": f"# Lens\n\n- Scenario S1 gives 42 hits ([survey]({PAPER})).\n"})
        families = sourcedb.key_families(sourcedb.note_files(Workspace(self.root)), {})
        self.assertFalse(sourcedb.reads_as_key("S1", families["01_lens.md"]))


LINKED = f"""# Lens notes

## Findings

- The survey covered 1,284 stars ([survey]({PAPER})).
- The scanner reads 512 channels ([readme]({CODE})).
- The scanner reads 999 channels ([readme]({CODE})).
- Each candidate had 42 hits ([readme]({CODE})).
- The array has 64 dishes, and 42 hits each ([survey]({PAPER}); [array]({OTHER})).
- A bare address: hits above 3.5 sigma, {CODE}
- The paper says "a narrowband signal repeats every 27 days" ([survey]({PAPER})).
- The readme says "reads 640 channels" ([readme]({CODE})).

The table below is from the readme ([readme]({CODE})).

| Item | Value |
|---|---|
| Channels | 512 |
| Dishes | 64 |
"""


class InlineLinks(Links):
    """A link on a line cites the page it names, as a key would: the line's figures and quotations are judged against
    that page, and only that page, and a line with none inherits what its prose names, as with keys."""

    def statuses(self) -> dict[tuple[str, int], list[str]]:
        """Each check's results by line, passes too, as `check` last judged them."""
        found: dict[tuple[str, int], list[str]] = {}
        for result in research.results(Workspace(self.root), self.connect()):
            found.setdefault((result.check, result.line_no), []).append(result.status)
        return found

    def test_a_line_is_judged_against_the_page_its_link_names(self):
        self.notes(**{"01_lens": LINKED})
        self.fetched()
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1, out + err)
        self.assertNotIn("Nothing in the notes was judged", err)
        found = self.statuses()
        self.assertEqual(found[("numbers", 5)], ["supported"])
        self.assertEqual(found[("numbers", 6)], ["supported"])
        self.assertIn("not_in_source", found[("numbers", 7)])
        # 42 is on the survey's page, not the readme's this line links to.
        self.assertIn("not_in_source", found[("numbers", 8)])
        # A line that links two pages is judged against both, as a line citing two keys is.
        self.assertEqual(found[("numbers", 9)], ["supported"])
        self.assertEqual(found[("numbers", 10)], ["supported"])
        self.assertEqual(found[("quotations", 11)], ["exact"])
        self.assertEqual(found[("quotations", 12)], ["not_in_source"])
        # Rows with no link of their own take the one the prose before them names.
        self.assertEqual(found[("numbers", 18)], ["supported"])
        self.assertIn("not_in_source", found[("numbers", 19)])
        self.assertIn("held to a source: ", out)
        self.assertNotIn("held to a source: 0 judged", out)
        self.assertIn(f"FAIL numbers 01_lens.md:7 [{CODE}]", out)

    def test_citations_reads_each_link_as_a_citation_and_says_what_stands_between_it_and_its_text(self):
        self.notes(**{"01_lens": LINKED + f"\n- A refused page has 7 rows ([refused]({OTHER})).\n"})
        pages = {**PAGES, OTHER: (403, b"")}
        self.fetched(pages)
        out, _, code = self.run_with("citations", pages=pages)
        self.assertEqual(code, 1)
        self.assertIn(f"{OTHER} refused the automated fetch", out)
        self.assertNotIn(PAPER, out)
        out, _, _ = self.run_with("check", pages=pages)
        self.assertIn(OTHER, out)
        self.assertIn(f"{identity.SLUG} import-text", out)

    def test_keys_bind_as_before_beside_links(self):
        self.notes(**{"01_keyed": f"# Keyed\n\n## Results (S1)\n\n- Hits: 42.\n- Channels: 512 ([readme]({CODE})).\n"
                                  f"- Stars: 1,284 (S1).\n\n## Sources\n\n- **S1.** Survey. {PAPER}\n"})
        self.fetched()
        self.run_with("check")
        found = self.statuses()
        self.assertEqual(found[("numbers", 5)], ["supported"])
        self.assertEqual(found[("numbers", 6)], ["supported"])
        self.assertEqual(found[("numbers", 7)], ["supported"])
        con = self.connect()
        lines = {line.line_no: line.keys for line in sourcedb.note_lines(Workspace(self.root), con)}
        self.assertEqual(lines[5], ("S1",))
        self.assertEqual(lines[6], (CODE,))
        self.assertEqual(lines[7], ("S1",))

    def test_a_blockquote_attributed_by_a_link_is_judged_against_it(self):
        for attribution in (f" ([survey]({PAPER}))", f" — [the survey]({PAPER})", f" {PAPER}", f" ({PAPER})."):
            with self.subTest(attribution=attribution):
                self.notes(**{"01_lens": f"# Lens\n\n> \"A narrowband signal repeats every 27 days.\"{attribution}\n"})
                self.fetched()
                self.run_with("check")
                self.assertEqual(self.statuses()[("quotations", 3)], ["exact"])
