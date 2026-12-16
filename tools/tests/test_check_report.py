"""What `check` says about what it didn't judge: the advice when it judged nothing follows what kept each line from
being judged, and the count of what was held to a source names the lines with nothing the checks judge too. Every
workspace here is a throwaway, and nothing reaches the network: each fetch is answered by a stand-in."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import WORKSPACE, run_cli

from drillcore import identity, sourcedb

ANNUAL = "https://example.com/northbridge/annual-2025.html"
ORDERS = "https://example.com/northbridge/orders.html"
NOTHING_JUDGED = "Nothing in the notes was judged against a source"
CITE = "Cite a source on each row"


class Report(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "workspace"
        shutil.copytree(WORKSPACE, self.root, ignore=shutil.ignore_patterns("data"))
        (self.root / "data").mkdir()
        patch = mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)
        # A host that doesn't resolve is held to be missing only while others do; no test here asks the network.
        patch = mock.patch.object(sourcedb, "dns_works", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def note(self, text: str) -> None:
        for old in (self.root / "research").glob("*.md"):
            old.unlink()
        (self.root / "research" / "01_note.md").write_text(text, encoding="utf-8")

    def run_with(self, *argv, pages=None):
        """Run a command, `fetch` after `sources`, with each address answering as `pages` says: (status, body), or 404 when it isn't there."""
        def get(url):
            status, body = (pages or {}).get(url, (404, b""))
            return status, "text/html", url, body, None if status == 200 else f"HTTP {status}"
        with mock.patch.object(sourcedb, "http_get", get):
            if argv[0] == "fetch":
                run_cli("sources")
            return run_cli(*argv)


class NothingJudged(Report):
    def test_sources_whose_fetch_failed_are_named_not_called_uncited(self):
        self.run_with("fetch")
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1)
        self.assertIn(NOTHING_JUDGED, err)
        self.assertNotIn(CITE, err)
        said = out + err
        for url in (ANNUAL, ORDERS):
            self.assertIn(url, said)
        self.assertIn("HTTP 404", said)
        self.assertIn(f"{identity.SLUG} fetch --retry-failed", said)

    def test_sources_not_fetched_yet_say_to_fetch(self):
        self.run_with("sources")
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1)
        self.assertNotIn(CITE, err)
        self.assertIn(f"`{identity.SLUG} fetch`", out + err)
        self.assertIn(ANNUAL, out + err)

    def test_a_refused_source_says_to_open_it_or_gather_its_text_by_hand(self):
        self.run_with("fetch", pages={ANNUAL: (403, b""), ORDERS: (429, b"")})
        out, err, _ = self.run_with("check")
        self.assertNotIn(CITE, err)
        self.assertIn("refused", out + err)
        self.assertIn(f"{identity.SLUG} import-text", out + err)

    def test_rows_citing_no_source_say_to_cite_one(self):
        self.note("# Plain\n\n- Headcount 1,757 at year end.\n- Revenue 551.1 in 2025.\n")
        _, err, code = self.run_with("check")
        self.assertEqual(code, 1)
        self.assertIn(NOTHING_JUDGED, err)
        self.assertIn("2 cite no source", err)
        self.assertIn("cite one", err)
        self.assertNotIn("fetch", err)

    def test_notes_with_nothing_to_judge_say_so(self):
        self.note("# Plain\n\nA note with prose and nothing to hold to a source.\n")
        _, err, code = self.run_with("check")
        self.assertEqual(code, 1)
        self.assertIn(NOTHING_JUDGED, err)
        self.assertNotIn(CITE, err)
        self.assertIn("no figure in a row and no quotation", err)


NOTE = f"""# Clean

Intro prose that says nothing a source could hold.

## Results (S1)

- Revenue was 551.1 in 2025 (S1).
- Demand looks set to recover next year.

## Sources

- **S1.** Annual report. {ANNUAL}
"""


class LinesWithNothingToJudge(Report):
    def test_the_count_held_to_a_source_names_lines_with_nothing_the_checks_judge(self):
        self.note(NOTE)
        page = {ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")}
        self.run_with("fetch", pages=page)
        out, _, code = self.run_with("check")
        self.assertEqual(code, 0, out)
        self.assertIn("held to a source: 1 judged (0 quotations, 1 check of figures); "
                      "2 lines with nothing the checks judge against a source", out)

    def test_none_is_said_when_every_line_was_judged(self):
        self.note(f"# Clean\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025 (S1).\n\n## Sources\n\n- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")})
        out, _, code = self.run_with("check")
        self.assertEqual(code, 0, out)
        self.assertIn("held to a source: 1 judged (0 quotations, 1 check of figures)\n", out)

    def test_lines_with_nothing_to_judge_are_counted_beside_those_waiting_on_a_source(self):
        self.note(NOTE)
        self.run_with("fetch")
        out, _, _ = self.run_with("check")
        self.assertIn("not judged: 1 source text unavailable; 2 lines with nothing the checks judge against a source", out)


if __name__ == "__main__":
    unittest.main()
