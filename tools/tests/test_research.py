"""Tests for the research checks: citations, quotations, arithmetic and the assay's number check. Each test works on a
copy of the fictional example with a note of its own added, and sources answered by a stand-in for the network."""
import csv
import shutil
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, run_cli

from assay import numbers as assay_numbers
from drillcore import citations, record, research, sourcedb, workspace

ANNUAL = "https://example.com/northbridge/annual-2025.html"
ORDERS = "https://example.com/northbridge/orders.html"
ANNUAL_PAGE = """<html><head><title>Annual Report 2025</title></head><body>
<h1>Northbridge Robotics</h1><p>In thousands of dollars.</p>
<table><tr><th>Revenue</th><td>551,102</td><td>572,514</td></tr></table>
<p>“We shipped our 1,000th robot,” the chief executive said. Revenue fell in 2025.</p>
<p>Operating loss was (12,400) thousand.</p>
<p>Legal and other expenses rose.</p>
<p>ORDER BOOK REVIEW</p></body></html>""".encode()
ORDERS_PAGE = b"Order book update. Order book 95.4 million, 67.5 million due."

NOTE = """# Checks

Fictional, for the tests.

## 1. Quotes and figures (S1)

| Item | 2025 | Source |
|---|---|---|
| Revenue, $M | 551.1 | S1 |
| A figure no source holds | $999.9M | S1 |
| Operating loss | $(12,400) thousand | S1 |

- The chief executive said "We shipped our 1,000th robot." (S1)
- He said “we shipped ... robot” (S1).
- The release calls it "legal and other expenses" (S1).
- The release says "Order Book Review" (S1).
- The release says "we sold more robots than ever" (S1).
- The order book stood at $95.4M on 3 March 2026 (S2).
- In 9M 2025 the order book was steady (S2).
- A key listed without an address: S3. A key listed nowhere: S9. A printer model: F370.

Prose that names no key of its own, quoting "a phrase" all the same.

The same order book is in the other note (file 01 sources S2).

## 2. Worked out

COMPUTED from the table above:

- Sum: 150.4 + 43.2 = $193.6 million.
- Chained: 6.063 x 1.21 = 7.34, and 7.34 x 1.335 = 9.79.
- Wrong: 12 + 8 = 21 transactions.
- Range, then a sum: 2013-2015 = 11 + 9 + 4 = 24 transactions.
- Labels, then a sum: 2022 + 2023 = 498.8 + 112.9 = $611.7M.
- Growth: 6.063 / 5.165 = +17.4%.
- Revenue change about -3.7% from 551.1 and 572.5.

| Measure | Result | Arithmetic |
|---|---|---|
| Revenue change | -3.7% | (551.1 - 572.5) / 572.5 |
| Share of revenue | 31.0% | R&D / revenue |

## Sources

- **S1.** Northbridge Robotics. 2026. *Annual Report 2025.* https://example.com/northbridge/annual-2025.html
- **S2.** Northbridge Robotics. 2026. "Order book update." https://example.com/northbridge/orders.html
- **S3.** A report not yet found.
"""


class Checked(unittest.TestCase):
    """A copy of the example with the note above added, its sources fetched from stand-ins, and the checks run."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve() / "ws"
        shutil.copytree(CODE_ROOT / "example", root, ignore=shutil.ignore_patterns("data"))
        (root / "research" / "02_checks.md").write_text(NOTE, encoding="utf-8")
        self.ws = workspace.Workspace(root, "test")
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)

    def fetch(self, pages=None):
        pages = {ANNUAL: ANNUAL_PAGE, ORDERS: ORDERS_PAGE} if pages is None else pages

        def get(url):
            body = pages.get(url)
            return (200, "text/html", url, body, None) if body else (404, "", url, b"", "HTTP 404")
        sourcedb.record_sources(self.ws, self.con)
        sourcedb.fetch(self.ws, self.con, get=get, say=lambda _: None)

    def results(self, check, pages=None):
        self.fetch(pages)
        return [r for r in research.run(self.ws, self.con) if r.check == check and r.note == "02_checks.md"]

    def by_item(self, check, pages=None):
        return {r.item: (r.status, r.detail) for r in self.results(check, pages)}


class Lines(Checked):
    def test_each_line_knows_its_section_its_keys_and_whether_it_was_worked_out(self):
        self.fetch()
        read = [line for line in sourcedb.note_lines(self.ws, self.con) if line.note == "02_checks.md"]
        line = lambda start: next(found for found in read if found.text.startswith(start))
        self.assertEqual((line("| Revenue").keys, line("| Revenue").basis, line("| Revenue").kind), (("S1",), "row", "row"))
        self.assertEqual(line("- The order book stood").keys, ("S2",))
        self.assertEqual((line("Prose that names").keys, line("Prose that names").basis), (("S1",), "section"))
        self.assertEqual(line("Prose that names").kind, "prose")
        self.assertTrue(line("- Sum:").worked_out)
        self.assertTrue(line("| Share of revenue").worked_out)  # The prose above the table says so.
        self.assertFalse(line("| Revenue").worked_out)
        self.assertEqual(line("- **S1.**").section, "sources")
        self.assertEqual(line("## 2. Worked out").kind, "heading")
        self.assertNotIn("|---|---|---|", [found.text for found in read])

    def test_a_key_written_on_the_row_replaces_the_headings_even_with_no_address(self):
        self.fetch()
        read = [line for line in sourcedb.note_lines(self.ws, self.con) if line.note == "02_checks.md"]
        row = next(found for found in read if found.text.startswith("- A key listed without an address"))
        # S3 is listed without an address and S9 not listed at all; F370 isn't shaped like this note's keys.
        self.assertEqual((row.keys, row.basis), (("S3", "S9"), "row"))


class Citations(Checked):
    def cited(self, pages=None):
        """The results for each key a line cites, leaving out those about a Sources entry."""
        return [r for r in self.results("citations", pages) if r.status in ("resolves", "unresolved")]

    def test_every_key_a_line_cites_has_an_address(self):
        found = {}
        for r in self.cited():
            found.setdefault(r.item, set()).add((r.status, r.detail))
        self.assertEqual(found["S1"], {("resolves", "1 address(es)")})
        self.assertEqual(found["S3"], {("unresolved", "the Sources list names it without an address")})
        self.assertEqual(found["S9"], {("unresolved", "no Sources list this note can use names it")})
        self.assertNotIn("F370", found)  # Not shaped like this note's keys.
        self.assertIn(("resolves", "1 address(es) in 01_northbridge.md"), found["S2"])

    def test_a_sources_list_is_not_read_for_citations_but_its_entries_are_checked(self):
        results = self.results("citations")
        sources_section = set(range(NOTE.splitlines().index("## Sources") + 1, len(NOTE.splitlines()) + 1))
        self.assertFalse({r.line_no for r in results if r.status in ("resolves", "unresolved")} & sources_section)
        # What `drillcore citations` says of the list itself: S3's entry gives no address.
        entries = [(r.status, r.line_no, r.item, r.verdict) for r in results if r.status not in ("resolves", "unresolved")]
        self.assertEqual(entries, [("no_url", NOTE.splitlines().index("- **S3.** A report not yet found.") + 1, "S3", research.FAIL)])

    def test_a_source_not_yet_fetched_isnt_judged_here_but_is_an_error_for_the_citations_command(self):
        sourcedb.record_sources(self.ws, self.con)
        results = [r for r in research.run(self.ws, self.con) if r.check == "citations" and r.note == "02_checks.md"]
        unfetched = {(r.status, r.verdict) for r in results if r.item in ("S1", "S2") and r.status not in ("resolves", "unresolved")}
        self.assertEqual(unfetched, {("not_fetched", research.NOT_JUDGED)})
        cited = [r.status for r in results if r.item == "S1" and r.status in ("resolves", "unresolved")]
        self.assertEqual(set(cited), {"resolves"})  # It has an address all the same.
        self.assertIn("not_fetched", {f.kind for f in citations.check(self.ws, self.con) if f.severity == "error"})

    def test_an_entry_nothing_cites_is_a_warning(self):
        note = self.ws.root / "research" / "02_checks.md"
        note.write_text(NOTE.replace("A key listed without an address: S3.", "A key listed without an address."), encoding="utf-8")
        unused = [(r.item, r.verdict) for r in self.results("citations") if r.status == "unused"]
        self.assertEqual(unused, [("S3", research.WARN)])


class Quotations(Checked):
    def test_a_quotation_must_appear_word_for_word_in_a_source_it_cites(self):
        found = self.by_item("quotations")
        self.assertEqual(found["We shipped our 1,000th robot."], ("exact", ANNUAL))  # A full stop inside the mark is fine.
        self.assertEqual(found["we shipped ... robot"][0], "exact")  # Each side of an ellipsis, in order.
        self.assertEqual(found["legal and other expenses"][0], "exact")  # The first letter's case may change.
        self.assertEqual(found["we sold more robots than ever"][0], "not_in_source")
        self.assertNotIn("capital letters", found["we sold more robots than ever"][1])
        self.assertEqual(found["Order Book Review"][0], "not_in_source")
        self.assertIn("capital letters are ignored", found["Order Book Review"][1])

    def test_a_quotation_isnt_judged_without_a_source_to_judge_it_by(self):
        found = self.by_item("quotations", pages={})
        self.assertEqual(found["We shipped our 1,000th robot."][0], "source_text_unavailable")
        self.assertEqual(research.VERDICT["source_text_unavailable"], research.NOT_JUDGED)

    def test_a_quotation_of_a_document_the_workspace_says_isnt_a_source_isnt_judged(self):
        (self.ws.root / "research" / "03_brief.md").write_text(
            "# Against the brief\n\n| Brief said | What the report shows | Source |\n|---|---|---|\n"
            '| "sales doubled" | "Revenue fell in 2025" | S1 |\n| Sales "doubled" again | "Sales doubled" | S1 |\n\n'
            'The brief calls it "a record year". The report says "Revenue fell in 2025" (S1). A note says "a record year" (S1).\n'
            'Revenue fell (the brief has it up); the report calls it "Revenue fell in 2025" (S1).\n\n'
            f"## Sources\n\n- **S1.** Annual report. {ANNUAL}\n", encoding="utf-8")
        self.fetch()

        def statuses():
            return [(r.item, r.status) for r in research.run(self.ws, self.con) if r.check == "quotations" and r.note == "03_brief.md"]
        self.assertNotIn("quotes_a_non_source", {status for _, status in statuses()})  # Without the setting, all judged.
        config = self.ws.config_path
        config.write_text(config.read_text(encoding="utf-8") + '\n[check.quotations]\nnot_sources = ["brief"]\n', encoding="utf-8")
        self.assertEqual(statuses(), [
            ("sales doubled", "quotes_a_non_source"),  # In the column headed by the brief.
            ("Revenue fell in 2025", "exact"),  # The next column on the same row is still judged.
            ("doubled", "quotes_a_non_source"),
            ("Sales doubled", "not_in_source"),
            ("a record year", "quotes_a_non_source"),  # In the sentence that names the brief.
            ("Revenue fell in 2025", "exact"),
            ("a record year", "not_in_source"),  # A sentence later, it's the note's own claim again.
            ("Revenue fell in 2025", "exact"),  # And so after a semicolon.
        ])
        self.assertEqual(research.VERDICT["quotes_a_non_source"], research.NOT_JUDGED)


OWN_KEYS = f"""# Own keys

## Rivals (S1)

- Rival revenue was $812.4M in 2025 (S3).
- The rival's report says "Revenue fell in 2025" (S3).
- Revenue was 551.1 in 2025 (S3, S1).
- Another rival's revenue was $812.4M (S9).
- In Q3 revenue was 551.1, as above.

## Unaddressed (S3)

- Revenue was $812.4M in 2025.

## Sources

- **S1.** Northbridge Robotics. 2026. *Annual Report 2025.* {ANNUAL}
- **S3.** See the annual report.
"""


class OwnKeys(Checked):
    """A key written on a row is the row's, in place of its heading's, even when that key has no address (#26)."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_own.md").write_text(OWN_KEYS, encoding="utf-8")

    def at(self, start):
        return OWN_KEYS.splitlines().index(next(line for line in OWN_KEYS.splitlines() if line.startswith(start))) + 1

    def own(self, check):
        return [r for r in research.run(self.ws, self.con) if r.check == check and r.note == "03_own.md"]

    def test_a_rows_figures_arent_judged_against_its_headings_source_when_its_own_has_no_address(self):
        self.fetch()
        found = {(r.line_no, r.status): r for r in self.own("numbers")}
        self.assertEqual(sorted(found), [(self.at("- Rival revenue"), "no_source_key"), (self.at("- Revenue was 551.1"), "supported"),
                                         (self.at("- Another rival"), "no_source_key"), (self.at("- In Q3"), "supported"),
                                         (self.at("- Revenue was $812.4M"), "no_source_key")])
        rival = found[(self.at("- Rival revenue"), "no_source_key")]
        self.assertEqual(rival.keys, ("S3",))
        self.assertEqual(rival.verdict, research.NOT_JUDGED)
        self.assertIn("S3", rival.detail)
        self.assertIn("no address", rival.detail)
        self.assertIn("no address", found[(self.at("- Revenue was $812.4M"), "no_source_key")].detail)
        self.assertEqual(found[(self.at("- Another rival"), "no_source_key")].keys, ("S9",))
        self.assertEqual(found[(self.at("- In Q3"), "supported")].keys, ("S1",))  # A quarter isn't a key.
        # The failure is the citation's alone.
        failed = {(r.check, r.line_no) for r in research.run(self.ws, self.con) if r.note == "03_own.md" and r.verdict == research.FAIL}
        self.assertEqual({check for check, _ in failed}, {"citations"})

    def test_a_quotation_isnt_looked_for_in_the_headings_source_when_its_rows_key_has_no_address(self):
        self.fetch()
        quoted = [(r.line_no, r.status, r.keys) for r in self.own("quotations")]
        self.assertEqual(quoted, [(self.at("- The rival's report"), "no_source_key", ("S3",))])
        self.assertIn("no address", self.own("quotations")[0].detail)

    def test_figures_says_so_too(self):
        self.fetch()
        sourcedb.check_figures(self.ws, self.con)
        rows = self.con.execute("SELECT line_no, source_keys, key_basis, status, detail FROM note_figures"
                                " WHERE note_file='03_own.md' AND number_text='812.4' ORDER BY line_no").fetchall()
        self.assertEqual([row[:4] for row in rows], [(self.at("- Rival revenue"), "S3", "row", "no_source_key"),
                                                     (self.at("- Another rival"), "S9", "row", "no_source_key"),
                                                     (self.at("- Revenue was $812.4M"), "S3", "section", "no_source_key")])
        self.assertIn("no address", rows[0][4])


class Arithmetic(Checked):
    def test_worked_out_figures_recompute_from_their_inputs(self):
        found = {r.item: (r.status, r.detail) for r in self.results("arithmetic") if r.item}
        self.assertEqual(found["150.4 + 43.2 = $193.6 million"][0], "recomputes")  # The result alone states the unit.
        self.assertEqual(found["6.063 x 1.21 = 7.34"][0], "recomputes")
        self.assertIn("within the rounding of its inputs", found["7.34 x 1.335 = 9.79"][1])
        self.assertEqual(found["12 + 8 = 21"], ("does_not_recompute", "computes to 20, not 21"))
        self.assertEqual(found["11 + 9 + 4 = 24"][0], "recomputes")
        self.assertEqual(found["498.8 + 112.9 = $611.7M"][0], "recomputes")
        self.assertNotIn("2022 + 2023 = 498.8 + 112.9", found)  # Labels added up aren't an equation.
        self.assertEqual(found["6.063 / 5.165 = +17.4%"], ("recomputes", "recomputes as a change: 17.3863%"))
        self.assertEqual(found["(551.1 - 572.5) / 572.5 = -3.7%"][0], "recomputes")  # From a Result and an Arithmetic column.

    def test_a_working_on_a_row_not_marked_as_worked_out_is_said_to_be_not_recomputed_never_failed(self):
        (self.ws.root / "research" / "03_unmarked.md").write_text(
            "# Unmarked\n\n## Worked out\n\n- Growth: +6.9% (812.4 against 760.9).\n", encoding="utf-8")
        self.fetch()
        found = [r for r in research.run(self.ws, self.con) if r.check == "arithmetic" and r.note == "03_unmarked.md"]
        self.assertEqual([(r.line_no, r.status, r.item, r.verdict) for r in found],
                         [(5, "not_recomputed", "+6.9% (812.4 against 760.9)", research.NOT_JUDGED)])
        self.assertIn("COMPUTED", found[0].detail)
        # A notice, by the notes' own say-so, so even a strict run doesn't hold it open.
        self.assertIn("not_recomputed", research.DECLARED)

    def test_worked_out_figures_whose_arithmetic_cant_be_read_are_reported_not_guessed(self):
        unread = [r.row_text for r in self.results("arithmetic") if r.status == "not_parsed"]
        self.assertEqual(unread, ["- Revenue change about -3.7% from 551.1 and 572.5.", "| Share of revenue | 31.0% | R&D / revenue |"])
        self.assertEqual(research.VERDICT["not_parsed"], research.NOT_JUDGED)


class SharesInWords(Checked):
    """A share claimed in words, "half of", is one a source usually gives as a figure (49.6%, 1,204 of 2,410), which
    the check can't tie to the words. It isn't found as written, but that's no sign it's wrong: a warning, read by hand.
    A multiple that isn't a share, "doubled", fails as before."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "02_checks.md").write_text(NOTE.replace(
            "- In 9M 2025 the order book was steady (S2).",
            "- Half of the order book falls due within a year (S2).\n- A third of staff work in research (S2).\n"
            "- The order book doubled in 2025 (S2)."), encoding="utf-8")

    def test_a_share_in_words_is_a_warning_and_a_multiple_still_fails(self):
        found = self.by_item("numbers")
        self.assertEqual(found["Half of"][0], "share_in_words")
        self.assertEqual(research.VERDICT["share_in_words"], research.WARN)
        self.assertIn("by hand", found["Half of"][1])
        self.assertEqual(found["A third of"][0], "share_in_words")
        self.assertEqual(found["doubled"][0], "not_in_source")
        self.assertNotIn("multiple half of", found["Half of"][1])  # Said as the note writes it.


class Numbers(Checked):
    def test_each_row_is_judged_by_the_assay_against_the_sources_it_cites(self):
        found = {r.item: (r.status, r.detail) for r in self.results("numbers") if r.status == "not_in_source"}
        self.assertEqual(list(found), ["$999.9M"])
        self.assertEqual(found["$999.9M"][1], "number 999900000: absent from the cited source text")
        passed = [r.row_text for r in self.results("numbers") if r.status == "supported"]
        self.assertIn("| Revenue, $M | 551.1 | S1 |", passed)  # At the filing's scale, in thousands.
        self.assertIn("| Operating loss | $(12,400) thousand | S1 |", passed)  # An accounting negative keeps its scale.
        self.assertIn("- The order book stood at $95.4M on 3 March 2026 (S2).", passed)  # The date isn't a figure.

    def test_what_isnt_a_measurement_is_set_aside_by_the_assays_policy(self):
        def kinds(text):
            return [kind for kind, _, _ in assay_numbers.not_measured(text, research.POLICY)]
        self.assertEqual(kinds("9M 2025 on 2026-07-28, 3 March 2026 and July 13, 2023"), ["period", "year", "date", "date", "date"])
        self.assertEqual(kinds("Regulation (EU) 2024/1781; CAS 75980-60-8 (million yen)"), ["identifier", "identifier", "unit label"])
        self.assertEqual(kinds("$(103,567) thousand and 2,024 units"), ["negative"])

    def test_rows_without_a_source_or_its_text_arent_judged(self):
        statuses = {r.status for r in self.results("numbers", pages={}) if not r.status.startswith("input")}
        self.assertEqual(statuses, {"source_text_unavailable"})
        worked = {r.status for r in self.results("numbers") if "150.4" in r.row_text}
        # A worked-out row's figures are the arithmetic check's; only the inputs its working starts from are traced.
        self.assertEqual(worked, {"input_not_traced"})

    def test_a_figure_in_cents_is_the_sources_figure_in_whole_units(self):
        # 62 cents is the source's $0.62, and the note's $0.30 the source's 30 cents (#74).
        page = b"<html><body><p>The board proposes a final dividend of $0.62 per share, and $1.25 in all.</p><p>An interim dividend of 30 cents was paid.</p></body></html>"
        rows = {"- The proposed dividend is 62 cents per share (S1).": "supported", "- In all, 125 cents (S1).": "supported",
                "- The interim dividend was $0.30 (S1).": "supported", "- The proposed dividend is 63 cents per share (S1).": "not_in_source",
                "- The interim dividend was $0.31 (S1).": "not_in_source",
                # A figure in cents is matched at its own scale only, and never as whole units written so (#78).
                "- The interim dividend was $30 (S1).": "not_in_source", "- In all, $300,000 (S1).": "not_in_source",
                "- Staff: 300 (S1).": "not_in_source",
                "- In all, 125,000 cents (S1).": "not_in_source"}
        note = "# Cents\n\n## 1. Dividends (S1)\n\n" + "\n".join(rows) + f"\n\n## Sources\n\n- **S1.** Northbridge. 2026. *Report.* {ANNUAL}\n"
        (self.ws.root / "research" / "02_checks.md").write_text(note, encoding="utf-8")
        judged = {r.row_text: r.status for r in self.results("numbers", {ANNUAL: page})}
        self.assertEqual(judged, rows)
        missed = next(r for r in self.results("numbers", {ANNUAL: page}) if r.status == "not_in_source")
        self.assertEqual(missed.item, "63 cents")

    def test_a_miss_says_what_the_looser_test_makes_of_it(self):
        sources = research.Sources(self.ws, self.con)
        finding = research.Finding("numbers", "number", "4900000", "$4.9M", 0, 5)
        pages = {"scale": "Investments 4,912 (in thousands).", "kind": "Margin 4.9%.", "chinese": "收入" * 60 + " 49",
                 "absent": "Nothing to see."}
        for name, text in pages.items():
            sources._text[name] = text
        why = {name: research.why_missing(finding, [name], sources) for name in pages}
        self.assertIn("measured policy shifts scale only for a figure written to 3", why["scale"])
        self.assertIn("digits are in the cited source", why["kind"])
        self.assertIn("in Chinese", why["chinese"])
        self.assertEqual(why["absent"], "absent from the cited source text")


LABELLED_PAGE = ("<html><body><p>Revenue was $551.1 million, against $572.5 million.</p><p>Net loss was $12.4 million.</p>"
                 f"<p>{'Nothing else of note happened here. ' * 12}</p><p>Cash at year end was $45.0 million. "
                 "The company opened 3 plants.</p></body></html>").encode()
LABELLED = f"""# Labelled

## 1. Results (S1)

- Revenue was $551.1M (S1).
- Net income was $12.4M (S1).
- Cash at year end was $45.0M (S1).
- Debt stood at $12.4M (S1).
- Northbridge opened 3 plants (S1).

| Region | Revenue |
|---|---|
| North | 572.5 |

## Sources

- **S1.** Northbridge Robotics. 2026. *Annual Report 2025.* {ANNUAL}
- **S2.** Northbridge Robotics. 2026. "Order book update." {ORDERS}
"""


class Labelled(Checked):
    """A figure the source holds, but said there of something else."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "02_checks.md").write_text(LABELLED, encoding="utf-8")

    def warned(self):
        return {(r.row_text, r.item) for r in self.results("numbers", {ANNUAL: LABELLED_PAGE}) if r.status == "not_near_label"}

    def test_a_figure_far_from_every_word_its_row_names_is_a_warning(self):
        # The source gives $12.4 million as a net loss: neither "income" nor "debt" is anywhere near it.
        self.assertEqual(self.warned(), {("- Net income was $12.4M (S1).", "$12.4M"), ("- Debt stood at $12.4M (S1).", "$12.4M")})

    def test_a_row_word_near_the_figure_a_short_figure_or_a_header_word_is_enough(self):
        rows = {row for row, _ in self.warned()}
        self.assertNotIn("- Revenue was $551.1M (S1).", rows)
        self.assertNotIn("- Cash at year end was $45.0M (S1).", rows)  # Far from the rest of the page, but by "cash".
        self.assertNotIn("- Northbridge opened 3 plants (S1).", rows)  # A figure of one digit stands everywhere.
        self.assertNotIn("| North | 572.5 |", rows)  # The table's header says it's revenue.

    def test_an_abbreviation_binds_a_draft_to_the_notes_but_isnt_looked_for_in_a_source(self):
        self.assertEqual(research.describing_words("R&D, M&A and P&L costs, but not r&d or AT&Tx"),
                         {"costs": "costs", "r&d": "R&D", "m&a": "M&A", "p&l": "P&L"})
        self.assertEqual(research.label_words("R&D, M&A and P&L costs"), {"costs": "costs"})
        # A filing spells it out, "Research and development", so a row whose only describing word is R&D isn't judged
        # for words beside its figure, as before.
        page = (f"<html><body><p>Research and development was $64.2 million.</p><p>{'Nothing else of note happened here. ' * 12}"
                "</p></body></html>").encode()
        (self.ws.root / "research" / "02_checks.md").write_text(
            LABELLED.replace("- Revenue was $551.1M (S1).", "- R&D, net: $64.2M (S1)."), encoding="utf-8")
        warned = {r.row_text for r in self.results("numbers", {ANNUAL: page}) if r.status == "not_near_label"}
        self.assertNotIn("- R&D, net: $64.2M (S1).", warned)

    def test_headcount_is_near_employees_as_whole_words(self):
        # "Headcount" and "employees" name one measure, so a row's headcount beside a source's employees isn't warned of.
        filler = "Nothing else of note happened here. " * 12

        def warned_of(row, said):
            # Each page is fetched afresh.
            self.con.execute("DELETE FROM fetches")
            self.con.execute("DELETE FROM documents")
            self.con.commit()
            page = f"<html><body><p>{said}</p><p>{filler}</p></body></html>".encode()
            (self.ws.root / "research" / "02_checks.md").write_text(LABELLED.replace("- Revenue was $551.1M (S1).", row), encoding="utf-8")
            return row in {r.row_text for r in self.results("numbers", {ANNUAL: page}) if r.status == "not_near_label"}
        rows = {"- Headcount at year end: 2,310 (S1).": "headcount", "- Employees at year end: 2,310 (S1).": "staff",
                "- Staff at year end: 2,310 (S1).": "workforce"}
        for row, word in rows.items():
            for said in ("The group had 2,310 employees.", f"Its {word} was 2,310."):
                with self.subTest(row=row, said=said):
                    self.assertFalse(warned_of(row, said))
        # Only whole words count: "employment" and "employer" are other measures.
        for said in ("Employment costs were 2,310.", "The employer paid 2,310."):
            with self.subTest(said=said):
                self.assertTrue(warned_of("- Headcount at year end: 2,310 (S1).", said))

    def test_a_source_is_read_once_and_holds_what_the_assay_says_it_holds(self):
        text = LABELLED_PAGE.decode() + RELEASE_PAGE.decode() + LAKESIDE_PAGE.decode() + " 9M 2025, (12,400) and 3x."
        found = assay_numbers.quantities(text, research.POLICY)
        self.assertEqual(research.evidence_of(found), assay_numbers.evidence(text, policy=research.POLICY))

    def test_the_warning_is_a_warning_and_a_waiver_accepts_it(self):
        found = [r for r in self.results("numbers", {ANNUAL: LABELLED_PAGE}) if r.status == "not_near_label"]
        self.assertEqual({r.verdict for r in found}, {research.WARN})
        self.assertIn("(Debt)", next(r.detail for r in found if r.row_text.startswith("- Debt")))
        (self.ws.root / "checks" / "waivers.csv").write_text(
            "check,note_file,line_no,item,reason,accepted_by,accepted_on\n"
            "numbers,02_checks.md,,$12.4M,The report gives debt in its notes,A. Researcher,2026-11-11\n", encoding="utf-8")
        found = [r for r in self.results("numbers", {ANNUAL: LABELLED_PAGE}) if r.status == "not_near_label"]
        self.assertEqual({r.verdict for r in found}, {research.WAIVED})


BOUND_PAGE = b"""<html><body>
<p>Capital expenditure was $43.8 million. Long-term debt was $450.0 million at both dates.</p>
<p>(in thousands, except per share amounts)</p>
<table><tr><th></th><th>2025</th><th>2024</th></tr>
<tr><td>Net revenue</td><td>1,284,617</td><td>1,197,342</td></tr>
<tr><td>Operating income</td><td>168,739</td><td>144,199</td></tr>
<tr><td>Diluted earnings per share</td><td>2.14</td><td>1.98</td></tr>
</table>
<p>Cash was $214.6 million at December 31, 2025, compared with $187.3 million at December 31, 2024.</p>
<p>Fiscal 2024 orders were $377.9 million.</p>
<p>Third quarter 2025 bookings were $512.6 million.</p>
<p>The plant has 2,315 robots.</p>
<p>Segment sales ($ millions)</p>
<table><tr><th></th><th>2025</th><th>2024</th></tr>
<tr><td>North</td><td>640.2</td><td>640.2</td></tr>
</table>
</body></html>"""
BOUND = f"""# Bound

## 1. Results (S1)

| Item, $M | 2025 | 2024 |
|---|---|---|
| Net revenue | 1,284.6 | 1,197.3 |
| Operating income | 168.7 | 144.2 |
| Diluted EPS, $ | 2.14 | 1.98 |
| North sales | 640.2 | 640.2 |

| Wrong, $M | 2025 |
|---|---|
| Net revenue | 1,284,617 |
| Operating income | 144.2 |

- Capital expenditure was $43.8M (S1).
- Capital expenditure, spelled out, was $43.8 million (S1).
- Capital expenditure, at the wrong scale, was $43.8bn (S1).
- Long-term debt, at the wrong scale, was $450.0bn (S1).
- Cash was $214.6M at the end of 2025 (S1).
- Cash, a year out, was $187.3M at the end of 2025 (S1).
- Operating income was $144.2M in 2025 (S1).
- Cash at the start of 2025 was $187.3M (S1).
- Orders in 2025 were $377.9M (S1).
- Bookings in 2024 were $512.6M (S1).
- Robots at the plant: 2,315 in 2026 (S1).
- Robots at the plant: 2.315 thousand (S1).

## Sources

- **S1.** Northbridge Robotics. 2026. *Annual Report 2025.* {ANNUAL}
"""


class Bound(Checked):
    """A figure the source holds is supported only when what the note says it measures, its scale and its period,
    agrees with what the source says of it there (#52, #51)."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "02_checks.md").write_text(BOUND, encoding="utf-8")

    def judged(self):
        found: dict[tuple[str, str], str] = {}
        for r in self.results("numbers", {ANNUAL: BOUND_PAGE}):
            if not r.status.startswith("input"):
                found[r.row_text, r.item] = r.status
        return found

    def statuses(self, row):
        return {status for (text, _), status in self.judged().items() if text == row}

    def test_the_right_digits_at_a_scale_the_source_contradicts_fail(self):
        found = {r.row_text: r for r in self.results("numbers", {ANNUAL: BOUND_PAGE}) if r.status == "wrong_scale"}
        self.assertEqual(set(found), {"- Capital expenditure, at the wrong scale, was $43.8bn (S1).",
                                      "- Long-term debt, at the wrong scale, was $450.0bn (S1).",
                                      "| Net revenue | 1,284,617 |"})
        self.assertEqual({r.verdict for r in found.values()}, {research.FAIL})
        self.assertEqual(found["- Capital expenditure, at the wrong scale, was $43.8bn (S1)."].item, "$43.8bn")
        detail = found["- Capital expenditure, at the wrong scale, was $43.8bn (S1)."].detail
        self.assertIn("43.8 million", detail)
        self.assertIn("billion", detail)
        # A bare cell under a table's "$M" is in millions; the source's table says thousands.
        self.assertIn("thousand", found["| Net revenue | 1,284,617 |"].detail)

    def test_a_scale_the_source_agrees_with_or_doesnt_state_passes(self):
        for row in ("| Net revenue | 1,284.6 | 1,197.3 |",  # Millions, from a table in thousands.
                    "| Diluted EPS, $ | 2.14 | 1.98 |",  # A per-share figure, which a table in thousands excepts.
                    "- Capital expenditure was $43.8M (S1).",
                    "- Capital expenditure, spelled out, was $43.8 million (S1).",
                    "- Robots at the plant: 2.315 thousand (S1)."):  # The source writes 2,315 with no scale.
            self.assertEqual(self.statuses(row), {"supported"}, row)

    def test_a_true_figure_for_another_full_year_fails(self):
        found = {r.row_text: r for r in self.results("numbers", {ANNUAL: BOUND_PAGE}) if r.status == "other_period"}
        self.assertEqual(set(found), {"| Operating income | 144.2 |", "- Operating income was $144.2M in 2025 (S1).",
                                      "- Cash, a year out, was $187.3M at the end of 2025 (S1)."})
        self.assertEqual({r.verdict for r in found.values()}, {research.FAIL})
        self.assertIn("2024", found["| Operating income | 144.2 |"].detail)
        self.assertIn("2025", found["| Operating income | 144.2 |"].detail)

    def test_a_period_that_isnt_plainly_another_full_year_isnt_failed(self):
        for row in ("| Operating income | 168.7 | 144.2 |",  # Each in its own year's column.
                    "| North sales | 640.2 | 640.2 |",  # The same in both years: one place agrees.
                    "- Cash was $214.6M at the end of 2025 (S1).",
                    "- Cash at the start of 2025 was $187.3M (S1).",  # The start of a year is the end of the last.
                    "- Orders in 2025 were $377.9M (S1).",  # A fiscal year may not be the calendar year of its name.
                    "- Bookings in 2024 were $512.6M (S1).",  # A quarter, not a full year (#54).
                    "- Robots at the plant: 2,315 in 2026 (S1)."):  # The source names no period beside it.
            self.assertNotIn("other_period", self.statuses(row), row)
            self.assertNotIn("wrong_scale", self.statuses(row), row)

    def test_a_row_with_a_figure_failed_isnt_also_supported(self):
        self.assertNotIn("supported", self.statuses("| Net revenue | 1,284,617 |"))
        self.assertNotIn("supported", self.statuses("| Operating income | 144.2 |"))

    def test_a_waiver_accepts_either(self):
        (self.ws.root / "checks" / "waivers.csv").write_text(
            "check,note_file,line_no,item,reason,accepted_by,accepted_on\n"
            "numbers,02_checks.md,,$43.8bn,A test of the waiver,A. Researcher,2026-12-14\n"
            "numbers,02_checks.md,,144.2,A test of the waiver,A. Researcher,2026-12-14\n", encoding="utf-8")
        found = [r for r in self.results("numbers", {ANNUAL: BOUND_PAGE}) if r.status in ("wrong_scale", "other_period")]
        self.assertEqual({r.item: r.verdict for r in found if r.item in ("$43.8bn", "144.2")},
                         {"$43.8bn": research.WAIVED, "144.2": research.WAIVED})
        self.assertIn(research.FAIL, {r.verdict for r in found if r.status == "wrong_scale"})  # $450.0bn isn't waived.


# Correct claims an adversarial review found failing the first version of these checks: each must not fail.
ABSTAINS = {
    # A table headed in cents gives its figures bare: 62 there is the note's 62 cents (#78).
    "cents table": ("- The interim dividend for 2025 was 62 cents per share (S1).",
                    "<table><tr><th>Dividend per share (cents)</th><th>2025</th></tr><tr><td>Interim dividend</td><td>62</td></tr></table>"),
    "whole units in cents": ("- The interim dividend for 2025 was $0.30 per share (S1).",
                             "<p>The interim dividend for 2025 was 30 cents per share.</p>"),
    # 62 cents is the source's $0.62 for 2025, not the 62 stores it gives for 2024 (#74).
    "cents": ("- The dividend for 2025 is 62 cents per share (S1).",
              "<p>The company had 62 stores in 2024.</p><p>The dividend for 2025 is $0.62 per share.</p>"),
    "respectively": ("- Revenue was $812.4M in 2025 (S1).",
                     "<p>Revenue was $760.9 million and $812.4 million in 2024 and 2025, respectively.</p>"),
    "above a year": ("- Revenue was $812.4M in 2025 (S1).", "<p>Revenue of $812.4 million was 7% above 2024.</p>"),
    "higher than": ("- Revenue was $812.4M in 2025 (S1).", "<p>Revenue was $812.4 million, 7% higher than 2024.</p>"),
    "growth over": ("- Revenue grew 7.3% in 2025 (S1).", "<p>Revenue grew 7.3% over 2024.</p>"),
    "since": ("- By 2025 Northbridge had invested $450.0M (S1).", "<p>Since 2021 we have invested $450.0 million.</p>"),
    "fourth-quarter": ("- Q4 revenue was $214.3M in 2025 (S1).",
                       "<p>Fourth-quarter revenue was $214.3 million, 8% above 2024.</p>"),
    "change column": ("- Revenue grew 6.8% in 2025 (S1).",
                      "<table><tr><th></th><th>2025</th><th>2024</th><th>% change vs. 2024</th></tr>"
                      "<tr><td>Revenue</td><td>812.4</td><td>760.9</td><td>6.8%</td></tr></table>"),
    "years as rows": ("- Revenue in 2024 was $760.9M (S1).",
                      "<table><tr><th>Year</th><th>Revenue</th></tr><tr><td>2025</td><td>812.4</td></tr>"
                      "<tr><td>2024</td><td>760.9</td></tr><tr><td>2023</td><td>702.0</td></tr></table>"),
    "roll-forward": ("- Goodwill was $450.0M at the end of 2024 (S1).",
                     "<table><tr><th>Goodwill</th><th>2025</th></tr><tr><td>Balance at December 31, 2024</td>"
                     "<td>450.0</td></tr><tr><td>Additions</td><td>12.5</td></tr></table>"),
    "march year end": ("- Provisions were £450.0m at 31 March 2024 (S1).",
                       "<table><tr><th>Provisions</th><th>2025</th></tr><tr><td>At 1 April 2024</td><td>450.0</td></tr>"
                       "</table>"),
    "going into": ("- Cash going into 2025 was $187.3M (S1).",
                   "<table><tr><th>$ millions</th><th>December 31, 2025</th><th>December 31, 2024</th></tr>"
                   "<tr><td>Cash</td><td>214.6</td><td>187.3</td></tr></table>"),
    "brought forward": ("| Item | 2024 |\n|---|---|\n| Cash at year end, $M | 61.7 |",
                        "<table><tr><th></th><th>2025</th></tr><tr><td>Cash b/f</td><td>61.7</td></tr></table>"),
    "split year": ("| Item, £m | 2024/25 |\n|---|---|\n| Revenue | 812.4 |",
                   "<p>Year ended 31 March</p><table><tr><th>£m</th><th>2025</th><th>2024</th></tr>"
                   "<tr><td>Revenue</td><td>812.4</td><td>760.9</td></tr></table>"),
    # Under a split year, "2024/25", a year in the line may be the year it starts or the year it ends (#73).
    "split-year heading": ("### Revenue 2024/25\n\n- Revenue in 2025 was \u00a3812.4m (S1).",
                           "<p>Revenue was \u00a3812.4m in 2024.</p>"),
    "52 weeks": ("| Item, $M | 2025 |\n|---|---|\n| Cash | 214.6 |",
                 "<table><tr><th></th><th>January 3, 2026</th><th>December 28, 2024</th></tr>"
                 "<tr><td>Cash</td><td>214.6</td><td>187.3</td></tr></table>"),
    "double header": ("| Item, $M | 2025 |\n|---|---|\n| Revenue | 590.1 |",
                      "<table><tr><th></th><th>Three months ended</th><th></th><th>Nine months ended</th><th></th></tr>"
                      "<tr><th></th><th>2025</th><th>2024</th><th>2025</th><th>2024</th></tr>"
                      "<tr><td>Revenue</td><td>214.3</td><td>196.2</td><td>618.0</td><td>590.1</td></tr></table>"),
    "row unit": ("- Square footage reached 54.3 million (S1).",
                 "<p>(Dollars in millions)</p><table><tr><th></th><th>2025</th></tr>"
                 "<tr><td>Square footage (in thousands)</td><td>54,321</td></tr></table>"),
    "count in money table": ("- Northbridge had 212K employees (S1).",
                             "<p>(Dollars in millions)</p><table><tr><th></th><th>2025</th></tr>"
                             "<tr><td>Employees</td><td>212,000</td></tr></table>"),
    "glued tables": ("- North sales were $640.2M (S1).",
                     "<p>(in thousands)</p><table><tr><th></th><th>2025</th></tr><tr><td>Revenue</td><td>1,284,617</td>"
                     "</tr></table><table><tr><th>Segment, $ millions</th><th>2025</th></tr>"
                     "<tr><td>North sales</td><td>640.2</td></tr></table>"),
    "per ADS": ("| Item, $M | 2025 |\n|---|---|\n| Diluted earnings per ADS, $ | 2,140 |",
                "<p>(in thousands, except per share amounts)</p><table><tr><th></th><th>2025</th></tr>"
                "<tr><td>Diluted earnings per ADS</td><td>2,140</td></tr></table>"),
    "count label": ("| Item, $M | 2025 |\n|---|---|\n| Subscribers (thousands) | 2,315 |",
                    "<p>(in thousands)</p><table><tr><th></th><th>2025</th></tr>"
                    "<tr><td>Subscribers</td><td>2,315</td></tr></table>"),
    "count under heading": ("### Plants (US$ millions; S1)\n\n| Plant | Robots |\n|---|---|\n| North | 2,315 |",
                            "<p>(in thousands, except where noted)</p><table><tr><th></th><th>2025</th></tr>"
                            "<tr><td>North robots</td><td>2,315</td></tr></table>"),
    # A figure before a comparative in brackets is only known not to be a bare year's that the brackets name (#79).
    "before a comparative": ("| Item, \u00a3m | 2025 | 2024 |\n|---|---|---|\n| Operating profit | 58.4 | 51.7 |",
                             "<p>Operating profit was \u00a358.4m (2024: \u00a351.7m).</p>"),
    "before a comparative at a date": ("| Item, \u00a3m | 2025 |\n|---|---|\n| Net debt | 58.4 |",
                                       "<p>Net debt was \u00a358.4m (30 June 2025: \u00a351.7m).</p>"),
    "before a fiscal comparative": ("| Item, \u00a3m | 2024 |\n|---|---|\n| Revenue | 58.4 |",
                                    "<p>Revenue was \u00a358.4m (FY24: \u00a351.7m).</p>"),
    "before a comparative years back": ("| Item, \u00a3m | 2022 |\n|---|---|\n| Revenue | 58.4 |",
                                        "<p>Revenue was \u00a358.4m (2019: \u00a351.7m).</p>"),
    "before the same figure": ("| Item, \u00a3m | 2024 |\n|---|---|\n| Revenue | 58.4 |",
                               "<p>Revenue was \u00a358.4m (2024: \u00a358.4m).</p>"),
    "before a comparative, for a half": ("| Item, \u00a3m | 2024 |\n|---|---|\n| Revenue | 58.4 |",
                                         "<p>In the six months, revenue was \u00a358.4m (2024: \u00a351.7m).</p>"),
}


class BoundAbstains(Checked):
    """A correct claim the scale and period checks can't read one way only is never failed by them."""

    def test_each_reading_that_could_go_two_ways_passes(self):
        for at, (name, (rows, page)) in enumerate(ABSTAINS.items()):
            with self.subTest(name):
                # A source is fetched once, so each case has an address of its own.
                url = f"https://example.com/northbridge/abstain-{at}.html"
                note = f"# Abstains\n\n## 1. Results (S1)\n\n{rows}\n\n## Sources\n\n- **S1.** Northbridge. 2026. *Report.* {url}\n"
                (self.ws.root / "research" / "02_checks.md").write_text(note, encoding="utf-8")
                judged = self.results("numbers", {url: f"<html><body>{page}</body></html>".encode()})
                self.assertTrue(judged and all(r.keys == ("S1",) for r in judged))
                self.assertEqual([(r.item, r.status, r.detail) for r in judged if r.status in ("wrong_scale", "other_period")], [])


class BeforeAComparative(Checked):
    """A figure directly before a comparative for a bare year, "\u00a358.4m (2024: \u00a351.7m)", isn't that year's (#79)."""

    def test_a_swapped_row_fails_in_both_cells(self):
        url = "https://example.com/northbridge/swapped.html"
        rows = "| Item, \u00a3m | 2025 | 2024 |\n|---|---|---|\n| Operating profit | 51.7 | 58.4 |"
        note = f"# Swapped\n\n## 1. Results (S1)\n\n{rows}\n\n## Sources\n\n- **S1.** Northbridge. 2026. *Report.* {url}\n"
        (self.ws.root / "research" / "02_checks.md").write_text(note, encoding="utf-8")
        page = "<html><body><p>Operating profit was \u00a358.4m (2024: \u00a351.7m).</p></body></html>".encode()
        found = {r.item: r for r in self.results("numbers", {url: page}) if r.status == "other_period"}
        self.assertEqual(set(found), {"51.7", "58.4"})
        self.assertEqual({r.verdict for r in found.values()}, {research.FAIL})
        self.assertIn("comparative for 2024", found["58.4"].detail)
        self.assertIn("where the note says 2024", found["58.4"].detail)


TRACED = f"""# Traced

## 1. Results (S1)

| Item | 2025 | 2024 |
|---|---|---|
| Revenue, $M | 551.1 | 572.5 |

## 2. Worked out

COMPUTED from the table above:

- Change: -3.7% (551.1 against 572.5).
- Invented: +12.0% (640.2 against 571.6).
- Monthly: 45.9 (= 551.1 / 12).
- Then: 4.59 (= 45.9 / 10).
- Due within a year: 70.8% (67.5 of 95.4) (S2).

## Sources

- **S1.** Northbridge Robotics. 2026. *Annual Report 2025.* {ANNUAL}
- **S2.** Northbridge Robotics. 2026. "Order book update." {ORDERS}
"""


class Inputs(Checked):
    """The figures a worked-out row's working starts from, traced to the notes or a source."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "02_checks.md").write_text(TRACED, encoding="utf-8")

    def traced(self, pages=None):
        return {(r.row_text.split(":")[0], r.status, r.item) for r in self.results("numbers", pages) if r.status.startswith("input")}

    def test_an_input_from_a_checked_row_a_working_or_its_own_source_is_traced(self):
        traced = self.traced()
        self.assertIn(("- Change", "inputs_traced", "-3.7% (551.1 against 572.5)"), traced)
        self.assertIn(("- Monthly", "inputs_traced", "45.9 (= 551.1 / 12)"), traced)  # 12 is a constant.
        self.assertIn(("- Then", "inputs_traced", "4.59 (= 45.9 / 10)"), traced)  # 45.9 is a working's result.
        self.assertIn(("- Due within a year", "inputs_traced", "70.8% (67.5 of 95.4)"), traced)  # Held by S2 itself.

    def test_an_input_from_nowhere_is_a_warning_though_the_arithmetic_recomputes(self):
        traced = self.traced()
        self.assertIn(("- Invented", "input_not_traced", "640.2"), traced)
        self.assertIn(("- Invented", "input_not_traced", "571.6"), traced)
        arithmetic = {r.item: r.status for r in self.results("arithmetic")}
        self.assertEqual(arithmetic["+12.0% (640.2 against 571.6)"], "recomputes")

    def test_an_input_written_as_a_fraction_of_a_traced_percentage_says_so(self):
        # #76: an input is matched on the number it writes, its sign, currency, scale and percent sign aside: 0.096
        # isn't the 9.6% a row traced, and the warning says how the notes write it.
        note = (f"# Rate\n\n## 1. Results (S1)\n\n- Revenue was 551.1, and the rate 9.6% (S1).\n\n## 2. Worked out\n\n"
                f"COMPUTED from the rows above:\n\n- Interest: 52.9 (= 551.1 * 0.096).\n\n## Sources\n\n- **S1.** Report. {ANNUAL}\n")
        (self.ws.root / "research" / "02_checks.md").write_text(note, encoding="utf-8")
        found = [r for r in self.results("numbers", {ANNUAL: b"<p>Revenue was 551.1. The rate was 9.6%.</p>"})
                 if r.status == "input_not_traced"]
        self.assertEqual([r.item for r in found], ["0.096"])
        self.assertIn("gives 9.6%", found[0].detail)
        self.assertIn("write it as 9.6% here", found[0].detail)

    def test_a_fraction_isnt_said_to_be_a_figure_the_notes_give_bare(self):
        # 9.6 in a row is $9.6M here, not a rate, so 0.096 isn't said to be it.
        note = (f"# Rate\n\n## 1. Results (S1)\n\n- Revenue was 551.1, and costs $9.6M (S1).\n\n## 2. Worked out\n\n"
                f"COMPUTED from the rows above:\n\n- Interest: 52.9 (= 551.1 * 0.096).\n\n## Sources\n\n- **S1.** Report. {ANNUAL}\n")
        (self.ws.root / "research" / "02_checks.md").write_text(note, encoding="utf-8")
        found = [r for r in self.results("numbers", {ANNUAL: b"<p>Revenue was 551.1. Costs were $9.6 million.</p>"})
                 if r.status == "input_not_traced"]
        self.assertEqual([r.item for r in found], ["0.096"])
        self.assertNotIn("9.6", found[0].detail.split("but not")[1])

    def test_an_input_in_whole_units_of_a_row_in_cents_is_traced(self):
        # 0.62 is the 62 cents a row the number check found, in whole units (#78).
        note = (f"# Dividend\n\n## 1. Results (S1)\n\n- The quarterly dividend is 62 cents per share (S1).\n\n## 2. Worked out\n\n"
                f"COMPUTED from the rows above:\n\n- Annual dividend: $2.48 (= 0.62 * 4).\n\n## Sources\n\n- **S1.** Report. {ANNUAL}\n")
        (self.ws.root / "research" / "02_checks.md").write_text(note, encoding="utf-8")
        found = [(r.status, r.item) for r in self.results("numbers", {ANNUAL: b"<p>The quarterly dividend is 62 cents a share.</p>"})
                 if r.status.startswith("input")]
        self.assertEqual(found, [("inputs_traced", "$2.48 (= 0.62 * 4)")])

    def test_an_input_from_a_row_that_couldnt_be_judged_isnt_judged(self):
        traced = self.traced(pages={})
        self.assertIn(("- Change", "input_not_judged", "551.1"), traced)
        self.assertIn(("- Invented", "input_not_traced", "640.2"), traced)


RELEASE = "https://example.com/northbridge/q4-release.html"
LAKESIDE = "https://example.com/northbridge/lakeside.html"
RELEASE_PAGE = (b"Adjusted EBITDA of $6.2 million, compared to $3.7 million. Cash used in operations of $1.4 million. "
                b"In thousands: Capital spending 2,612. Diluted loss per share (0.52).")
LAKESIDE_PAGE = ("北桥机器人2025年营收突破37亿元，同比增长超40%；出货260万台。净利润912.56万元，去年营收预计达到 46-52 亿元。"
                 "公司估值破百亿，工业级3D打印设备市占率约18%。上半年营收7.25亿元，订单6831台。" + "北桥机器人发布财报。" * 12).encode()
READING = f"""# Reading

Fictional, for the tests.

## 1. A unit stated once

| US$M | Q4 2025 | Q4 2024 | Source |
|---|---|---|---|
| Adjusted EBITDA | 6.2 | 3.7 | S1 |
| Cash from operations | (1.4) | 7.7 | S1 |
| Capital spending | 2.6 | 9.9 | S1 |
| Diluted loss per share | (0.52) | (0.51) | S1 |

US$ millions except per share. From S1.

| | Q4 2025 |
|---|---|
| Adjusted EBITDA | 6.2 |

No unit is stated for this one (S1).

| Measure | Q4 2025 |
|---|---|
| Adjusted EBITDA | 6.2 |

## 2. A page in Chinese (S2)

- 2025 revenue over RMB 3.7bn, up 40%; about 2.6 million units shipped.
- Net profit of 9.13 million; a valuation above RMB 10bn; revenue the year before of RMB 4.6bn to RMB 5.2bn.
- The page's own words: "营收突破37亿元".
- First in industrial 3D printing with about 18%; first-half revenue 725 million.
- Revenue of 3.8bn yuan and 683 million, which the page doesn't hold.

## Sources

- **S1.** Northbridge Robotics. 2026. "Fourth quarter results." {RELEASE}
- **S2.** Lakeside Daily. 2026. "Northbridge results." {LAKESIDE}
"""


class Read(Checked):
    """What `check` reads before the assay judges a row: a unit a table states once, and a Chinese page's 万 and 亿."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_reading.md").write_text(READING, encoding="utf-8")
        self.fetch({ANNUAL: ANNUAL_PAGE, ORDERS: ORDERS_PAGE, RELEASE: RELEASE_PAGE, LAKESIDE: LAKESIDE_PAGE})
        self.found = [(r.line_no, r.item, r.detail) for r in research.run(self.ws, self.con)
                      if r.check == "numbers" and r.note == "03_reading.md" and r.status == "not_in_source"]
        self.lines = (self.ws.root / "research" / "03_reading.md").read_text(encoding="utf-8").splitlines()

    def missing(self, text):
        """What wasn't found on the lines that hold `text`."""
        return [item for line_no, item, _ in self.found if text in self.lines[line_no - 1]]

    def test_a_table_states_its_unit_in_its_first_heading_or_its_lead_in(self):
        units = {line_no: unit for (note, line_no), unit in research.table_units(self.ws).items() if note == "03_reading.md"}
        rows = [(self.lines[line_no - 1], unit) for line_no, unit in sorted(units.items()) if "---" not in self.lines[line_no - 1]]
        self.assertEqual(rows, [("| Adjusted EBITDA | 6.2 | 3.7 | S1 |", "million"), ("| Cash from operations | (1.4) | 7.7 | S1 |", "million"),
                                ("| Capital spending | 2.6 | 9.9 | S1 |", "million"), ("| Diluted loss per share | (0.52) | (0.51) | S1 |", "million"),
                                ("| Adjusted EBITDA | 6.2 |", "million")])  # The third table states no unit, so its row isn't here.
        for text, unit in (("US$M", "million"), ("$ thousands", "thousand"), ("Figures in thousands of dollars", "thousand"),
                           ("RMB bn", "billion"), ("EUR MM", "million"), ("Revenue", ""), ("It raised $5M in May", ""), ("USD", "")):
            with self.subTest(text):
                self.assertEqual(research.unit_stated(text), unit)

    def test_a_heading_states_the_unit_of_the_tables_under_it_until_a_heading_of_its_level(self):
        text = ("# Note\n\n## Costs (US$ millions; S1)\n\n| Item | 2025 |\n|---|---|\n| Arms | 31.8 |\n\n### Detail\n\n"
                "| Item | 2025 |\n|---|---|\n| Grippers | 4.2 |\n\nTools, in US$ thousands:\n\n| Item | 2025 |\n|---|---|\n"
                "| Tools | 950 |\n\n## Staff\n\n| Item | 2025 |\n|---|---|\n| Heads | 120 |\n")
        lines = text.split("\n")
        rows = [(lines[line_no - 1], stated.table) for line_no, stated in sorted(research.stated_units(text).items())
                if "---" not in lines[line_no - 1]]
        # The table's own lead-in outranks the heading, and "## Staff" ends what "## Costs" states.
        self.assertEqual(rows, [("| Arms | 31.8 |", "million"), ("| Grippers | 4.2 |", "million"), ("| Tools | 950 |", "thousand")])

    def test_a_bare_cell_passes_as_written_or_in_the_unit_its_table_states(self):
        # 6.2 and 3.7 are the release's "$6.2 million" and "$3.7 million", and (1.4) its "$1.4 million". 7.7 is nowhere.
        self.assertEqual(self.missing("| Adjusted EBITDA | 6.2 | 3.7 |"), [])
        self.assertEqual(self.missing("Cash from operations"), ["7.7"])
        # 2.6 is 2,612 in a table of thousands: a figure this short still isn't matched across scales.
        self.assertEqual(self.missing("Capital spending"), ["2.6", "9.9"])
        # A per-share figure is found as written, and the unit never fails what's there.
        self.assertEqual(self.missing("Diluted loss per share"), ["(0.51)"])
        # The second table takes its unit from the line leading into it. The third states none, so its 6.2 is bare.
        self.assertEqual(self.missing("| Adjusted EBITDA | 6.2 |"), ["6.2"])
        detail = next(detail for _, item, detail in self.found if item == "7.7")
        self.assertIn("nor as 7.7 million, the unit its table states", detail)

    def test_a_figure_wrapped_onto_the_next_line_is_one_figure(self):
        sources = research.Sources(self.ws, self.con)
        sources._text["wrapped"] = "a loss of approximately $31 \r\nmillion to $38\r\n  million for the half"
        held = sources.evidence(["wrapped"])
        self.assertEqual(assay_numbers.number_findings("A loss of $31 million to $38 million.", held, research.POLICY), [])
        missed = assay_numbers.number_findings("A loss of $32 million.", held, research.POLICY)
        self.assertEqual([finding.text for finding in missed], ["$32 million"])

    def test_a_chinese_page_is_read_by_the_units_it_writes(self):
        self.assertEqual(self.missing("over RMB 3.7bn"), [])
        self.assertEqual(self.missing("Net profit of 9.13 million"), [])
        self.assertEqual(self.missing("The page's own words"), [])
        self.assertEqual(self.missing("First in industrial 3D printing"), [])
        # 38亿 and 6.83亿 aren't on the page. Its 6831 shares digits with 683 million, and that's all it shares.
        self.assertEqual(self.missing("which the page doesn't hold"), ["3.8bn", "683 million"])
        detail = next(detail for _, item, detail in self.found if item == "683 million")
        self.assertIn("in Chinese and holds these digits", detail)


EURO = "https://example.com/northbridge/euro.html"
CONVERTED = f"""# Converted (S1)

- The order book was €87.8M ($95.4M at 0.92 €/$) (S1).
- At a rate the release doesn't give: €85.9M ($95.4M at 0.90 €/$) (S1).
- With no rate: €87.8M ($95.4M) (S1).

## Sources

- **S1.** Northbridge Robotics. 2026. "Order book in euros." {EURO}
"""


class Converted(Checked):
    def test_a_figure_converted_at_a_written_rate_isnt_looked_for_but_the_amount_and_rate_are(self):
        (self.ws.root / "research" / "04_converted.md").write_text(CONVERTED, encoding="utf-8")
        self.fetch({EURO: b"The order book was $95.4 million, translated at 0.92 euro to the dollar."})
        results = [r for r in research.run(self.ws, self.con) if r.note == "04_converted.md"]
        missing = {r.line_no: [] for r in results}
        for r in results:
            if r.check == "numbers" and r.status == "not_in_source":
                missing[r.line_no].append(r.item)
        self.assertEqual(missing[3], [])
        self.assertEqual(missing[4], ["0.90"])
        self.assertEqual(len(missing[5]), 1)
        self.assertIn("87.8", missing[5][0])
        worked = {r.line_no: r.status for r in results if r.check == "arithmetic"}
        # Line 4 recomputes from its own rate; it's the rate the source doesn't hold.
        self.assertEqual(worked, {3: "recomputes", 4: "recomputes", 5: "not_parsed"})


class Command(Checked):
    def run_here(self, *argv):
        with mock.patch.dict("os.environ", {"DRILLCORE_HOME": str(self.ws.root)}):
            return run_cli(*argv)

    def test_check_fails_on_any_failure_and_writes_what_didnt_pass(self):
        self.fetch()
        out, _, code = self.run_here("check")
        self.assertEqual(code, 1)
        self.assertIn("arithmetic  1 does not recompute", out)
        self.assertIn("FAIL arithmetic 02_checks.md", out)
        with (self.ws.data / research.REPORT).open(encoding="utf-8", newline="") as report:
            rows = list(csv.DictReader(report))
        self.assertTrue(rows)
        self.assertNotIn("pass", {row["verdict"] for row in rows})
        self.assertIn(("arithmetic", "FAIL", "12 + 8 = 21"), {(row["check"], row["verdict"], row["item"]) for row in rows})

    def test_check_passes_a_clean_workspace(self):
        (self.ws.root / "research" / "02_checks.md").write_text(
            "# Clean\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025, \"Revenue fell in 2025\" (S1).\n- COMPUTED: 150.4 + 43.2 = $193.6 million.\n\n"
            f"## Sources\n\n- **S1.** Annual report. {ANNUAL}\n", encoding="utf-8")
        (self.ws.root / "research" / "01_northbridge.md").unlink()
        self.fetch()
        out, _, code = self.run_here("check")
        self.assertEqual(code, 0, out)
        self.assertIn("0 failed", out)

    # A section of its own, so the row doesn't take the Results section's key.
    UNSOURCED = "\n## Elsewhere\n\n- Headcount 1,757 at year end.\n"

    def clean(self, extra=""):
        (self.ws.root / "research" / "02_checks.md").write_text(
            "# Clean\n\n## Results (S1)\n\n- Revenue was 551.1 in 2025, \"Revenue fell in 2025\" (S1).\n" + extra +
            f"\n## Sources\n\n- **S1.** Annual report. {ANNUAL}\n", encoding="utf-8")
        (self.ws.root / "research" / "01_northbridge.md").unlink()

    def test_check_says_how_much_was_held_to_a_source(self):
        self.clean(self.UNSOURCED)
        self.fetch()
        out, _, code = self.run_here("check")
        self.assertEqual(code, 0, out)
        self.assertIn("held to a source: 2 judged (1 quotation, 1 check of figures), not judged: 1 no source key", out)
        # And keeps what the 2 are, for a report's account of the run (`record`).
        kept = record.runs(self.con)[0].values()
        self.assertEqual((kept["part: judged: quotation"], kept["part: judged: row"]), (1, 1))
        self.assertEqual((kept["part: not judged: no_source_key: row"], kept["lines: not judged: no_source_key"]), (1, 1))

    def test_check_fails_when_nothing_was_judged_against_a_source(self):
        self.clean()
        self.fetch(pages={})
        out, err, code = self.run_here("check")
        self.assertEqual(code, 1, out)
        self.assertIn("0 failed", out)
        self.assertIn("Nothing in the notes was judged against a source", err)

    def test_strict_fails_on_a_warning_or_anything_not_judged_until_a_waiver_accepts_it(self):
        self.clean(self.UNSOURCED)
        self.fetch()
        self.assertEqual(self.run_here("check")[2], 0)
        out, err, code = self.run_here("check", "--strict")
        self.assertEqual(code, 1, out)
        self.assertIn("NOT JUDGED numbers 02_checks.md:9 [-] '- Headcount 1,757 at year end.': the row cites no source", out)
        self.assertIn("Strict: 0 warnings and 1 not judged", err)
        (self.ws.root / "research" / "02_checks.md").write_text(
            (self.ws.root / "research" / "02_checks.md").read_text(encoding="utf-8").replace(self.UNSOURCED, ""),
            encoding="utf-8")
        out, err, code = self.run_here("check", "--strict")
        self.assertEqual(code, 0, out + err)

    def test_check_counts_a_working_it_didnt_recompute_and_doesnt_fail_on_it_even_when_strict(self):
        self.clean("- Revenue was 551.1 (551.1 against 572.5) (S1).\n")
        self.fetch()
        out, err, code = self.run_here("check", "--strict")
        self.assertEqual(code, 0, out + err)
        self.assertIn("arithmetic  1 not recomputed", out)

    def test_strict_can_be_the_workspaces_setting(self):
        self.clean(self.UNSOURCED)
        self.fetch()
        config = self.ws.root / "workspace.toml"
        config.write_text(config.read_text(encoding="utf-8") + "\n[check]\nstrict = true\n", encoding="utf-8")
        self.assertEqual(self.run_here("check")[2], 1)


if __name__ == "__main__":
    unittest.main()
