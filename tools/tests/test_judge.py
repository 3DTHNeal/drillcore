"""Tests for the judge: the assay holding a draft to the notes. Every note, draft and source here is made up, and lives in
a throwaway copy of the example workspace."""
import argparse
import contextlib
import csv
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from support import CODE_ROOT, write_docx

import assay
from assay import seal as assay_seal
from drillcore import judge, sourcedb, workspace

ANNUAL = "https://example.com/northbridge/annual-2025.html"
ORDERS = "https://example.com/northbridge/orders.html"
NOTE = """# Judge notes

Fictional, for the tests.

## 1. Figures (S1)

| Item | 2025 |
|---|---|
| Revenue | $551.1M |
| Margin | 41.2% |
| Staff at year end | 1,757 |

- Orders doubled in the year (S2).
- The press desk is press@northbridge.example, and the site northbridge.example (S2).

## Gaps and cautions

- A blog gives $123.4M for the order book. Nothing confirms it.

## Sources

- **S1.** Northbridge Robotics. Annual report, 88 pages. https://example.com/northbridge/annual-2025.html
- **S2.** Northbridge Robotics. Orders. https://example.com/northbridge/orders.html
"""


class Judged(unittest.TestCase):
    """A workspace of its own for each test: the example's notes and one more, no drafts, and the database open."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve() / "ws"
        shutil.copytree(CODE_ROOT / "example", root, ignore=shutil.ignore_patterns("data"))
        shutil.rmtree(root / "drafts")
        (root / "drafts").mkdir()
        (root / "research" / "02_judge.md").write_text(NOTE, encoding="utf-8")
        self.ws = workspace.Workspace(root, "test")
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)
        sourcedb.record_sources(self.ws, self.con)

    def draft(self, text, name="01_draft.md"):
        path = self.ws.root / "drafts" / name
        path.write_text(text, encoding="utf-8")
        return path

    def source(self, url, text):
        self.con.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?)", (url, None, text, len(text), "text"))
        self.con.commit()

    def settings(self, extra):
        with self.ws.config_path.open("a", encoding="utf-8") as out:
            out.write("\n" + extra + "\n")

    def results(self, check, drafts=None):
        return [r for r in judge.judge(self.ws, self.con, drafts) if r.check == check]

    def problems(self, check):
        return [(r.line, r.verdict, r.item) for r in self.results(check) if r.verdict != judge.PASS]

    def run_judge(self, *drafts):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = judge.run(self.ws, self.con, argparse.Namespace(drafts=list(drafts)))
        return out.getvalue(), err.getvalue(), code


class Numbers(Judged):
    def test_a_draft_that_states_only_what_the_notes_hold_passes(self):
        self.draft("# Draft\n\nIn 2025 revenue was $551.1M and the margin 41.2%, with 1,757 staff.\nOrders doubled.\n")
        [result] = self.results("numbers")
        self.assertEqual((result.verdict, result.detail), (judge.PASS, "every figure is in the notes"))
        self.assertEqual(self.results(judge.VERDICT)[0].verdict, judge.PASS)

    def test_a_figure_the_notes_dont_hold_exactly_fails(self):
        self.draft("# Draft\n\nRevenue was $560M,\nsome sixty staff left, and orders tripled. Revenue was 551.1 million.\n")
        self.assertEqual(self.problems("numbers"), [(3, "fail", "$560M"), (4, "fail", "sixty"), (4, "fail", "tripled")])

    def test_the_same_value_at_another_scale_isnt_the_notes_figure(self):
        self.draft("Revenue was $551.1 thousand.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["$551.1 thousand"])

    def test_the_sources_list_and_the_gaps_approve_nothing(self):
        self.draft("The report runs to 88 pages. A blog gives $123.4M.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["88", "$123.4M"])

    def test_a_figure_only_a_cited_source_holds_is_a_warning(self):
        self.source(ANNUAL, "Annual report. In thousands of dollars. Operating loss was 12,400 for the year.")
        self.draft("# Draft\n\nThe operating loss was $12.4M.\n")
        [result] = self.results("numbers")
        self.assertEqual((result.line, result.verdict, result.item), (3, judge.WARN, "$12.4M"))
        self.assertIn(f"supported by a source, not by the notes ({ANNUAL})", result.detail)
        self.assertEqual(self.results(judge.VERDICT)[0].verdict, judge.WARN)

    def test_a_figure_neither_the_notes_nor_a_source_holds_fails(self):
        self.draft("The operating loss was $12.4M.\n")
        [unfetched] = self.results("numbers")
        self.assertEqual(unfetched.verdict, judge.FAIL)
        self.assertIn("no source they cite has been fetched", unfetched.detail)
        self.source(ORDERS, "Order book 95.4 million.")
        [missing] = self.results("numbers")
        self.assertEqual(missing.verdict, judge.FAIL)
        self.assertIn("nor in the text of a source they cite", missing.detail)

    def test_dates_and_years_measure_nothing(self):
        self.draft("On 3 March 2026 revenue for 2025 was $551.1M.\n")
        self.assertEqual(self.problems("numbers"), [])

    def test_a_scale_letter_after_a_space_isnt_the_bare_number(self):
        self.draft("The arm sold 1,757 K units.\n")
        self.assertEqual(self.problems("numbers"), [(1, "fail", "1,757 K")])


class Bound(Judged):
    """A figure the notes hold is held to what they hold it for: a line of the notes that says what it is."""

    def test_a_figure_beside_the_words_the_notes_give_it_passes(self):
        self.draft("Revenue was $551.1M, on a margin of 41.2%, with 1,757 staff at the year's end.\n")
        self.assertEqual(self.problems("numbers"), [])

    def test_a_figure_the_notes_give_for_something_else_is_a_warning(self):
        self.draft("# Draft\n\nThe order backlog was $551.1M, and churn was 41.2%.\n")
        found = [(r.line, r.verdict, r.item) for r in self.results("numbers") if r.verdict != judge.PASS]
        self.assertEqual(found, [(3, "warn", "$551.1M"), (3, "warn", "41.2%")])
        detail = next(r.detail for r in self.results("numbers") if r.item == "$551.1M")
        self.assertIn("in the notes, but only on lines about other things", detail)
        # The warning points at the lines that hold it, with the stretch around the figure.
        self.assertIn("02_judge.md:9 '| Revenue | $551.1M |'", detail)
        self.assertEqual(self.results(judge.VERDICT)[0].verdict, judge.WARN)

    def test_a_sentence_wrapped_over_lines_is_read_whole(self):
        self.draft("The order book stood at its level, and revenue for the\nyear came to $551.1M.\n\n- Patents gave $551.1M.\n")
        self.assertEqual(self.problems("numbers"), [(4, "warn", "$551.1M")])

    def test_the_heading_says_what_a_figure_is_too(self):
        # The example's 1,757 sits in a table under "1. Results".
        self.draft("Results gave 1,757.\n")
        self.assertEqual(self.problems("numbers"), [])
        self.draft("Patents gave 1,757.\n")
        self.assertEqual(self.problems("numbers"), [(1, "warn", "1,757")])

    def test_a_short_figure_or_a_sentence_with_nothing_to_compare_isnt_judged(self):
        self.draft("Orders doubled, and churn was 12.\nIt was $551.1M.\n")
        self.assertEqual(self.problems("numbers"), [(1, "fail", "12")])


class Titles(Judged):
    TITLED = "\n- The chief financial officer, Jane Roe, joined from a vice president of sales role (S1).\n"

    def setUp(self):
        super().setUp()
        note = self.ws.root / "research" / "02_judge.md"
        note.write_text(NOTE.replace("\n## Gaps", self.TITLED + "\n## Gaps"), encoding="utf-8")

    def test_a_title_the_notes_give_passes_in_part_or_whole(self):
        self.draft("Chief Financial Officer Jane Roe was once a Vice President, and the Financial Officer signs.\n")
        [result] = self.results("titles")
        self.assertEqual((result.verdict, result.detail), (judge.PASS, "every title is one the notes give"))

    def test_a_title_put_together_from_two_is_a_warning(self):
        self.draft("# Draft\n\nJane Roe, Chief Financial Vice President, spoke.\nShe was Vice President of Finance.\n")
        self.assertEqual(self.problems("titles"), [(3, "warn", "Chief Financial Vice President"),
                                                   (4, "warn", "Vice President of Finance")])

    def test_a_title_dropping_what_lessens_it_is_a_warning(self):
        self.draft("She was the President.\n")
        self.assertEqual(self.problems("titles"), [(1, "warn", "President")])


class Links(Judged):
    def test_addresses_the_notes_write_pass(self):
        self.draft(f"See {ORDERS}, www.example.com/northbridge/orders.html, northbridge.example or press@northbridge.example.\n")
        [result] = self.results("links")
        self.assertEqual(result.verdict, judge.PASS)

    def test_addresses_the_notes_dont_write_fail(self):
        self.draft("# Draft\n\nRead https://elsewhere.example/page or other.example,\nor write to desk@other.example.\n")
        self.assertEqual(self.problems("links"), [(3, "fail", "https://elsewhere.example/page"), (3, "fail", "other.example"),
                                                  (4, "fail", "desk@other.example")])

    def test_a_look_alike_letter_makes_another_domain(self):
        self.draft("See northbridgе.example for more.\n")  # The last e is Cyrillic.
        self.assertEqual(len(self.problems("links")), 1)

    def test_an_address_the_settings_accept_passes_with_their_reason(self):
        self.settings('[assay.accept_addresses]\n"https://doi.org/10.0000/frames.2019" = "a framework article"\n'
                      '"quotes.example/arm/history" = "the page behind a price series the notes cite"')
        self.draft("# Draft\n\nSee https://doi.org/10.0000/frames.2019. and quotes.example/arm/history,\n"
                   "but not https://doi.org/10.0000/other.2020 or quotes.example/arm.\n")
        found = [(r.line, r.verdict, r.item, r.detail) for r in self.results("links") if r.line]
        self.assertEqual([(line, verdict, item) for line, verdict, item, _ in found], [
            (3, "pass", "https://doi.org/10.0000/frames.2019"), (3, "pass", "quotes.example/arm/history"),
            (4, "fail", "https://doi.org/10.0000/other.2020"), (4, "fail", "quotes.example/arm")])
        self.assertIn("accepted by [assay.accept_addresses]: a framework article", found[0][3])
        self.assertEqual(judge.rules(self.ws).digestible()["accepted addresses"],
                         ["doi.org/10.0000/frames.2019: a framework article",
                          "quotes.example/arm/history: the page behind a price series the notes cite"])

    def test_accepted_addresses_that_cant_be_used_are_refused(self):
        self.draft("Revenue was $551.1M.\n")
        for table, said in (('accept_addresses = ["https://doi.org/10.0000/frames.2019"]', "must be a table"),
                            ('[assay.accept_addresses]\n"https://doi.org/10.0000/frames.2019" = ""', "must say why"),
                            ('[assay.accept_addresses]\n"every page" = "all of them"', "isn't a web address")):
            with self.subTest(table):
                self.ws.config_path.write_text((CODE_ROOT / "example" / "workspace.toml").read_text(encoding="utf-8")
                                               + ("\n[assay]\n" if not table.startswith("[") else "\n") + table + "\n", encoding="utf-8")
                with self.assertRaises(ValueError) as refused:
                    judge.judge(self.ws, self.con)
                self.assertIn(said, str(refused.exception))


class Names(Judged):
    def test_a_confidential_name_fails_however_its_split(self):
        self.settings('[assay]\nforbidden = ["Kestrel", "Project Osprey"]')
        self.draft("# Draft\n\nThe K-e-s-t-r-e-l arm shipped.\nWork on project-ospreys went on, and **Kes**trel too.\n")
        self.assertEqual(self.problems("names"), [(3, "fail", "K-e-s-t-r-e-l"), (4, "fail", "Kestrel"), (4, "fail", "project-ospreys")])

    def test_digits_written_for_letters_dont_hide_one(self):
        self.settings('[assay]\nforbidden = ["Kestrel", "Project Osprey"]')
        self.draft("The K3str3l arm and Pr0ject 0spr3y shipped.\n")
        self.assertEqual(self.problems("names"), [(1, "fail", "K3str3l"), (1, "fail", "Pr0ject 0spr3y")])

    def test_a_draft_without_one_passes_and_no_list_means_no_check(self):
        self.draft("The arm shipped.\n")
        self.assertEqual(self.results("names"), [])
        self.settings('[assay]\nforbidden = ["Kestrel"]')
        [result] = self.results("names")
        self.assertEqual(result.verdict, judge.PASS)


UNITS = """# Units

Fictional, for the tests.

## Worked out (S1)

- COMPUTED, US$ millions: the premium over the model was 377.2 to 418.6.
- Return on the arm business: 7.36%.
- Shared tooling cut test time: a 10x saving.

Worked out (US$ millions):

| Measure | Result |
|---|---|
| Put into the arm business, 2013 to 2025 | 264.9 |

| Item | Cost ($M) | Share |
|---|---|---|
| Gripper line | 31.8 | 7.7% |

## Sources

- **S1.** Northbridge Robotics. Annual report. https://example.com/northbridge/annual-2025.html
"""


class HowAFigureIsWritten(Judged):
    """A figure is read as a writer states it: in a unit given once, as a word multiple, as a count, or rounded."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_units.md").write_text(UNITS, encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)

    def test_a_unit_a_label_or_a_table_states_applies_to_the_bare_figures_under_it(self):
        self.draft("# Draft\n\nThe premium was $377.2M to $418.6M, and $264.9M was put into the arm business.\n"
                   "The gripper line cost $31.8 million.\n")
        self.assertEqual(self.problems("numbers"), [])
        # Read at the unit, never at another: $418.6 thousand isn't the notes' figure.
        self.draft("The premium was $418.6 thousand.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["$418.6 thousand"])

    def test_a_draft_table_states_its_unit_too(self):
        self.draft("# Draft\n\n| Item | US$ millions |\n|---|---|\n| Arm business | 264.9 |\n| Something else | 777.7 |\n")
        self.assertEqual(self.problems("numbers"), [(6, "fail", "777.7")])

    def test_a_multiple_in_words_and_a_count_of_figures(self):
        self.draft("# Draft\n\nShared tooling cut test time tenfold, and the check showed seven figures accepted after review.\n")
        self.assertEqual(self.problems("numbers"), [])
        self.draft("The founder earns six figures.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["six figures"])

    def test_a_rounding_of_the_notes_figure_passes_and_says_so(self):
        self.draft("# Draft\n\nThe arm business returned 7.4%, or about 7%.\n")
        found = [(r.verdict, r.item, r.detail) for r in self.results("numbers") if r.line]
        # About 7% is the same figure to a whole percent, on a line about the arm business's return (#55).
        self.assertEqual(found, [("pass", "7.4%", "percent 7.4: rounds 7.36%, which the notes give at 03_units.md:8"),
                                 ("pass", "7%", "percent 7: rounds 7.36%, which the notes give at 03_units.md:8")])
        out, _, _ = self.run_judge()
        self.assertIn("2 passed with a reason given", out)

    def test_a_rounding_on_a_line_about_this_beats_the_same_figure_on_a_line_about_something_else(self):
        # The notes give 7.4% only for staff turnover, and 7.36% for the arm business's return.
        (self.ws.root / "research" / "04_turnover.md").write_text("# Turnover\n\n## People (S1)\n\n- Staff turnover was 7.4%.\n",
                                                                  encoding="utf-8")
        self.draft("# Draft\n\nThe arm business returned 7.4%.\n")
        [found] = [r for r in self.results("numbers") if r.line]
        self.assertEqual((found.verdict, found.item), (judge.PASS, "7.4%"))
        self.assertIn("rounds 7.36%, which the notes give at 03_units.md:8", found.detail)
        # One word in common ("returned") is too easily chance: the figure stays a warning.
        self.draft("# Draft\n\nThe line returned 7.4%.\n")
        self.assertEqual(self.problems("numbers"), [(3, "warn", "7.4%")])


UNSTATED = """# Cases

Fictional, for the tests.

## Cases set by the author (S1)

| Case | Spending $9M a year |
|---|---|
| Base | 27.3 (= 88.1 - 60.8) |

## Sources

- **S1.** Northbridge Robotics. Annual report. https://example.com/northbridge/annual-2025.html
"""


class GivenOtherwise(Judged):
    """A figure the notes give only bare, in a table that states no unit, on a line about the draft's sentence."""

    def setUp(self):
        super().setUp()
        self.note = self.ws.root / "research" / "03_cases.md"
        self.note.write_text(UNSTATED, encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)

    def test_the_finding_names_the_line_to_state_the_unit_on_and_keeps_its_verdict(self):
        self.draft("# Draft\n\nIn the base case, $27.3M is left.\n")
        [found] = [r for r in self.results("numbers") if r.line]
        self.assertEqual((found.verdict, found.item), (judge.FAIL, "$27.3M"))
        self.assertIn("in no unit they state, on a line about this: 03_cases.md:9 '| Base | 27.3", found.detail)
        # A source that holds it as written makes it a warning, as it was, and the line is still named.
        self.source(ANNUAL, "Of the cash, 27.3 million is left in the base case.")
        [found] = [r for r in self.results("numbers") if r.line]
        self.assertEqual(found.verdict, judge.WARN)
        self.assertIn("03_cases.md:9", found.detail)
        self.assertIn(f"a source they cite holds it as written ({ANNUAL})", found.detail)

    def test_a_unit_stated_in_a_heading_above_the_table_settles_it(self):
        self.note.write_text(UNSTATED.replace("(S1)", "(US$ millions; S1)", 1), encoding="utf-8")
        self.draft("# Draft\n\nIn the base case, $27.3M is left.\n")
        self.assertEqual(self.problems("numbers"), [])


WRITTEN = """# As written

Fictional, for the tests.

## 4. Costs (S1)

| Item | 2025 |
|---|---|
| R&D, net | $64.2M |

- A study quoted: "orders of 58 000 or fewer ship from stock" (S1).
- Gripper spending, half year, US$ thousands: (18,437) (S1).

| Line (EUR) | 2024 |
|---|---|
| Order intake | 46.3m |

| Part | Reach |
|---|---|
| Gripper arm | 1.5m |

## Sources

- **S1.** Northbridge Robotics. Annual report. https://example.com/northbridge/annual-2025.html
"""


class AsTheNotesWriteIt(Judged):
    """An abbreviation as a describing word, thousands grouped by spaces, a currency named by a table, and a draft's
    figure rounded in its own table's unit."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_written.md").write_text(WRITTEN, encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)

    def test_an_abbreviation_joined_by_an_ampersand_is_a_describing_word(self):
        # The line's only describing words are "Costs", from its heading, and R&D.
        self.draft("# Draft\n\n| Move | Cash |\n|---|---|\n| Move R&D to grippers | Restore it to $64.2M |\n")
        self.assertEqual(self.problems("numbers"), [])
        self.draft("# Draft\n\nMove spending to grippers, restoring it to $64.2M.\n")
        self.assertEqual(self.problems("numbers"), [(3, "warn", "$64.2M")])

    def test_thousands_grouped_by_spaces_are_one_number(self):
        self.draft("# Draft\n\nOrders of up to about 58,000 ship from stock.\n")
        self.assertEqual(self.problems("numbers"), [])
        self.draft("# Draft\n\nOrders of up to about 59,000 ship from stock.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["59,000"])

    def test_a_lowercase_m_in_a_table_that_names_its_currency_is_million(self):
        self.draft("# Draft\n\nOrder intake was EUR 46.3M in 2024.\n")
        self.assertEqual(self.problems("numbers"), [])
        # A table that names no currency may give metres: 1.5m there is no $1.5M.
        self.draft("# Draft\n\nThe gripper arm cost $1.5M.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["$1.5M"])

    def test_a_bare_figure_rounds_one_in_the_unit_its_draft_table_states(self):
        self.draft("# Draft\n\n**Spending** (US$M)\n\n| Line | Half year |\n|---|---|\n| Gripper spending | (18.4) |\n"
                   "| Gripper spending, again | (18.9) |\n")
        found = [(r.line, r.verdict, r.item, r.detail) for r in self.results("numbers") if r.line]
        self.assertEqual([(line, verdict, item) for line, verdict, item, _ in found], [(7, "pass", "(18.4)"), (8, "fail", "(18.9)")])
        self.assertEqual(found[0][3], "number 18.4: read in millions, as its table or label states, it rounds 18437000, which the notes "
                                      "give at 03_written.md:12")
        # The notes give 18.4 as written too, for something else: the rounding on the line about this still settles it.
        note = self.ws.root / "research" / "03_written.md"
        note.write_text(WRITTEN.replace("\n## Sources", "- Canteen seats per hundred staff: 18.4 (S1).\n\n## Sources"), encoding="utf-8")
        [found] = [r for r in self.results("numbers") if r.line == 7]
        self.assertEqual((found.verdict, found.item), (judge.PASS, "(18.4)"))
        self.assertIn("read in millions, as its table or label states, it rounds 18437000, which the notes give at 03_written.md:12",
                      found.detail)


class WhatADraftSays(Judged):
    """A draft's reference list and its records aren't judged as what it says."""

    def test_the_reference_list_gives_no_figures_to_judge_but_its_addresses_are_judged(self):
        self.draft("# Draft\n\nRevenue was $551.1M.\n\n## References\n\n- Roe, Jane. 2024. *Arms*, 88 pages. Form 8-K, "
                   "Exhibit 99.1. https://elsewhere.example/roe.\n- SEC. n.d. https://data.sec.gov/api/xbrl/companyconcept/CIK0009999999/ "
                   "and https://data.sec.gov/api/xbrl/companyconcept/CIK0001234567/.\n")
        self.assertEqual(self.problems("numbers"), [])
        # The SEC's structured data for the company the settings load is a source the workspace holds; another isn't.
        self.assertEqual(self.problems("links"), [(7, "fail", "https://elsewhere.example/roe"),
                                                  (8, "fail", "https://data.sec.gov/api/xbrl/companyconcept/CIK0001234567/")])

    def test_a_section_named_as_a_record_is_judged_for_confidential_names_alone(self):
        self.settings('[assay]\nforbidden = ["Kestrel"]\n\n[drafts]\nrecords = ["Appendix B"]')
        self.draft("# Draft\n\nRevenue was $551.1M.\n\n## Appendix B. Prompts\n\nAsk for 777.7 words from https://elsewhere.example "
                   "about Kestrel.\n\n## Appendix C. Notes\n\nIt cost $612.4M.\n")
        self.assertEqual(self.problems("numbers"), [(11, "fail", "$612.4M")])
        self.assertEqual(self.problems("links"), [])
        self.assertEqual(self.problems("names"), [(7, "fail", "Kestrel")])
        self.assertEqual(judge.rules(self.ws).digestible()["records"], ["Appendix B"])

    def test_records_that_cant_be_used_are_refused(self):
        self.settings('[drafts]\nrecords = "Appendix B"')
        self.draft("Revenue was $551.1M.\n")
        with self.assertRaises(ValueError):
            judge.judge(self.ws, self.con)


class AllowedPlaces(Judged):
    def test_a_confidential_name_may_stand_where_the_settings_allow_it(self):
        self.settings('[assay]\nforbidden = ["Kestrel"]\n\n[assay.allowed]\n"Kestrel" = ["captions", "sources", "citations"]')
        self.draft("# Draft\n\n*Exhibit 1. Arm prices. Source: Kestrel Ltd., price list.*\n\nKestrel won the bid.\n\n"
                   "Prices fell (Kestrel Ltd. 2025).\n\nThe rival line was dropped. Source: Kestrel filings.\n")
        found = [(r.line, r.verdict, r.detail) for r in self.results("names") if r.line]
        self.assertEqual([(line, verdict) for line, verdict, _ in found], [(3, "pass"), (5, "fail"), (7, "pass"), (9, "pass")])
        self.assertIn("allowed here (captions, sources)", found[0][2])
        self.assertIn("lets it stand only in captions, sources, citations", found[1][2])

    def test_a_name_with_no_places_fails_everywhere_as_before(self):
        self.settings('[assay]\nforbidden = ["Kestrel"]')
        self.draft("*Exhibit 1. Source: Kestrel.*\n")
        self.assertEqual(self.problems("names"), [(1, "fail", "Kestrel")])

    def test_places_that_cant_be_used_are_refused(self):
        self.draft("Revenue fell.\n")
        for extra in ('[assay]\nforbidden = ["Kestrel"]\n\n[assay.allowed]\n"Osprey" = ["captions"]',
                      '[assay]\nforbidden = ["Kestrel"]\n\n[assay.allowed]\n"Kestrel" = ["footnotes"]'):
            with self.subTest(extra):
                self.ws.config_path.write_text((CODE_ROOT / "example" / "workspace.toml").read_text(encoding="utf-8") + "\n" + extra + "\n",
                                               encoding="utf-8")
                with self.assertRaises(ValueError):
                    judge.judge(self.ws, self.con)


class Judgments(Judged):
    def test_a_judgment_passes_only_attributed_or_cited(self):
        self.settings(r"""[assay]
judgments = ['\bshould\b']""")
        self.draft("# Draft\n\nNorthbridge should cut costs. In the author's view, Northbridge should hire.\n"
                   "Northbridge should sell the line (Roe 2024).\n")
        found = [(r.line, r.verdict) for r in self.results("judgments")]
        self.assertEqual(found, [(3, "fail"), (3, "pass"), (4, "pass")])
        self.assertEqual(self.results(judge.VERDICT)[0].verdict, judge.FAIL)

    def test_no_list_means_no_check(self):
        self.draft("Northbridge should cut costs.\n")
        self.assertEqual(self.results("judgments"), [])


class Plans(Judged):
    def test_a_plan_for_a_period_begun_by_the_cutoff_is_a_warning(self):
        self.settings("[assay]\ncutoff = 2026-10-31")
        self.draft("# Draft\n\nThe Harbor plant is planned to open in the second half of 2026.\n"
                   "In March 2025 Northbridge said it plans to open a plant by 2027, and expects to hire in Q1 2027.\n"
                   "The merger was expected to close in the first quarter of 2024 (Roe 2026).\n"
                   "Its materials plan met a rule from September 2025, with lower expected growth in 2025.\n"
                   "It aims to finish by 2025, and will ship on 3 December 2026 and in mid-2026.\n")
        found = [(r.line, r.verdict, r.item) for r in self.results("plans")]
        self.assertEqual(found, [(3, "warn", "the second half of 2026"), (5, "warn", "the first quarter of 2024"),
                                 (7, "warn", "by 2025"), (7, "warn", "mid-2026")])
        detail = next(r.detail for r in self.results("plans") if r.line == 3)
        self.assertIn("('planned') for a period that was under way by the data cut-off of 2026-10-31", detail)
        self.assertIn("had ended", next(r.detail for r in self.results("plans") if r.line == 5))
        self.assertEqual(judge.rules(self.ws).digestible()["cutoff"], ["2026-10-31"])

    def test_no_cutoff_means_no_check_and_a_bad_one_is_refused(self):
        self.draft("The Harbor plant is planned to open in the second half of 2026.\n")
        self.assertEqual(self.results("plans"), [])
        self.settings('[assay]\ncutoff = "31 October 2026"')
        with self.assertRaises(ValueError) as refused:
            judge.judge(self.ws, self.con)
        self.assertIn("must be a date, as cutoff = 2026-10-31", str(refused.exception))

    def test_a_cutoff_written_as_a_string_will_do(self):
        self.settings('[assay]\ncutoff = "2026-10-31"')
        self.draft("The Harbor plant is planned to open in the second half of 2026.\n")
        self.assertEqual([r.verdict for r in self.results("plans")], ["warn"])


class WordDrafts(Judged):
    def test_a_word_document_in_the_drafts_folder_is_judged_as_text(self):
        write_docx(self.ws.root / "drafts" / "report.docx", [
            ("Heading1", "Northbridge"), "In 2025 revenue was $551.1M, with 1,757 staff.",
            [["Item", "2025"], ["Margin", "41.2%"], ["Orders", "99.9"]]])
        found = [(r.draft, r.line, r.verdict, r.item) for r in self.results("numbers") if r.verdict != judge.PASS]
        self.assertEqual(found, [("report.docx", 8, "fail", "99.9")])

    def test_one_that_cant_be_read_is_said(self):
        (self.ws.root / "drafts" / "broken.docx").write_bytes(b"not a zip file")
        _, err, code = self.run_judge()
        self.assertEqual(code, 1)
        self.assertIn("broken.docx can't be read as a Word document", err)


class Claims(Judged):
    def test_a_percentage_in_a_rule_is_found_however_the_draft_writes_it(self):
        self.settings(r"""[assay]
forbidden = ['margin of 35%']
unsupported = ['uptime by 35%', 'cut cost by 12 percent']
judgments = ['a poor 35%']""")
        for written in ("35%", "35 percent", "35-percent", "35 per cent", "35 pct"):
            with self.subTest(written):
                self.draft(f"Raised uptime by {written} on it. We have not cut cost by 12%.\n\nA margin of {written}.\n\nThat was a poor {written} of it.\n")
                self.assertEqual([(r.verdict, r.item) for r in self.results("claims")],
                                 [("fail", f"Raised uptime by {written} on it."), ("pass", "cut cost by 12%")])
                self.assertEqual([(r.line, r.verdict, r.item) for r in self.results("names")], [(3, "fail", f"margin of {written}")])
                self.assertEqual([(r.line, r.verdict) for r in self.results("judgments")], [(5, "fail")])

    def test_an_unsupported_claim_fails_unless_the_sentence_denies_it(self):
        self.settings('[assay]\nunsupported = ["record year"]')
        self.draft("# Draft\n\nIt was a record year for the company.\nIt was not a record year.\n")
        found = [(r.line, r.verdict, r.item) for r in self.results("claims")]
        self.assertEqual(found, [(3, "fail", "It was a record year for the company."), (4, "pass", "record year")])

    def test_a_draft_without_one_passes(self):
        self.settings('[assay]\nunsupported = ["record year"]')
        self.draft("Revenue fell.\n")
        [result] = self.results("claims")
        self.assertEqual(result.verdict, judge.PASS)

    def test_settings_that_cant_be_used_are_refused(self):
        self.draft("Revenue fell.\n")
        self.settings('[assay]\nunsupported = ["record (year"]')
        with self.assertRaises(ValueError):
            judge.judge(self.ws, self.con)
        _, err, code = self.run_judge()
        self.assertIn("isn't a regular expression", err)
        self.assertEqual(code, 1)


class Seal(Judged):
    def seal(self):
        return self.results(judge.VERDICT)[0].item

    def test_the_seal_changes_with_the_draft_and_the_notes_and_is_recorded(self):
        path = self.draft("Revenue was $551.1M.\n")
        first = self.seal()
        self.assertEqual(self.seal(), first)
        self.assertEqual(judge.stale(self.ws, self.con, path), [])
        self.draft("Revenue was $551.1M, as reported.\n")
        self.assertEqual(judge.stale(self.ws, self.con, path), ["draft"])
        second = self.seal()
        self.assertNotEqual(second, first)
        note = self.ws.root / "research" / "02_judge.md"
        note.write_text(NOTE.replace("1,757", "1,758"), encoding="utf-8")
        self.assertEqual(judge.stale(self.ws, self.con, path), ["notes"])
        third = self.seal()
        self.assertNotIn(third, (first, second))
        self.settings('[assay]\nforbidden = ["Kestrel"]')
        self.assertEqual(judge.stale(self.ws, self.con, path), ["rules"])
        rows = self.con.execute("SELECT seal, verdict FROM assay_verdicts WHERE draft='01_draft.md'").fetchall()
        self.assertEqual({seal for seal, _ in rows}, {first, second, third})
        self.assertEqual({verdict for _, verdict in rows}, {judge.PASS})
        # An address accepted is part of the rules a pass was given under.
        fourth = self.seal()
        self.settings('[assay.accept_addresses]\n"https://doi.org/10.0000/frames.2019" = "a framework article"')
        self.assertEqual(judge.stale(self.ws, self.con, path), ["rules"])
        self.assertNotEqual(self.seal(), fourth)

    def test_the_seal_names_the_version_of_the_assay_that_judged(self):
        path = self.draft("Revenue was $551.1M.\n")
        parts = judge.seal_parts(path, judge.fact_bank(self.ws, self.con), judge.rules(self.ws))
        self.assertEqual(parts[assay_seal.CHECKER_KEY], assay.__version__)

    def test_a_draft_never_judged_has_no_seal_to_go_stale(self):
        self.assertIsNone(judge.stale(self.ws, self.con, self.draft("Revenue fell.\n")))


class Run(Judged):
    def test_the_exit_status_says_whether_a_draft_failed(self):
        self.draft("Revenue was $551.1M.\n", "01_good.md")
        out, _, code = self.run_judge()
        self.assertEqual(code, 0)
        self.assertIn("01_good.md: PASS", out)
        self.source(ANNUAL, "Operating loss was 12,400 thousand.")
        self.draft("The operating loss was $12.4M.\n", "02_warned.md")
        out, _, code = self.run_judge()
        self.assertEqual(code, 0)
        self.assertIn("WARN numbers 02_warned.md:1 '$12.4M'", out)
        self.draft("Revenue was $560M.\n", "03_bad.md")
        out, _, code = self.run_judge()
        self.assertEqual(code, 1)
        self.assertIn("FAIL numbers 03_bad.md:1 '$560M'", out)
        self.assertRegex(out, r"03_bad\.md: FAIL \(1 failed, 0 warned, on numbers, quotations, titles, links\), seal [0-9a-f]{12}\n")
        with (self.ws.data / judge.REPORT).open(encoding="utf-8") as report:
            rows = list(csv.DictReader(report))
        self.assertEqual({row["draft"] for row in rows}, {"01_good.md", "02_warned.md", "03_bad.md"})

    def test_named_drafts_alone_are_judged(self):
        self.draft("Revenue was $560M.\n", "01_bad.md")
        self.draft("Revenue was $551.1M.\n", "02_good.md")
        out, _, code = self.run_judge("02_good.md")
        self.assertEqual(code, 0)
        self.assertNotIn("01_bad.md", out)
        _, err, code = self.run_judge("03_missing.md")
        self.assertIn("No such draft", err)
        self.assertEqual(code, 1)

    def test_no_drafts_is_said_and_isnt_a_failure(self):
        _, err, code = self.run_judge()
        self.assertIn("No drafts to judge", err)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()


QUOTED = """# Quoted notes

Fictional, for the tests.

## 1. What was said (S1)

- The chief executive said "We chose to protect the margin rather than chase volume" (S1).

## Gaps and cautions

- A blog says the chair called it "a reckoning for the whole board". Nothing confirms it.

## Sources

- **S1.** Northbridge Robotics. Annual report. https://example.com/northbridge/annual-2025.html
"""


class Quotations(Judged):
    """Each quotation in a draft is held to the notes, read as `check` reads one in a note: word for word, with only
    what doesn't change its meaning evened out (#30)."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_quoted.md").write_text(QUOTED, encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)

    def found(self):
        return [(r.line, r.verdict, r.item) for r in self.results("quotations") if r.line]

    def test_a_quotation_the_notes_give_word_for_word_passes(self):
        self.draft('# Draft\n\nIts chief executive said they "chose to protect the margin rather than chase volume".\n')
        self.assertEqual(self.found(), [])
        [summary] = self.results("quotations")
        self.assertEqual(summary.detail, "every quotation is in the notes")

    def test_quoting_may_change_the_first_letters_case_cut_words_and_use_curly_marks(self):
        self.draft("# Draft\n\nThe chief executive said “we chose to protect the margin … volume”.\n")
        self.assertEqual(self.found(), [])

    def test_a_quotation_in_neither_the_notes_nor_a_source_fails(self):
        self.draft('# Draft\n\nThe chief executive called it "a year of bold reinvention" (Northbridge Robotics 2026).\n')
        [result] = [r for r in self.results("quotations") if r.line]
        self.assertEqual((result.line, result.verdict, result.item), (3, judge.FAIL, "a year of bold reinvention"))
        self.assertIn("not in the notes, and no source they cite has been fetched", result.detail)
        self.assertEqual(self.results(judge.VERDICT)[0].verdict, judge.FAIL)
        self.source(ANNUAL, "Annual report. A year of discipline.")
        [result] = [r for r in self.results("quotations") if r.line]
        self.assertEqual(result.verdict, judge.FAIL)
        self.assertIn("not in the notes, nor in the text of a source they cite", result.detail)

    def test_a_word_changed_fails_and_says_where_it_parts(self):
        self.draft('# Draft\n\nThe chief executive said "We chose to protect the margin rather than chase growth".\n')
        [result] = [r for r in self.results("quotations") if r.line]
        self.assertEqual(result.verdict, judge.FAIL)
        self.assertIn('it parts at "growth"', result.detail)

    def test_capitals_alone_are_named(self):
        self.draft('# Draft\n\nThe chief executive said "We chose to Protect the Margin rather than chase volume".\n')
        [result] = [r for r in self.results("quotations") if r.line]
        self.assertEqual(result.verdict, judge.FAIL)
        self.assertIn("capital letters are ignored", result.detail)

    def test_a_quotation_only_a_cited_source_holds_is_a_warning(self):
        self.source(ANNUAL, "Annual report. The chief executive wrote that the year called for discipline before growth.")
        self.draft('# Draft\n\nThe year called for "discipline before growth".\n')
        [result] = [r for r in self.results("quotations") if r.line]
        self.assertEqual((result.verdict, result.item), (judge.WARN, "discipline before growth"))
        self.assertIn(f"supported by a source, not by the notes ({ANNUAL})", result.detail)
        self.assertEqual(self.results(judge.VERDICT)[0].verdict, judge.WARN)

    def test_the_gaps_approve_no_quotation(self):
        self.draft('# Draft\n\nThe chair called it "a reckoning for the whole board".\n')
        self.assertEqual(self.found(), [(3, "fail", "a reckoning for the whole board")])

    def test_a_blockquote_is_a_quotation_too(self):
        self.draft("# Draft\n\nThe chief executive wrote:\n\n> We chose to protect the margin rather than chase sales.\n")
        self.assertEqual(self.found(), [(5, "fail", "We chose to protect the margin rather than chase sales.")])

    def test_code_and_addresses_arent_quotations(self):
        self.draft('# Draft\n\nRun `grep "bold reinvention"` to find it.\n')
        self.assertEqual(self.found(), [])

    def test_a_document_that_isnt_a_source_and_a_record_are_left_alone(self):
        self.settings('[check.quotations]\nnot_sources = ["brief"]\n\n[drafts]\nrecords = ["Prompt log"]')
        self.draft('# Draft\n\nThe brief asks for "a bold reinvention plan".\n\n## Prompt log\n\nI asked for "something punchy".\n')
        self.assertEqual(self.found(), [])
        self.assertIn("brief", judge.rules(self.ws).digestible()["not sources"])

    def test_a_draft_with_no_quotation_passes_the_check(self):
        self.draft("# Draft\n\nRevenue was $551.1M.\n")
        [result] = self.results("quotations")
        self.assertEqual((result.verdict, result.detail), (judge.PASS, "every quotation is in the notes"))


class RoundingBound(Judged):
    """A rounding passes only against a line of the notes about what the sentence says, for its period: the opposite of
    a figure the notes give for something else, or for another year (#61). A refused rounding is a warning, unless the
    line it rounds gives the figure for a year the sentence plainly names as another (#81). The example notes give the
    gross margin as 41.2% for 2025 and 44.9% for 2024."""

    def numbers(self):
        return [(r.verdict, r.item) for r in self.results("numbers") if r.line]

    def test_a_rounding_inside_an_invented_quotation_doesnt_pass(self):
        self.draft('# Draft\n\nThe chief executive said "we expect margins to recover to 45% next year."\n')
        self.assertEqual(self.numbers(), [("warn", "45%")])
        self.assertEqual([r.verdict for r in self.results("quotations") if r.line], ["fail"])

    def test_a_rounding_of_a_dated_figure_isnt_one_for_the_year_ahead(self):
        # "Next year" names no year: the figure the notes give for 2024 may or may not be the one meant (#81).
        self.draft("# Draft\n\nManagement expects the gross margin to recover to 45% next year.\n")
        self.assertEqual(self.numbers(), [("warn", "45%")])

    def test_a_rounding_of_another_years_figure_doesnt_pass(self):
        self.draft("# Draft\n\nThe gross margin was 45% in 2025.\n")
        self.assertEqual(self.numbers(), [("fail", "45%")])
        self.draft("# Draft\n\nThe gross margin was 45% in 2024.\n")
        self.assertEqual(self.numbers(), [("pass", "45%")])
        self.draft("# Draft\n\nThe gross margin was 41% in 2025, down from 45% in 2024.\n")
        self.assertEqual(self.numbers(), [("pass", "41%"), ("pass", "45%")])

    def test_a_rounding_of_a_figure_for_something_else_doesnt_pass(self):
        self.draft("# Draft\n\nStaff turnover was 45% in 2024.\n")
        self.assertEqual(self.numbers(), [("warn", "45%")])

    def test_a_draft_tables_year_is_its_period(self):
        self.draft("# Draft\n\n| Year | Gross margin |\n|---|---|\n| 2024 | 45% |\n| 2025 | 45% |\n")
        self.assertEqual(self.numbers(), [("pass", "45%"), ("fail", "45%")])

    def test_a_rounding_with_nothing_to_tell_it_apart_still_passes(self):
        # No year and nothing ahead: the sentence can't be told from one about 2024, so the rounding stands.
        self.draft("# Draft\n\nThe gross margin was about 45%.\n")
        self.assertEqual(self.numbers(), [("pass", "45%")])
        self.draft("# Draft\n\nIt came to 45%.\n")
        self.assertEqual(self.numbers(), [("pass", "45%")])

    def test_a_citations_year_isnt_the_sentences_period(self):
        self.draft("# Draft\n\nThe gross margin was 45% in 2024 (Northbridge Robotics 2026).\n")
        self.assertEqual(self.numbers(), [("pass", "45%")])


class RoundingPeriodRead(Judged):
    """The period a rounding is held to is the figure's own, read from its clause: a comparative ("down from 45%", "the
    year before"), a date, a title or another clause's year leaves it unread, and an unread period binds (#61, #55)."""

    def verdicts(self, text):
        self.draft("# Draft\n\n" + text + "\n")
        return [(r.verdict, r.item) for r in self.results("numbers") if r.line]

    def test_comparatives_with_no_year_of_their_own_still_round(self):
        for text in ("The gross margin fell to 41% in 2025, down from 45%.",
                     "In 2025 the gross margin was 41%, against 45% in the prior year.",
                     "The gross margin was 41% in 2025 from 45% the year before."):
            with self.subTest(text):
                self.assertEqual(self.verdicts(text), [("pass", "41%"), ("pass", "45%")])

    def test_a_date_a_founding_year_or_a_reports_year_isnt_the_period(self):
        for text in ("On 12 March 2026 the company reported a gross margin of 41%.",
                     "The 2026 annual report gives a gross margin of 41%.",
                     "Founded in 2010, the company now runs a gross margin of about 41%.",
                     "Revenue was $551M, up from 2024.",
                     "Revenue was $551M, compared with 2024.",
                     "The gross margin was 41%, the best since 2019."):
            with self.subTest(text):
                self.assertEqual([v for v, _ in self.verdicts(text)], ["pass"])

    def test_a_period_ahead_in_another_clause_doesnt_reach_the_figure(self):
        for text in ("The gross margin was 45% in 2024 and fell the next year.",
                     "In 2024 the gross margin was 45%, though management warned of a harder coming year."):
            with self.subTest(text):
                self.assertEqual(self.verdicts(text), [("pass", "45%")])

    def test_each_figure_takes_its_own_clauses_year(self):
        self.assertEqual(self.verdicts("The gross margin was 41% in 2024 and 45% in 2025."), [("fail", "41%"), ("fail", "45%")])
        # A comparative's year is read too loosely to fail on: "from 41% in 2024" is a warning (#81).
        self.assertEqual(self.verdicts("The gross margin rose to 45% in 2025 from 41% in 2024."), [("fail", "45%"), ("warn", "41%")])
        # So is a year a sentence opens on, which may run into clauses about another period (#81).
        self.assertEqual(self.verdicts("In 2025, the gross margin was 45%."), [("warn", "45%")])

    def test_a_fiscal_year_is_a_year(self):
        self.assertEqual(self.verdicts("The gross margin was 45% in FY2025."), [("fail", "45%")])
        self.assertEqual(self.verdicts("The gross margin was 45% in FY24."), [("pass", "45%")])

    def test_a_draft_tables_prior_year_column_isnt_the_rows_year(self):
        self.assertEqual(self.verdicts("| Year | Gross margin | Prior year |\n|---|---|---|\n| 2025 | 41% | 45% |"),
                         [("pass", "41%"), ("pass", "45%")])
        self.assertEqual(self.verdicts("| Gross margin | 2025 | 2024 |\n|---|---|---|\n| Northbridge | 41% | 45% |"),
                         [("pass", "41%"), ("pass", "45%")])
        self.assertEqual(self.verdicts("| Gross margin | 2025 | 2024 |\n|---|---|---|\n| Northbridge | 45% | 41% |"),
                         [("fail", "45%"), ("fail", "41%")])

    def test_a_refused_rounding_says_why(self):
        self.draft("# Draft\n\nThe gross margin was 45% in 2025.\n")
        [found] = [r for r in self.results("numbers") if r.line]
        self.assertIn("rounds 44.9%, which the notes give for 2024", found.detail)
        self.draft('# Draft\n\nThe chief executive said "the margin was 45%".\n')
        [found] = [r for r in self.results("numbers") if r.line]
        self.assertIn("inside a quotation", found.detail)

    def test_a_figure_only_a_notes_heading_gives_still_rounds(self):
        (self.ws.root / "research" / "03_heading.md").write_text(
            "# Heading\n\n## 1. Operating margin fell to 11.87% (S1)\n\n- More detail (S1).\n", encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)
        self.assertEqual(self.verdicts("The operating margin fell to 11.9%."), [("pass", "11.9%")])

    def test_the_notes_side_reads_its_figures_own_year(self):
        (self.ws.root / "research" / "03_years.md").write_text(
            "# Years\n\n## 1. Results 2025 (S1)\n\n- Operating margin a year earlier: 12.36% (S1).\n"
            "- Net margin of 9.87%, the best since 2019 (S1).\n- Order margin was 7.21% in 2025 against 6.54% in 2024 (S1).\n",
            encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)
        self.assertEqual(self.verdicts("The operating margin was 12.4% in 2024."), [("pass", "12.4%")])
        self.assertEqual(self.verdicts("The net margin was 9.9% in 2025."), [("pass", "9.9%")])
        # The notes give 6.54% in a comparative clause: a warning, not a failure (#81).
        self.assertEqual(self.verdicts("The order margin was 6.5% in 2025."), [("warn", "6.5%")])
        self.assertEqual(self.verdicts("The order margin was 7.2% in 2024."), [("fail", "7.2%")])
        self.assertEqual(self.verdicts("The order margin was 6.5% in 2024."), [("pass", "6.5%")])

    def test_a_headings_words_alone_dont_bind_a_rounding(self):
        (self.ws.root / "research" / "03_larkspur.md").write_text(
            "# Larkspur\n\n## 1. Larkspur Printing (S1)\n\n- Operating margin: 11.87% (S1).\n", encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)
        self.assertEqual(self.verdicts("Larkspur Printing's revenue grew 12%."), [("warn", "12%")])
        self.assertEqual(self.verdicts("Larkspur Printing's operating margin was 12%."), [("pass", "12%")])


ROUNDED = """# Rounded

Fictional, for the tests.

## 1. Results (S1)

- Revenue change: +6.8% (812.4 against 760.9).
- Licence fee change: +6.4% (S1).
- Order intake grew 9.2% on the year (S1).
- Staff at year end: 4,215 (S1).
- The proposed dividend is $0.62 per share, after an interim dividend of 30 cents (S1).
"""


class RoundedAsWritten(Judged):
    """A correct rounding of a figure the notes give passes with its reason: one digit of a percentage, "7%" for 6.8%,
    on a line about what the sentence says, and a whole number's trailing zeros after "some" or "about", "some 4,200"
    for 4,215 (#55). Neither is taken for a figure it doesn't round, or for a line about something else."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_rounded.md").write_text(ROUNDED, encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)

    def verdicts(self, text):
        self.draft("# Draft\n\n" + text + "\n")
        return [(r.verdict, r.item) for r in self.results("numbers") if r.line]

    def detail(self, text):
        self.draft("# Draft\n\n" + text + "\n")
        [found] = [r for r in self.results("numbers") if r.line]
        return found.detail

    def test_a_percentage_to_one_digit_rounds_the_notes_figure(self):
        self.assertEqual(self.verdicts("Revenue grew in 2025, up 7% on the year before."), [("pass", "7%")])
        self.assertIn("rounds 6.8%, which the notes give", self.detail("Revenue rose 7% on the year before."))
        self.assertEqual(self.verdicts("Order intake rose about 9%."), [("pass", "9%")])

    def test_a_percentage_to_one_digit_rounds_nothing_it_doesnt_round(self):
        # 6.4% is 6% to a whole percent, not 7%: 7% rounds only the revenue change, on a line about something else.
        self.assertEqual(self.verdicts("Licence fees rose 7%."), [("warn", "7%")])
        self.assertIn("doesn't round 6.4%", self.detail("Licence fees rose 7%."))
        self.assertEqual(self.verdicts("Revenue rose 8% on the year before."), [("fail", "8%")])

    def test_a_percentage_to_one_digit_needs_a_line_about_what_its_sentence_says(self):
        # 6.8% is the revenue change: a sentence about turnover, or about nothing it names, isn't held to it.
        self.assertEqual(self.verdicts("Staff turnover rose 7%."), [("warn", "7%")])
        self.assertEqual(self.verdicts("It rose 7%."), [("warn", "7%")])
        self.assertIn("shares no describing word", self.detail("Staff turnover rose 7%."))

    def test_trailing_zeros_after_a_word_of_approximation_round(self):
        for text in ("The company ended the year with some 4,200 employees.", "Staff numbered about 4,200 at year end.",
                     "The workforce numbered roughly 4,200 at year end."):
            with self.subTest(text):
                self.assertEqual([verdict for verdict, _ in self.verdicts(text)], ["pass"])
        self.assertIn("rounds 4215, which the notes give", self.detail("The company had some 4,200 employees."))

    def test_trailing_zeros_round_only_what_they_round_and_only_when_approximate(self):
        self.assertEqual(self.verdicts("The company ended the year with some 4,300 employees."), [("fail", "4,300")])
        # Written without a word of approximation, 4,200 is read as written, to the unit.
        self.assertEqual(self.verdicts("The company ended the year with 4,200 employees."), [("fail", "4,200")])
        # A word that gives a direction says more than a rounding: 4,215 isn't nearly 4,200.
        self.assertEqual(self.verdicts("The company ended the year with nearly 4,200 employees."), [("fail", "4,200")])
        self.assertEqual(self.verdicts("Licence fees came to some 4,200."), [("warn", "4,200")])
        # Given to one figure after a word of approximation, 4,000 rounds 4,215 and stands within a tenth of it (#77).
        self.assertEqual(self.verdicts("Staff numbered roughly 4,000 at year end."), [("pass", "4,000")])

    def test_a_figure_in_cents_is_the_notes_figure_in_whole_units(self):
        # A figure the notes hold passes with nothing to say.
        self.assertEqual(self.verdicts("The proposed dividend is 62 cents per share."), [])
        self.assertEqual(self.verdicts("The interim dividend was $0.30."), [])
        self.assertEqual(self.verdicts("The proposed dividend is 63 cents per share."), [("fail", "63 cents")])

    def test_a_figure_in_cents_is_no_figure_in_whole_units(self):
        # The notes' 30 cents is no $30, and their $0.62 no 62 dollars' worth of cents written as $62 (#78).
        self.assertEqual(self.verdicts("The interim dividend was $30."), [("fail", "$30")])
        self.assertEqual(self.verdicts("The proposed dividend is $62 per share."), [("fail", "$62")])
        self.assertEqual(self.verdicts("The payout came to $620,000."), [("fail", "$620,000")])


class QuotationsRead(Judged):
    """What looks like a quotation and isn't one, and a quotation the notes hold only as their own words."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_quoted.md").write_text(QUOTED, encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)

    def found(self, text):
        self.draft("# Draft\n\n" + text + "\n")
        return [(r.verdict, r.item) for r in self.results("quotations") if r.line]

    def test_inch_marks_and_coordinates_arent_quotation_marks(self):
        self.assertEqual(self.found('It sells a 12" arm and a 15" arm. The gross margin was about 45% in 2024.'), [])
        self.assertEqual(self.found("The arm reaches 5'10\" at full stretch, and 6'2\" with the extension."), [])
        self.draft('# Draft\n\n- Arm length: 12"\n- Gross margin in 2024: 45%\n- Grip width: 3"\n')
        self.assertIn(("pass", "45%"), [(r.verdict, r.item) for r in self.results("numbers") if r.line])

    def test_a_term_in_quotation_marks_is_a_warning(self):
        self.assertEqual(self.found('The so-called "turnaround" never came, and the "new normal" arrived.'),
                         [("warn", "turnaround"), ("warn", "new normal")])

    def test_a_title_the_drafts_own_reference_list_gives_passes(self):
        self.assertEqual(self.found('Doe wrote "Hands Across the Sea of Robots" (Doe 2024).\n\n## References\n\n'
                                    '- Doe, J. 2024. "Hands Across the Sea of Robots." Press.'), [])

    def test_words_the_notes_give_only_as_their_own_are_a_warning(self):
        [(verdict, item)] = self.found('The chief executive said "research spending fell to $77.3M".')
        self.assertEqual((verdict, item), ("warn", "research spending fell to $77.3M"))

    def test_a_quotation_must_match_whole_words(self):
        self.assertEqual([v for v, _ in self.found('He said "rotect the margin rather than chase vol".')], ["fail"])

    def test_a_callout_isnt_a_quotation_and_an_attribution_isnt_part_of_one(self):
        self.assertEqual(self.found("> [!NOTE]\n> The gross margin was 45% in 2024."), [])
        self.assertEqual(self.found("> We chose to protect the margin rather than chase volume.\n> — the chief executive"), [])

    def test_a_miss_counts_the_words_matched_whatever_the_first_letters_case(self):
        self.draft('# Draft\n\nHe said "we chose to protect the margin rather than chase sales".\n')
        [found] = [r for r in self.results("quotations") if r.line]
        self.assertIn("the first 9 of 10 words are in the notes", found.detail)


class HeldNotes(Judged):
    """A test that writes the notes it reads, and reads what the numbers check says of a draft's sentence."""

    def notes(self, text, source=None):
        (self.ws.root / "research" / "03_held.md").write_text(
            "# Held\n\nFictional, for the tests.\n\n## 1. Results (S1)\n\n" + text
            + "\n\n## Sources\n\n- **S1.** Northbridge Robotics. Annual report. " + ANNUAL + "\n", encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)
        if source is not None:
            self.source(ANNUAL, source)

    def verdicts(self, text):
        self.draft("# Draft\n\n" + text + "\n")
        return [(r.verdict, r.item) for r in self.results("numbers") if r.line]

    def detail(self, text):
        self.draft("# Draft\n\n" + text + "\n")
        [found] = [r for r in self.results("numbers") if r.line]
        return found.detail


class RoundingHeldToItsLine(HeldNotes):
    """A rounding is held to what the line it rounds says of its figure: which way it moved, what it measures, the
    year it's for and how far from it the draft's figure stands (#77). Each test writes the notes it reads."""

    def test_a_rounding_keeps_the_direction_the_notes_give(self):
        self.notes("- Licence revenue fell 6.8% on the year (S1).")
        self.assertEqual(self.verdicts("Licence revenue rose 7%."), [("fail", "7%")])
        self.assertIn("a fall", self.detail("Licence revenue rose 7%."))
        self.assertEqual(self.verdicts("Licence revenue fell 7%."), [("pass", "7%")])
        self.assertEqual(self.verdicts("Licence revenue came to 7% less than the year before."), [("pass", "7%")])
        self.notes("- Licence revenue change: +6.8% (S1).")
        self.assertEqual(self.verdicts("Licence revenue fell 7%."), [("fail", "7%")])
        self.assertEqual(self.verdicts("Licence revenue was down 7% on the year."), [("fail", "7%")])
        self.assertEqual(self.verdicts("Licence revenue was up 7% on the year."), [("pass", "7%")])
        self.notes("- Licence revenue change: -7.36% (S1).")
        self.assertEqual(self.verdicts("Licence revenue rose 7.4%."), [("fail", "7.4%")])
        self.assertEqual(self.verdicts("Licence revenue fell 7.4%."), [("pass", "7.4%")])

    def test_only_the_whole_words_for_staff_name_staff(self):
        from drillcore import research
        for text in ("Employment tribunal claims", "Workflow automations", "Employer pension contributions",
                     "Return on capital employed"):
            with self.subTest(text):
                self.assertNotIn("staff", research.describing_words(text))
        for text in ("employees", "Headcount", "the workforce", "employed", "Staff"):
            with self.subTest(text):
                self.assertIn("staff", research.describing_words(text))
        self.notes("- Employment tribunal claims: 4,215 (S1).\n- Workflow automations: 3,180 (S1).")
        self.assertEqual(self.verdicts("Staff numbered some 4,200."), [("warn", "4,200")])
        self.assertIn("doesn't round 1820, which the notes give at 01_northbridge.md:12", self.detail("Staff numbered some 4,200."))
        self.assertEqual(self.verdicts("Staff numbered some 3,200."), [("warn", "3,200")])

    def test_a_word_of_approximation_rounds_to_no_more_than_a_tenth_and_never_from_halfway(self):
        # Each such refusal is a warning: the figure is the notes' to one digit, only loosely (#81).
        self.notes("- Licences sold: 550 (S1).\n- Seats sold: 1,450 (S1).\n- Kiosks installed: 1,040 (S1).")
        for text in ("Licences sold came to about 1,000.", "Licences sold came to around 500.",
                     "Licences sold came to ~600.", "Seats sold came to about 1,000."):
            with self.subTest(text):
                self.assertEqual([v for v, _ in self.verdicts(text)], ["warn"])
        self.assertEqual(self.verdicts("Kiosks installed came to about 1,000."), [("pass", "1,000")])
        self.assertIn("rounds 550, which the notes give at 03_held.md:7, but 550 stands halfway between two figures given "
                      "to one significant figure", self.detail("Licences sold came to around 500."))
        self.assertIn("rounds 1450, which the notes give at 03_held.md:8, but a figure given to one significant figure is "
                      "taken for one no more than 10% from it", self.detail("Seats sold came to about 1,000."))
        self.assertEqual(self.verdicts("Licences sold came to about 550."), [])

    def test_a_whole_percent_rounds_a_rate_of_1pct_or_more_and_stays_within_a_tenth_of_a_smaller_one(self):
        self.notes("- Licence revenue rose 0.6% (S1).\n- Seat revenue rose 2.6% (S1).\n- Kiosk revenue rose 6.6% (S1).\n"
                   "- Order revenue rose 0.96% (S1).")
        self.assertEqual(self.verdicts("Licence revenue rose 1%."), [("warn", "1%")])
        self.assertIn("for a rate under 1%", self.detail("Licence revenue rose 1%."))
        self.assertEqual(self.verdicts("Order revenue rose 1%."), [("pass", "1%")])
        # 3% is 2.6% to a whole percent, as 7% is 6.6%: a rate is given so (#77).
        self.assertEqual(self.verdicts("Seat revenue rose 3%."), [("pass", "3%")])
        self.assertEqual(self.verdicts("Kiosk revenue rose 7%."), [("pass", "7%")])

    def test_a_rounded_count_is_held_to_its_columns_year(self):
        self.notes("| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |")
        self.assertEqual(self.verdicts("There were some 4,200 employees in 2025."), [("pass", "4,200")])
        self.assertEqual(self.verdicts("There were some 4,000 employees in 2024."), [("pass", "4,000")])
        self.assertEqual(self.verdicts("There were some 4,200 employees in 2024."), [("fail", "4,200")])
        # 4,000 rounds 4,215 too, to the thousand, and within a tenth of it.
        self.assertEqual(self.verdicts("There were some 4,000 employees in 2025."), [("pass", "4,000")])
        self.assertEqual(self.verdicts("There were some 3,900 employees in 2025."), [("fail", "3,900")])
        self.assertIn("for 2025", self.detail("There were some 4,200 employees in 2024."))

    def test_a_rounding_of_another_years_figure_fails_though_a_source_gives_it_more_exactly(self):
        self.notes("| Measure | 2025 | 2024 |\n|---|---|---|\n| Operating profit, £m | 48.2 | 51.7 |",
                   "Operating profit was £48.2m (2024: £51.7m).")
        self.assertEqual(self.verdicts("Operating profit was about £52m in 2025."), [("fail", "£52m")])
        self.assertEqual(self.verdicts("Operating profit was about £52m in 2024."), [("pass", "£52m")])

    def test_a_rounding_of_a_bracketed_comparatives_figure_is_a_warning_naming_its_year(self):
        # A bracketed comparative's year is read, but too loosely to fail on (#81); a source giving the figure more
        # exactly is still no support, since it's the same figure.
        self.notes("- Operating profit was £48.2m (2024: £51.7m) (S1).\n- Operating margin 11.1% (2024: 13.3%) (S1).",
                   "Operating profit was £48.2m (2024: £51.7m). Operating margin 11.1% (2024: 13.3%).")
        self.assertEqual(self.verdicts("Operating profit was about £52m in 2025."), [("warn", "£52m")])
        found = self.detail("Operating profit was about £52m in 2025.")
        self.assertIn("for 2024", found)
        self.assertNotIn("source", found)
        self.assertEqual(self.verdicts("The operating margin was about 13% in 2025."), [("warn", "13%")])
        self.assertEqual(self.verdicts("Operating profit was about £52m in 2024."), [("pass", "£52m")])
        # Of two comparatives in one bracket, each figure is the year named just before it.
        self.notes("- Sites open: 1,240 (2025: 1,180; 2024: 1,090) (S1).")
        self.assertEqual(self.verdicts("Some 1,100 sites were open in 2024."), [("pass", "1,100")])
        self.assertEqual(self.verdicts("Some 1,100 sites were open in 2025."), [("warn", "1,100")])

    def test_a_rounding_of_another_years_figure_a_source_gives_as_written_is_a_warning(self):
        self.notes("- Operating profit was £48.2m (2024: £51.7m) (S1).",
                   "Operating profit was £48.2m (2024: £51.7m). Guidance for 2025 was £52m.")
        [(verdict, item)] = self.verdicts("Operating profit was about £52m in 2025.")
        self.assertEqual((verdict, item), ("warn", "£52m"))

    def test_a_figure_the_notes_give_for_another_year_is_a_warning(self):
        self.notes("| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |")
        self.assertEqual(self.verdicts("Average employees were 4,215 in 2024."), [("warn", "4,215")])
        self.assertIn("for 2025", self.detail("Average employees were 4,215 in 2024."))
        self.assertEqual(self.verdicts("Average employees were 4,215 in 2025."), [])
        self.assertEqual(self.verdicts("Average employees were 4,215."), [])
        # The example notes give the gross margin as 41.2% for 2025 and 44.9% for 2024.
        self.assertEqual(self.verdicts("The gross margin was 44.9% in 2025."), [("warn", "44.9%")])
        self.assertEqual(self.verdicts("The gross margin was 41.2% in 2025, down from 44.9%."), [])

    def test_a_rounding_names_its_line_and_prefers_one_about_the_same_thing(self):
        self.notes("- Revenue change: +6.8% (S1).\n- Order intake grew 8.9%, ahead of revenue (S1).\n"
                   "- Licence revenue change: +9.4% (S1).")
        self.assertIn("03_held.md:7", self.detail("Revenue rose 7% on the year."))
        # Two lines round 9%: the one whose figure is the licence revenue's is the sentence's.
        found = self.detail("Licence revenue rose about 9%.")
        self.assertIn("rounds 9.4%", found)
        self.assertIn("03_held.md:9", found)

    def test_a_figure_to_one_digit_doesnt_round_one_the_notes_give_for_something_else(self):
        # The line names revenue, but gives 8.9% for order intake; the notes give revenue's change as 10.3%.
        self.notes("- Revenue change: +10.3% (S1).\n- Order intake grew 8.9%, ahead of revenue (S1).")
        self.assertEqual(self.verdicts("Revenue rose about 9%."), [("warn", "9%")])
        self.assertIn("doesn't round 10.3%, which the notes give at 03_held.md:7", self.detail("Revenue rose about 9%."))
        self.notes("- Order intake grew 8.9%, ahead of subscriptions (S1).")
        self.assertIn("but for Order intake", self.detail("Subscriptions rose about 9%."))
        # Given to two figures, it's a rounding as before, and names the line it rounds.
        self.notes("- Order intake grew 8.94%, ahead of revenue (S1).")
        self.assertIn("which the notes give at 03_held.md:7", self.detail("Revenue rose about 8.9%."))

    def test_a_refused_rounding_says_the_figure_it_doesnt_round(self):
        self.notes("- Cost change: +6.4% (S1).\n- Revenue change: +6.8% (S1).")
        found = self.detail("Cost was up 7%.")
        self.assertIn("6.4%", found)
        self.assertNotIn("about something else", found)

    def test_a_figure_in_cents_rounds_as_a_figure_in_dollars_does(self):
        self.notes("- The proposed dividend is $0.62 per share (S1).")
        self.assertEqual(self.verdicts("The proposed dividend is about $0.6 per share."), [("pass", "$0.6")])
        self.assertEqual(self.verdicts("The proposed dividend is about 60 cents per share."), [("pass", "60 cents")])
        self.assertEqual(self.verdicts("The proposed dividend is about 70 cents per share."), [("fail", "70 cents")])

    def test_where_nothing_tells_a_rounding_from_the_notes_figure_it_still_passes(self):
        # Neither a sign nor a word gives the notes' figure a direction.
        self.notes("- Licence revenue change: 6.8% (S1).")
        self.assertEqual(self.verdicts("Licence revenue fell 7%."), [("pass", "7%")])
        # A line giving two figures that round: the one for the sentence's year is the one taken.
        self.notes("| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 4,180 |")
        self.assertEqual(self.verdicts("There were some 4,200 employees in 2024."), [("pass", "4,200")])
        self.assertEqual(self.verdicts("There were some 4,200 employees in 2025."), [("pass", "4,200")])
        # The figure before a bracketed comparative isn't the comparative's year.
        self.notes("- Operating margin 11.1% (FY24: 13.3%) (S1).")
        self.assertEqual(self.verdicts("The operating margin was about 11% in 2025."), [("pass", "11%")])
        self.notes("- Staff at year end: 4,215 (S1).")
        self.assertEqual(self.verdicts("The company employed some 4,200 people."), [("pass", "4,200")])

    def test_a_figure_for_a_year_is_left_alone_where_the_notes_dont_say_its_year(self):
        self.notes("- Average employees were 4,215 (S1).")
        self.assertEqual(self.verdicts("Average employees were 4,215 in 2024."), [])
        self.notes("| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |")
        self.assertEqual(self.verdicts("Average employees were 4,215 next year."), [])
        self.assertEqual(self.verdicts("Average employees rose to 4,215 in 2025 from 3,980 in 2024."), [])
        self.assertEqual(self.verdicts("Average employees were 4,215, more than in 2024."), [])
        # A heading's year is too loose a reading to warn of every figure under it.
        self.notes("### Results for 2025\n\n- Average employees were 4,215 (S1).")
        self.assertEqual(self.verdicts("Average employees were 4,215 in 2024."), [])

    def test_a_figure_held_for_something_else_doesnt_round_one_moving_the_other_way(self):
        self.notes("- Staff turnover was 7.4% (S1).\n- Arm business return fell 7.36% (S1).")
        self.assertEqual(self.verdicts("The arm business return fell 7.4%."), [("pass", "7.4%")])
        self.assertEqual(self.verdicts("The arm business return rose 7.4%."), [("warn", "7.4%")])


# The notes' results table several cases below read: a margin and a change for 2025 and 2024.
RESULTS_TABLE = ("| Measure | 2025 | 2024 |\n|---|---|---|\n| Gross margin | 41.2% | 44.9% |\n"
                 "| Licence revenue change | +6.8% | -3.7% |")
# A results table whose last column gives each change against the year it names, not for it.
CHANGE_TABLE = "| Measure | 2025 | 2024 | {} |\n|---|---|---|---|\n| Licence revenue, £m | 412.6 | 386.3 | 6.8% |"
# A draft's table whose last column gives the change against the year it names.
DRAFT_CHANGE_TABLE = "| Measure | 2025 | {} |\n|---|---|---|\n| Licence revenue | £412.6m | 7% |"
# Lines of the notes for a profit measure, a growth rate and a margin, for 2025 and 2024.
PROFIT_TABLE = ("| Measure | 2025 | 2024 |\n|---|---|---|\n| Gross margin | 41.2% | 44.9% |\n"
                "| Licence revenue growth | 3.1% | 6.8% |\n| Profit before tax, £m | 48.2 | 51.7 |")


# Correct draft claims a rounding check must pass: each as (the notes' lines, the draft's sentence). The notes stand under
# "## 1. Results (S1)" with a source cited; every figure the draft writes must pass, whether held as written or rounded.
# Add a case to this table for every correct claim a change to the rounding rules was found to fail (#77, round 3).
ROUNDINGS_THAT_PASS = {
    "a comparative after a sentence opening on its year, from": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue rose to about £413m from about £380m."),
    "a comparative after a sentence opening on its year, against": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue was about £413m, against about £380m."),
    "a comparative after a sentence opening on its year, compared with": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue was about £413m, compared with about £380m."),
    "a comparative after a sentence opening on its year, up from": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue was about £413m, up from about £380m."),
    "a comparative after a sentence opening on its year, as written": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue rose to £412.6m from £380.1m."),
    "a comparative after a sentence opening on its year, in a table": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |",
        "In 2025, average employees numbered 4,215, up from about 4,000."),
    "a comparative with its own year after a sentence opening on another": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue was about £413m, up from about £380m in 2024."),
    "cents in the notes, rounded in cents": (
        "- The final dividend is 62.4 cents per share (S1).", "The final dividend is 62 cents per share."),
    "cents in the notes, rounded in dollars": (
        "- The final dividend is 62.4 cents per share (S1).", "The final dividend is $0.62 per share."),
    "cents in the notes, about a rounding in cents": (
        "- The final dividend is 62 cents per share (S1).", "The final dividend is about 60 cents per share."),
    "cents in the notes, about a rounding in dollars": (
        "- The final dividend is 62 cents per share (S1).", "The final dividend is about $0.6 per share."),
    "a small rate to a whole percent, 2.3%": ("- Licence revenue rose 2.3% (S1).", "Licence revenue rose 2%."),
    "a small rate to a whole percent, 1.4%": ("- Licence revenue rose 1.4% (S1).", "Licence revenue rose 1%."),
    "a small rate to a whole percent, 3.4%": ("- Licence revenue rose 3.4% (S1).", "Licence revenue rose 3%."),
    "a small rate to a whole percent, 3.6%": ("- Licence revenue rose 3.6% (S1).", "Licence revenue rose about 4%."),
    "a small rate to a whole percent, 2.6%": ("- Licence revenue rose 2.6% (S1).", "Licence revenue rose about 3%."),
    "a small rate to a whole percent, 1.6%": ("- Licence revenue rose 1.6% (S1).", "Licence revenue rose about 2%."),
    "a hedged count to the hundred": ("- Licences sold: 320 (S1).", "Licences sold came to about 300."),
    "a hedged count to the thousand": ("- Staff at year end: 4,215 (S1).", "Staff numbered about 4,000 at year end."),
    "a hedged count to the thousand, near": ("- Kiosks installed: 1,040 (S1).", "Kiosks installed came to about 1,000."),
    "a smaller loss as an improvement": ("- Net loss fell 6.8% (S1).", "The net loss improved by about 7%."),
    "less churn as an improvement": ("- Customer churn dropped 6.8% (S1).", "Customer churn improved about 7%."),
    "lower costs as a saving": ("- Costs fell 6.8% (S1).", "The plan saved about 7% of costs."),
    "a comparative at a dated year end under a heading's year": (
        "### Results for 2025\n\n- Net debt £122.7m (31 December 2024: £139.5m) (S1).",
        "Net debt was about £140m at the end of 2024."),
    "a restated comparative under a heading's year": (
        "### Results for 2025\n\n- Revenue was £412.6m (2024 restated: £380.1m) (S1).", "Revenue was about £380m in 2024."),
    "a split year in the draft, a year to a date in the notes": (
        "| Measure | Year to 31 March 2025 |\n|---|---|\n| Average employees | 4,215 |",
        "Average employees were about 4,200 in 2024/25."),
    "a fiscal year in the draft, a split year in the notes": (
        "| Measure | 2024/25 |\n|---|---|\n| Average employees | 4,215 |", "Average employees were about 4,200 in FY25."),
    "a fiscal year in words in the draft, a split year in the notes": (
        "| Measure | 2024/25 |\n|---|---|\n| Average employees | 4,215 |",
        "Average employees were about 4,200 in fiscal 2025."),
    "a split year on both sides": (
        "| Measure | 2024/25 | 2023/24 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |",
        "Average employees were about 4,200 in 2024/25."),
    "a calendar year in the draft, a split year in the notes": (
        "| Measure | 2024-25 |\n|---|---|\n| Average employees | 4,215 |", "Average employees were about 4,200 in 2024."),
    "a clause naming another year after a sentence opening on its year": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", "In 2025, revenue was about £413m; the 2024 figure was about £380m."),
    "a line for the sentence's year beside one sharing more words by chance, for another": (
        "- Revenue growth in 2024 was 6.8%, driven by licence revenue (S1).\n\n| Measure | 2025 |\n|---|---|\n"
        "| Revenue growth | 7.1% |", "Revenue growth was about 7% in 2025, driven by licences."),
    "a judging word in the notes gives no direction": ("- Margin improved 6.8% (S1).", "The margin fell 7%."),
    "two comparatives each with its year": (
        "- Operating margin 11.1% (2024: 13.3%) (S1).",
        "The operating margin fell to about 11% in 2025 from about 13% in 2024."),
    "a comparative a year earlier after a sentence opening on its year": (
        "- Operating margin 11.1% (2024: 13.3%) (S1).",
        "In 2025 the operating margin was about 11%, against 13% a year earlier."),
    "a looser line where the line about something narrower refuses": (
        "- Licence revenue grew 6.8% in 2024 (S1).\n\n| Measure | 2025 |\n|---|---|\n| Revenue growth | 7.1% |",
        "Revenue grew 7% in 2025."),
    "a price to the cent after a word of approximation": (
        "- The licence fee per seat is $2.48 a year (S1).", "The licence fee per seat is about $2.50 a year."),
    "a price to the cent after a word of approximation, to one place": (
        "- The licence fee per seat is $2.48 a year (S1).", "The licence fee per seat is about $2.5 a year."),
    "a working's result, rounded": (
        "- Net debt £122.7m (2024: £139.5m) (S1).\n\nCOMPUTED from the line above:\n\n"
        "- Net debt reduction: £16.8m (= £139.5m - £122.7m).", "Net debt fell by about £17m in 2025."),
    "a notes column of change against a year": (CHANGE_TABLE.format("Change vs 2024"), "Licence revenue rose 7% in 2025."),
    "a notes column of growth on a year": (CHANGE_TABLE.format("Growth on 2024"), "Licence revenue rose 7% in 2025."),
    "a draft column of change against a year": (
        "- Licence revenue rose 6.8% in 2025 to £412.6m (S1).", DRAFT_CHANGE_TABLE.format("Change vs 2024")),
    "a draft column of change on a year": (
        "- Licence revenue rose 6.8% in 2025 to £412.6m (S1).", DRAFT_CHANGE_TABLE.format("Change on 2024")),
    "a rise over a year in the notes": ("- Licence revenue rose 6.8% over 2024 (S1).", "Licence revenue rose 7% in 2025."),
    "a rise over a year in the draft": (RESULTS_TABLE, "Licence revenue rose 7% over 2024."),
    "a rise over a year after a sentence opening on its year": (RESULTS_TABLE, "In 2025, licence revenue rose 7% over 2024."),
    "a figure having been another after a sentence opening on its year": (
        RESULTS_TABLE, "In 2025, the gross margin slipped to 41%, having been 45%."),
    "a figure that had been another after a sentence opening on its year": (
        RESULTS_TABLE, "In 2025, the gross margin was 41%; it had been 45%."),
    "a figure after another after a sentence opening on its year": (RESULTS_TABLE, "In 2025, the gross margin was 41%, after 45%."),
    "a figure achieved previously after a sentence opening on its year": (
        RESULTS_TABLE, "In 2025, the gross margin was 41%, well below the 45% achieved previously."),
    "a rise after a fall after a sentence opening on its year": (RESULTS_TABLE, "In 2025, licence revenue rose 7%, after a 4% fall."),
    "a rise following a fall after a sentence opening on its year": (
        RESULTS_TABLE, "In 2025, licence revenue rose 7%, following a 4% fall."),
    "a rise reversing a fall after a sentence opening on its year": (
        RESULTS_TABLE, "In 2025, licence revenue rose 7%, reversing a 4% fall."),
    "a figure for a year that compares with another": (RESULTS_TABLE, "The gross margin of 41% in 2025 compares with 45%."),
    "a figure for a year as opposed to another": (RESULTS_TABLE, "The gross margin was 41% in 2025 as opposed to 45%."),
    "two figures for two years respectively": (
        RESULTS_TABLE, "The gross margin was 41% and 45% in 2025 and 2024 respectively."),
    "two changes for two years respectively": (
        RESULTS_TABLE, "Licence revenue changed by +7% and -4% in 2025 and 2024 respectively."),
    "a prior year in brackets in a draft's table": (
        RESULTS_TABLE, "Table 1. Results (prior year in brackets)\n\n| Measure | 2025 |\n|---|---|\n| Gross margin | 41% (45%) |"),
    "a fall after a rise in notes opening on its year": (
        "- In 2025, licence revenue rose 6.8%, after a 13.7% fall (S1).", "Licence revenue fell about 14% in 2024."),
    "a fall having come before a rise in notes opening on its year": (
        "- In 2025, licence revenue rose 6.8%, having fallen 13.7% (S1).", "Licence revenue fell about 14% in 2024."),
    "a bound against another figure after a sentence opening on its year": (
        RESULTS_TABLE, "In 2025, the gross margin was 41%, less than 45%."),
    "two figures for two years respectively in the notes": (
        "- The gross margin was 41.2% and 44.9% in 2025 and 2024 respectively (S1).", "The gross margin was 45% in 2024."),
}

# Wrong draft claims a rounding check must fail: each as (the notes' lines, a source's text or None, the draft's sentence,
# the figure, the verdict it must get). A rounding the notes refuse fails only where it's plainly wrong: the line it
# rounds gives the figure the other way, by a sign or a plain word of rise or fall, or for a year the sentence plainly
# names as another, with no comparative, bracket or split year to read it by; or where it rounds nothing the notes give
# (#81). A wrong year whose figure the notes hold as written is a warning.
ROUNDINGS_THAT_FAIL = {
    "cents in the notes, a figure in cents that doesn't round": (
        "- The final dividend is 62.4 cents per share (S1).", None, "The final dividend is 63 cents per share.", "63 cents",
        "fail"),
    "cents in the notes, the figure in whole units": (
        "- The final dividend is 62.4 cents per share (S1).", None, "The final dividend is $62 per share.", "$62", "fail"),
    "cents in the notes, about a rounding of nothing": (
        "- The final dividend is 62 cents per share (S1).", None, "The final dividend is about 70 cents per share.",
        "70 cents", "fail"),
    "a small rate to the wrong whole percent": ("- Licence revenue rose 2.3% (S1).", None, "Licence revenue rose 3%.", "3%", "fail"),
    "a fall given as a rise": ("- Licence revenue fell 6.8% (S1).", None, "Licence revenue rose 7%.", "7%", "fail"),
    "a fall by its sign given as a rise": ("- Licence revenue change: -7.36% (S1).", None, "Licence revenue rose 7.4%.", "7.4%",
                                           "fail"),
    "a rise by its sign given as a fall": ("- Licence revenue change: +6.8% (S1).", None, "Licence revenue was down 7%.", "7%",
                                           "fail"),
    "a smaller loss given as a larger one": ("- Net loss fell 6.8% (S1).", None, "The net loss rose about 7%.", "7%", "fail"),
    "a price after a word of approximation that rounds nothing": (
        "- The licence fee per seat is $2.58 a year (S1).", None, "The licence fee per seat is about $2.50 a year.", "$2.50",
        "fail"),
    "a split year's figure that doesn't round": (
        "| Measure | 2024/25 |\n|---|---|\n| Average employees | 4,215 |", None,
        "Average employees were about 4,300 in 2024/25.", "4,300", "fail"),
    "a rounding of a looser line where the line about it moves the other way": (
        "- Licence revenue fell 6.8% (S1).\n\n| Measure | 2025 |\n|---|---|\n| Group revenue growth | 7.1% |", None,
        "Licence revenue rose 7% in 2025.", "7%", "fail"),
    "a working's input given as written for another year": (
        "- Net debt £122.7m (2024: £139.5m) (S1).\n\nCOMPUTED from the line above:\n\n| Measure | Value | Working |\n"
        "|---|---|---|\n| Net debt reduction, £m | 16.8 | 139.5 - 122.7 |", None,
        "Net debt stood at £139.5m at the end of 2025.", "£139.5m", "warn"),
    "a working's input in prose given as written for another year": (
        "- Net debt £122.7m (2024: £139.5m) (S1).\n\nCOMPUTED from the line above:\n\n"
        "- Net debt reduction: £16.8m (= £139.5m - £122.7m).", None,
        "Net debt stood at £139.5m at the end of 2025.", "£139.5m", "warn"),
    "a narrower line's figure for another year, rounded on a looser line that gives no year": (
        "- Licence revenue grew 6.8% in 2024 (S1).\n- Revenue growth: 7.1% (S1).", None,
        "Licence revenue grew 7% in 2025.", "7%", "fail"),
    "a table column's figure for another year": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |", None,
        "There were some 4,200 employees in 2024.", "4,200", "fail"),
    "a prose figure for another year in its own clause": (
        "- Licence revenue grew 6.8% in 2024 (S1).", None, "Licence revenue grew 7% in 2025.", "7%", "fail"),
    "another year's figure though a source gives it more exactly": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Operating profit, £m | 48.2 | 51.7 |",
        "Operating profit was £48.2m (2024: £51.7m).", "Operating profit was about £52m in 2025.", "£52m", "fail"),
    "another year's figure where a line giving a bracketed year shares as many words": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Gross margin | 41.2% | 44.9% |\n\n"
        "- Gross margin target: 46% (2023: 45.3%) (S1).", None, "The gross margin was 45% in 2025.", "45%", "fail"),
    "another year's figure for profit before tax": (
        PROFIT_TABLE, None, "Profit before tax was about £52m in 2025.", "£52m", "fail"),
    "another year's figure for profit before tax in prose": (
        "- Profit before tax margin was 24.9% in 2024 (S1).", None, "The profit before tax margin was 25% in 2025.", "25%",
        "fail"),
    "another year's figure for revenue from something": (
        PROFIT_TABLE, None, "Revenue from licences grew 7% in 2025.", "7%", "fail"),
    "another year's figure for revenue from something in prose": (
        "- Revenue from licences grew 6.8% in 2024 (S1).", None, "Revenue from licences grew 7% in 2025.", "7%", "fail"),
    "another year's figure given as more than it": (
        PROFIT_TABLE, None, "The gross margin was more than 45% in 2025.", "45%", "fail"),
    "another year's figure given as higher than expected": (
        PROFIT_TABLE, None, "The gross margin was higher than expected at 45% in 2025.", "45%", "fail"),
    "another year's figure in a clause beside one naming a split year": (
        PROFIT_TABLE, None, "Over 2023-2025 margins slipped; the gross margin was 45% in 2025.", "45%", "fail"),
    "a fall given as a rise beside a bracketed comparative the other way": (
        "- Licence revenue fell 6.8% in 2025 (2024: rose 7.2%) (S1).", None, "Licence revenue rose 7% in 2025.", "7%",
        "fail"),
}

# Wrong or doubtful draft claims a rounding check must warn of and never fail: each as (the notes' lines, a source's
# text or None, the draft's sentence, the figure). The figure rounds one the notes give, but the line it rounds is
# about something else, or the figure stands too far from it, or its year is read through a comparative, a bracket, a
# split year or a heading, or the sentence names nothing to hold it to (#81). Each was a failure once, and some were
# failures of correct claims; a warning names the line and why, and leaves the call to the writer.
ROUNDINGS_THAT_WARN = {
    "a comparative's figure given for the sentence's opening year": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", None, "In 2025, revenue was about £380m.", "£380m"),
    "a rounding of the comparative given for the sentence's year in its own clause": (
        "- Revenue was £412.6m (2024: £380.1m) (S1).", None, "In 2025, revenue was about £413m, from about £380m in 2025.",
        "£380m"),
    "a rate below a whole percent, rounded up to one": (
        "- Licence revenue rose 0.6% (S1).", None, "Licence revenue rose 1%.", "1%"),
    "a hedged count halfway, rounded down": ("- Licences sold: 550 (S1).", None, "Licences sold came to around 500.", "500"),
    "a hedged count halfway, rounded up": ("- Licences sold: 550 (S1).", None, "Licences sold came to ~600.", "600"),
    "a hedged count to a thousand, from 550": ("- Licences sold: 550 (S1).", None, "Licences sold came to about 1,000.", "1,000"),
    "a hedged count to a thousand, from 1,450": ("- Seats sold: 1,450 (S1).", None, "Seats sold came to about 1,000.", "1,000"),
    "a proper rounding a little more than a tenth off, 360": (
        "- Licences sold: 360 (S1).", None, "Licences sold came to about 400.", "400"),
    "a proper rounding a little more than a tenth off, 4,450": (
        "- Staff at year end: 4,450 (S1).", None, "Staff numbered about 4,000 at year end.", "4,000"),
    "a comparative at a dated year end given for the heading's year": (
        "### Results for 2025\n\n- Net debt £122.7m (31 December 2024: £139.5m) (S1).", None,
        "Net debt was about £140m at the end of 2025.", "£140m"),
    "a restated comparative given for the heading's year": (
        "### Results for 2025\n\n- Revenue was £412.6m (2024 restated: £380.1m) (S1).", None,
        "Revenue was about £380m in 2025.", "£380m"),
    "a figure whose year only the heading gives": (
        "### Results for 2025\n\n- Average employees were 4,215 (S1).", None, "There were some 4,200 employees in 2024.",
        "4,200"),
    "a figure the notes give in a comparative clause": (
        "- Order margin was 7.21% in 2025 against 6.54% in 2024 (S1).", None, "The order margin was 6.5% in 2025.", "6.5%"),
    "a figure the draft gives in a comparative clause": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Order margin | 41.2% | 44.9% |", None,
        "The order margin rose to 44.9% in 2025 from 41% in 2024.", "41%"),
    "a rounding of another line's figure where a source gives the sentence's line": (
        "- Cost change: +6.4% (S1).\n- Revenue change: +6.8% (S1).", "Costs rose 6.4%. Revenue rose 6.8%.",
        "Cost was up 7%.", "7%"),
    "a figure to one digit on a line about something else": (
        "- Revenue change: +6.8% (S1).", None, "Staff turnover rose 7%.", "7%"),
    "a figure to one digit in a sentence naming nothing": ("- Revenue change: +6.8% (S1).", None, "It rose 7%.", "7%"),
    "another year's figure in a sentence naming nothing": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 3,980 |", None,
        "There were some 4,200 in 2024.", "4,200"),
    "the other direction in a sentence naming nothing": ("- Licence revenue change: -7.36% (S1).", None, "It rose 7.4%.", "7.4%"),
    "a figure for a year still to come": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Gross margin | 41.2% | 44.9% |", None,
        "The gross margin should recover to 45% next year.", "45%"),
    "another year's figure on a line also giving one too far for the sentence's year": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 4,450 |", None,
        "There were some 4,000 employees in 2024.", "4,000"),
    "a rounding of a working's input given for another year": (
        "- Net debt £122.7m (2024: £139.5m) (S1).\n\nCOMPUTED from the line above:\n\n| Measure | Value | Working |\n"
        "|---|---|---|\n| Net debt reduction, £m | 16.8 | 139.5 - 122.7 |", None,
        "Net debt was about £140m in 2025.", "£140m"),
    "a rounding inside a quotation": (
        "- Revenue change: +6.8% (S1).", None, 'The chief executive said "revenue rose 7%".', "7%"),
    "a table column's figure for the year a sentence opens on": (
        "| Measure | 2025 | 2024 |\n|---|---|---|\n| Revenue, £m | 412.6 | 380.1 |", None,
        "In 2025, revenue was about £380m.", "£380m"),
    "a figure reported in the year a sentence opens on": (
        "- Licence revenue fell 3.7% in 2024 (S1).", None,
        "In 2025, the company reported that licence revenue had fallen about 4%.", "4%"),
    "a figure the notes say was guided in the year their sentence opens on": (
        "- In 2024 management guided that licence revenue would rise 6.8% (S1).", None,
        "Licence revenue was guided to rise 7% in 2025.", "7%"),
    "another year's figure in a sentence opening on its year": (RESULTS_TABLE, None, "In 2025, the gross margin was 45%.", "45%"),
    "another year's figure beside a line giving one too far for the sentence's year": (
        "- Staff at year end were 4,215 in 2025 (S1).\n- Staff at year end were 4,450 in 2024 (S1).", None,
        "Staff at year end were about 4,000 in 2024.", "4,000"),
    "a figure too far for the sentence's year beside a line giving another year's": (
        "- Staff at year end were 4,450 in 2024 (S1).\n- Staff at year end were 4,215 in 2025 (S1).", None,
        "Staff at year end were about 4,000 in 2024.", "4,000"),
}


class RoundingsTable(HeldNotes):
    """Every correct claim in `ROUNDINGS_THAT_PASS` passes, every wrong one in `ROUNDINGS_THAT_FAIL` is flagged, and
    every doubtful one in `ROUNDINGS_THAT_WARN` is a warning: the rounding rules are held to all three tables at once,
    so a fix for one shape can't quietly break another."""

    def test_each_correct_claim_passes(self):
        for name, (notes, text) in ROUNDINGS_THAT_PASS.items():
            with self.subTest(name):
                self.notes(notes)
                self.assertEqual([found for found in self.verdicts(text) if found[0] != "pass"], [])

    def test_each_wrong_claim_is_flagged(self):
        for name, (notes, source, text, item, verdict) in ROUNDINGS_THAT_FAIL.items():
            with self.subTest(name):
                self.notes(notes, source)
                self.assertIn((verdict, item), self.verdicts(text))

    def test_each_doubtful_claim_is_a_warning_and_never_a_failure(self):
        for name, (notes, source, text, item) in ROUNDINGS_THAT_WARN.items():
            with self.subTest(name):
                self.notes(notes, source)
                found = self.verdicts(text)
                self.assertIn(("warn", item), found)
                self.assertNotIn("fail", [verdict for verdict, _ in found])

    def test_a_refused_rounding_says_no_source_holds_what_one_only_rounds(self):
        self.notes("- Cost change: +6.4% (S1).\n- Revenue change: +6.8% (S1).", "Costs rose 6.4%. Revenue rose 6.8%.")
        found = self.detail("Cost was up 7%.")
        self.assertIn("doesn't round 6.4%", found)
        self.assertNotIn("as written", found)

    def test_a_source_giving_only_a_rounding_isnt_said_to_hold_the_figure_as_written(self):
        # 7% rounds only the revenue change, on a line about something else, and so does the source's 6.8%: a warning
        # that says the source gives a figure it may round, not the 7% as written.
        self.notes("- Orders taken: 4,215 (S1).\n- Revenue change: +6.8% (S1).", "Revenue rose 6.8% in the year.")
        self.assertEqual(self.verdicts("Orders rose 7%."), [("warn", "7%")])
        found = self.detail("Orders rose 7%.")
        self.assertIn("a source they cite gives a figure it may round", found)
        self.assertNotIn("as written", found)

    def test_a_warning_names_the_figure_for_the_sentences_year_where_the_line_gives_two(self):
        self.notes("| Measure | 2025 | 2024 |\n|---|---|---|\n| Average employees | 4,215 | 4,450 |")
        found = self.detail("There were some 4,000 employees in 2024.")
        self.assertIn("rounds 4450", found)
        self.assertIn("no more than 10% from it", found)

    def test_a_warning_for_a_year_read_loosely_says_why_it_isnt_a_failure(self):
        self.notes("- Revenue was £412.6m (2024: £380.1m) (S1).")
        found = self.detail("Revenue was about £380m in 2025.")
        self.assertIn("for 2024", found)
        self.assertIn("the notes give that year in brackets, so this is a warning", found)
        self.notes(RESULTS_TABLE)
        found = self.detail("In 2025, the gross margin was 45%.")
        self.assertIn("this sentence gives its year only at its opening, so this is a warning", found)
        # A plain failure says nothing of the kind.
        found = self.detail("The gross margin was 45% in 2025.")
        self.assertNotIn("warning", found)

    def test_a_hedged_count_halfway_between_two_roundings_says_so(self):
        self.notes("- Licences sold: 550 (S1).")
        self.assertIn("halfway", self.detail("Licences sold came to around 500."))


class StoredCounts(unittest.TestCase):
    """What `assay_verdicts` keeps of a draft's verdict counts what the report shows: the verdict row isn't a failure."""

    def test_the_stored_failures_are_the_findings_that_failed(self):
        import contextlib
        import shutil
        import tempfile

        from support import CODE_ROOT

        from drillcore import sourcedb
        from drillcore import workspace as workspace_module
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "ws"
        shutil.copytree(CODE_ROOT / "example", root, ignore=shutil.ignore_patterns("data"))
        ws = workspace_module.Workspace(root, "test")
        with contextlib.closing(sourcedb.connect(ws)) as con:
            sourcedb.record_sources(ws, con)
            results = judge.judge(ws, con)
            failed = sum(r.verdict == judge.FAIL and r.check != judge.VERDICT for r in results)
            stored = con.execute("SELECT failures FROM assay_verdicts").fetchone()[0]
        self.assertGreater(failed, 0)
        self.assertEqual(stored, failed)
