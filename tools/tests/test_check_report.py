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



class NothingJudgedAfterAll(Report):
    """#75: a result that holds nothing to a source doesn't count as judged, and the advice names what each line needs."""

    def test_inputs_traced_to_nothing_dont_count_as_judged(self):
        # Nothing has source text, and the worked-out row's inputs are in no row: its warnings judge nothing.
        self.note(f"# Plain\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025 (S1).\n\n## Worked out\n\nCOMPUTED:\n\n"
                  f"- Invented: +12.0% (640.2 against 571.6).\n\n## Sources\n\n- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch")
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1, out + err)
        self.assertIn("held to a source: 0 judged", out)
        self.assertIn(NOTHING_JUDGED, err)
        self.assertIn("2 input not traced", out)

    def test_a_working_from_nowhere_alone_is_told_to_trace_its_inputs(self):
        self.note("# Plain\n\nCOMPUTED:\n\n- Invented: +12.0% (640.2 against 571.6).\n")
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1, out + err)
        self.assertIn(NOTHING_JUDGED, err)
        self.assertNotIn("The notes hold no figure in a row", err)
        self.assertIn("2 inputs of a worked-out figure", err)

    def test_a_row_citing_a_key_with_no_address_is_told_to_give_it_one(self):
        self.note("# Plain\n\n- Revenue was 551.1 in 2025 (S2).\n- Headcount 1,757 at year end.\n\n## Sources\n\n"
                  "- **S2.** Order book update, not yet found.\n")
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1, out + err)
        self.assertIn(NOTHING_JUDGED, err)
        self.assertIn("1 cites a key that no Sources entry gives an address for", err)
        self.assertIn("1 cites no source", err)

    def test_a_period_written_like_a_key_isnt_taken_for_one(self):
        # Q4 is written as a key is, but no Sources list names it, so the row cites nothing.
        self.note("# Plain\n\n- Revenue was 551.1 in Q4.\n")
        _, err, code = self.run_with("check")
        self.assertEqual(code, 1)
        self.assertIn("1 cites no source", err)
        self.assertNotIn("gives an address for", err)

    def test_a_page_with_an_empty_body_says_to_try_again_or_gather_it_by_hand(self):
        self.run_with("fetch", pages={ANNUAL: (200, b""), ORDERS: (200, b"<html><script>render()</script></html>")})
        out, err, code = self.run_with("check")
        self.assertEqual(code, 1)
        lines = (out + err).splitlines()
        empty = next(line for line in lines if ANNUAL in line)
        self.assertIn("empty", empty)
        self.assertIn(f"{identity.SLUG} fetch --retry-failed", empty)
        self.assertIn(f"{identity.SLUG} import-text", empty)
        scripted = next(line for line in lines if ORDERS in line)
        self.assertIn(f"{identity.SLUG} import-text", scripted)
        self.assertNotIn("--retry-failed", scripted)


class CountedOnce(Report):
    """#75: the lines with nothing to judge are the ones a reader holds to a source: not a table's header, a lead-in
    to the rows below it, or the second line of a paragraph wrapped in the file."""

    def test_headers_lead_ins_and_wrapped_lines_arent_counted(self):
        self.note(f"# Clean\n\nIntro prose that wraps\nonto a second line, and says nothing a source could hold.\n\n"
                  f"## Results (S1)\n\n| Item | 2025 |\n|---|---|\n| Revenue, $M | 551.1 |\n\n"
                  f"Revenue, as the report gives it:\n\n- Revenue was 551.1 in 2025 (S1).\n\n"
                  f"## Sources\n\n- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")})
        out, _, code = self.run_with("check")
        self.assertEqual(code, 0, out)
        self.assertIn("; 1 line with nothing the checks judge against a source", out)

    def test_a_working_with_an_input_traced_to_nothing_isnt_a_line_with_nothing_to_judge(self):
        # Its inputs were looked for, and one wasn't found: that's a warning about the line, not a line left unread.
        self.note(f"# Clean\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025 (S1).\n\n## Worked out\n\nCOMPUTED:\n\n"
                  f"- Revenue change: -3.7% (551.1 against 572.5).\n\n## Sources\n\n- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")})
        out, _, code = self.run_with("check")
        self.assertIn("input not traced", out)
        self.assertIn("held to a source: 1 judged (0 quotations, 1 check of figures)\n", out)

    def test_a_bullet_wrapped_onto_a_second_line_is_one(self):
        self.note(f"# Clean\n\n## Results (S1)\n\n- Revenue was 551.1\n  in 2025 (S1).\n\n## Sources\n\n"
                  f"- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")})
        out, _, code = self.run_with("check")
        self.assertEqual(code, 0, out)
        self.assertIn("held to a source: 1 judged (0 quotations, 1 check of figures)\n", out)

    def test_a_line_of_prose_after_a_blank_is_a_paragraph_of_its_own(self):
        self.note(f"# Clean\n\nOne paragraph.\n\nAnother paragraph.\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025 (S1).\n\n"
                  f"## Sources\n\n- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")})
        out, _, _ = self.run_with("check")
        self.assertIn("; 2 lines with nothing the checks judge against a source", out)


WORKING = f"""# Clean

## Results (S1)

- Revenue was 551.1 in 2025 (S1).
- Change: -3.7% (551.1 against 572.5).

## Sources

- **S1.** Annual report. {ANNUAL}
"""


class SaysWhatIsLeft(Report):
    """#75: what `check` counts but doesn't judge is named, with what to do about it."""

    def test_a_working_not_recomputed_is_named_with_the_fix(self):
        self.note(WORKING)
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025 against 572.5, a change of -3.7%.</p>")})
        out, _, _ = self.run_with("check")
        self.assertIn("arithmetic  1 not recomputed", out)
        self.assertIn("Not recomputed (1):", out)
        named = next(line for line in out.splitlines() if "01_note.md:6" in line)
        self.assertIn("-3.7%", named)
        self.assertIn("COMPUTED", named)

    def test_a_working_whose_inputs_are_traced_is_counted_as_one_with_them(self):
        self.note(f"# Clean\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025 against 572.5 in 2024 (S1).\n\n## Worked out\n\n"
                  f"COMPUTED:\n\n- Revenue change: -3.7% (551.1 against 572.5).\n\n## Sources\n\n- **S1.** Annual report. {ANNUAL}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025 against 572.5 in 2024.</p>")})
        out, _, _ = self.run_with("check")
        self.assertIn("1 with inputs traced", out)
        self.assertNotIn("1 inputs traced", out)

    def test_the_strict_list_says_which_checks_it_counts(self):
        self.note(f"# Clean\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025 (S1).\n- Staff were 1,757 (S2).\n\n## Sources\n\n"
                  f"- **S1.** Annual report. {ANNUAL}\n- **S2.** Orders. {ORDERS}\n")
        self.run_with("fetch", pages={ANNUAL: (200, b"<p>Revenue was 551.1 in 2025.</p>")})
        out, _, code = self.run_with("check", "--strict")
        self.assertEqual(code, 1)
        self.assertIn("not judged: 1 source text unavailable", out)
        self.assertIn("Not judged (2: 1 of citations, 1 of numbers):", out)


class FetchSays(Report):
    def test_a_first_fetch_that_only_failed_doesnt_speak_of_refusals(self):
        out, err, _ = self.run_with("fetch")
        self.assertIn("fetched 0, failed 2", out)
        self.assertNotIn("refuse", err)
        self.assertIn("--retry-failed", err)
        self.assertIn("import-text", err)


class Figures(Report):
    """#75: `figures` says what stands between each source and its text, and counts its findings once."""

    def test_a_source_that_failed_earlier_isnt_told_to_be_fetched(self):
        self.run_with("fetch", pages={ORDERS: (200, b"<p>The order book stood at $95.4M, $67.5M due within a year.</p>")})
        out, err, _ = self.run_with("figures")
        self.assertNotIn(f"Run `{identity.SLUG} fetch`,", err)
        self.assertIn(ANNUAL, err)
        self.assertIn(f"{identity.SLUG} fetch --retry-failed", err)

    def test_a_source_not_fetched_yet_is_told_to_be(self):
        self.run_with("sources")
        _, err, _ = self.run_with("figures")
        self.assertIn(f"`{identity.SLUG} fetch`", err)
        self.assertIn(ANNUAL, err)

    def test_a_rerun_counts_the_figures_not_confirmed_once(self):
        pages = {ANNUAL: (200, b"<p>Revenue 551.1 against 572.5, margin 41.2% and 44.9%, staff 1,757 and 1,820.</p>"),
                 ORDERS: (200, b"<p>The order book stood at $95.4M.</p>")}
        self.run_with("fetch", pages=pages)
        self.run_with("figures")
        out, _, _ = self.run_with("figures")
        self.assertEqual(out.count("figures not confirmed"), 1, out)
        self.assertRegex(out, r"\d+ unchanged since the last run (isn't|aren't) listed; --all lists (it|them)")


if __name__ == "__main__":
    unittest.main()
