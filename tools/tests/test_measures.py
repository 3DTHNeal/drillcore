"""Tests for reading what a figure measures: its period and its label, in a note and in a source, and for `figures`
holding a found figure to them."""
import shutil
import tempfile
import unittest
from pathlib import Path

from support import CODE_ROOT

from drillcore import measures, sourcedb, workspace
from drillcore.measures import Period

QUARTERLY = "https://example.com/northbridge/q3.html"
QUARTERLY_PAGE = b"""<html><body><p>Three months ended September 30</p>
<table><tr><th></th><th>2025</th><th>2024</th></tr>
<tr><td>Revenue</td><td>551.1</td><td>572.5</td></tr>
<tr><td>Gross profit</td><td>227.0</td><td>257.1</td></tr>
<tr><td>Net profit</td><td>31.4</td><td>40.2</td></tr></table>
<p>Revenue was $551.1 million in the third quarter of 2025, against $572.5 million a year earlier.</p>
</body></html>"""


class Periods(unittest.TestCase):
    def test_the_ways_a_period_is_written(self):
        cases = {
            "Q3 2025": Period(3, "Q3", "", 2025), "3Q25": Period(3, "Q3", "", 2025),
            "third quarter of 2025": Period(3, "Q3", "", 2025), "H1 2025": Period(6, "H1", "", 2025),
            "first half of 2025": Period(6, "H1", "", 2025), "nine months ended September 30, 2025": Period(9, "", "", 2025),
            "9M25": Period(9, "", "", 2025), "FY2025": Period(12, "", "fiscal", 2025), "fiscal 2025": Period(12, "", "fiscal", 2025),
            "calendar 2025": Period(12, "", "calendar", 2025), "Year ended December 31, 2025": Period(12, "", "", 2025),
            "2025": Period(None, "", "", 2025), "Nine Months Ended": Period(9, "", "", None),
        }
        for written, period in cases.items():
            with self.subTest(written):
                self.assertEqual(measures.periods(written), [period])

    def test_a_year_to_a_month_says_the_month_it_ends_in(self):
        # As statistics offices state an annual rate: twelve months ending in a month, not the calendar year (#54).
        cases = {
            "the year to October 2025": Period(12, "", "", 2025, 10),
            "in the 12 months to September 2025": Period(12, "", "", 2025, 9),
            "for the twelve months ending October": Period(12, "", "", None, 10),
            "in the year to the September 2025 quarter": Period(12, "", "", 2025, 9),
            "in the year to the end of September 2025": Period(12, "", "", 2025, 9),
            # A year ended on a date is a reporting period, read as before.
            "year ended 31 March 2025": Period(12, "", "", 2025),
            "Year ended December 31, 2025": Period(12, "", "", 2025),
        }
        for written, period in cases.items():
            with self.subTest(written):
                self.assertEqual(measures.periods(written), [period])
        self.assertEqual(measures.periods("the year to date"), [])
        self.assertEqual(Period(12, "", "", 2025, 10).shown(), "year to Oct 2025")

    def test_a_year_to_a_month_may_be_the_annual_rate_at_that_month(self):
        to_october = Period(12, "", "", 2025, 10)
        self.assertEqual(measures.differ(to_october, Period(1, "M10", "", 2025), rate=True), "")
        self.assertEqual(measures.differ(Period(1, "M10", "", 2025), to_october, rate=True), "")
        self.assertEqual(measures.differ(Period(12, "", "", 2025, 9), Period(3, "Q3", "", 2025), rate=True), "")
        self.assertEqual(measures.differ(Period(12, "", "", None, 10), Period(1, "M10", "", 2025), rate=True), "")
        self.assertEqual(measures.differ(to_october, Period(12, "", "fiscal", 2025)), "")
        # Another month, or a quarter that ends elsewhere, is another period whichever way the figure is read.
        self.assertEqual(measures.differ(to_october, Period(1, "M9", "", 2025), rate=True), "length")
        self.assertEqual(measures.differ(to_october, Period(3, "Q3", "", 2025), rate=True), "length")
        self.assertEqual(measures.differ(to_october, Period(1, "M10", "", 2024), rate=True), "year")
        self.assertEqual(measures.differ(to_october, Period(9, "", "", 2025), rate=True), "length")
        # Only a rate: an amount over a year to a month is no amount for that month, quarter or half (#73).
        self.assertEqual(measures.differ(to_october, Period(1, "M10", "", 2025)), "length")
        self.assertEqual(measures.differ(Period(12, "", "", 2025, 6), Period(6, "H1", "", 2025)), "length")
        # Nor a fiscal or financial year, a reporting period whatever the figure.
        fiscal_to_march = Period(12, "", "fiscal", 2025, 3)
        self.assertEqual(measures.differ(fiscal_to_march, Period(3, "Q1", "", 2025), rate=True), "length")
        self.assertEqual(measures.differ(Period(3, "Q1", "", 2025), fiscal_to_march, rate=True), "length")

    def test_a_span_of_years_isnt_a_year(self):
        self.assertEqual(measures.periods("in the three years to March 2025"), [Period(36, "", "", 2025)])
        self.assertEqual(measures.periods("the five years through 2025"), [Period(60, "", "", 2025)])
        self.assertEqual(measures.periods("the 1.5 years to 2025"), [Period(18, "", "", 2025)])
        # A filing heads three years side by side as "the three years ended": each a year.
        self.assertEqual(measures.periods("for the three years ended December 31, 2025"), [Period(12, "", "", 2025)])
        table = "For the three years ended December 31, 2025\n | 2025 | 2024 | 2023\nRevenue | 812.4 | 760.9 | 702.0\n"
        at = table.index("760.9")
        self.assertEqual(measures.source_context(table, at, at + 5).periods, (Period(12, "", "", 2024),))
        # A span heading a table isn't the length of each column.
        table = "Over the three years to 2025\n | 2025 | 2024 | 2023\nRevenue | 812.4 | 760.9 | 702.0\n"
        at = table.index("812.4")
        self.assertEqual(measures.source_context(table, at, at + 5).periods, (Period(None, "", "", 2025),))
        self.assertEqual(measures.periods("over the 5 years to FY2025"), [Period(60, "", "fiscal", 2025)])
        self.assertEqual(measures.differ(Period(36, "", "", 2025), Period(12, "", "", 2025, 3), rate=True), "length")
        # The years a filing reports side by side are each a year.
        self.assertEqual(measures.periods("for the years ended December 31, 2025"), [Period(12, "", "", 2025)])

    def test_a_split_year_is_named_by_either_of_its_years(self):
        # "2024/25", as a UK March year-end writes it: a year that a note may call 2024 or 2025, but never 2023 (#73).
        self.assertEqual(measures.periods("(2024/25: £642.8m)"), [Period(split=2025)])
        self.assertEqual(measures.periods("in 2024-2025"), [Period(split=2025)])
        self.assertEqual(measures.periods("FY1999/00"), [Period(None, "", "fiscal", None, split=2000)])
        self.assertEqual(Period(split=2025).shown(), "2024/25")
        for year in (2024, 2025):
            self.assertEqual(measures.differ(Period(None, "", "", year), Period(split=2025)), "")
        self.assertEqual(measures.differ(Period(None, "", "", 2023), Period(split=2025)), "year")
        self.assertEqual(measures.differ(Period(split=2026), Period(split=2025)), "year")
        # Two years that don't follow each other are a range, a date or a citation, not one year.
        self.assertEqual(measures.periods("2025-10-15"), [Period(None, "", "", 2025)])
        # A range of years is no one year.
        self.assertEqual(measures.periods("over 2021-2025"), [])

    def test_a_notes_title_names_its_year_only_where_it_cant_be_read_two_ways(self):
        self.assertEqual(measures.title_period("# Northbridge: 2025 results\n\n## 1. Results (S1)\n"), Period(None, "", "", 2025))
        self.assertEqual(measures.title_period("# Northbridge: full year 2025\n"), Period(12, "", "", 2025))
        self.assertEqual(measures.title_period("# Northbridge: preliminary results for 2025\n"), Period(None, "", "", 2025))
        for note in ("# Northbridge: 2024/25 results\n", "# Northbridge: 2024-2025\n", "# Northbridge: 2024 and 2025\n",
                     "# Northbridge: Q3 2025\n", "# Prices: October 2025\n", "# Prices: the year to October 2025\n",
                     "# Northbridge\n\n## 2025\n", "## Northbridge: 2025 results\n",
                     "# Northbridge: 2025 results\n\n## Outlook for 2026\n", "# Northbridge: 2025 results\n\n## H1 2025\n",
                     # A title that names a year but not a year's results (#73): a part of it, an event in it, a fiscal
                     # year that may be named by the year it starts or ends in, or a year the company began.
                     "# Northbridge: half-year 2025 results\n", "# Northbridge: first-half 2025\n",
                     "# Northbridge: 2025 interim results\n", "# Northbridge Robotics (founded 2011)\n",
                     "# Northbridge: 2025 AGM\n", "# Northbridge: 2025 trading update\n", "# Northbridge: FY2025\n",
                     "# Northbridge: FY2025\n\n## FY2025 (S1)\n", "# Northbridge: 2025\n",
                     "# Northbridge: 2025 results\n\n## 2025/26 interim\n", "# Northbridge: 2025/26 interim\n"):
            with self.subTest(note):
                self.assertIsNone(measures.title_period(note))

    def test_what_isnt_a_period(self):
        for written in ("Revenue, $M", "1,757", "$2025", "2,025.5", "S1"):
            with self.subTest(written):
                self.assertEqual(measures.periods(written), [])

    def test_a_figure_in_millions_isnt_a_length_of_months(self):
        # The 3M of $187.3M is the figure's last digit and its scale, not three months.
        self.assertEqual(measures.periods("$187.3M at the end of 2025"), [Period(None, "", "", 2025)])
        self.assertEqual(measures.periods("6M 2025 and 9 months 2025"), [Period(6, "", "", 2025), Period(9, "", "", 2025)])

    def test_a_source_table_states_its_unit_in_its_heading_or_the_line_leading_into_it(self):
        lead = "Results\n(in thousands, except per share amounts)\n | 2025 | 2024\nNet revenue | 1,284,617 | 1,197,342\n"
        self.assertEqual(measures.source_unit(lead, lead.index("1,284,617")),
                         ("thousand", "(in thousands, except per share amounts)"))
        head = "Segment revenue ($ millions) | Q3 2025\nTotal | 214.3\nR&D was 27.9 in the quarter.\n"
        self.assertEqual(measures.source_unit(head, head.index("214.3"))[0], "million")
        self.assertEqual(measures.source_unit(head, head.index("27.9")), ("", ""))  # Prose, not a table.
        self.assertEqual(measures.source_unit("Revenue | 551.1\n", 10), ("", ""))  # A table that states no unit.
        piped = "| (in thousands) | 2025 |\n| Revenue | 1,284,617 |\n"  # A Markdown table, as `import-text` keeps one.
        self.assertEqual(measures.source_unit(piped, piped.index("1,284,617"))[0], "thousand")
        glued = "(in thousands)\n | 2025\nRevenue | 1,284,617\nSegment, $ millions | 2025\nNorth sales | 640.2\n"
        self.assertEqual(measures.source_unit(glued, glued.index("640.2"))[0], "million")  # Its own heading, not the one above.

    def test_a_source_table_gives_a_year_only_where_it_cant_be_read_two_ways(self):
        table = "Year ended December 31\n | 2025 | 2024 | Change from 2024\nRevenue | 812.4 | 760.9 | 51.5\n"
        self.assertEqual(measures.table_year(table, table.index("760.9")), Period(None, "", "", 2024))
        self.assertIsNone(measures.table_year(table, table.index("51.5")))  # A change, not a year.
        stacked = " | Three months ended | \n | 2025 | 2024\nRevenue | 214.3 | 196.2\n"
        self.assertIsNone(measures.table_year(stacked, stacked.index("196.2")))
        march = "Year ended 31 March\n | 2025 | 2024\nRevenue | 812.4 | 760.9\n"
        self.assertIsNone(measures.table_year(march, march.index("760.9")))
        rows = "Year | Revenue\n2025 | 812.4\n2024 | 760.9\n"
        self.assertIsNone(measures.table_year(rows, rows.index("760.9")))

    def test_two_periods_differ_only_in_what_both_say(self):
        self.assertEqual(measures.differ(Period(3, "Q3", "", 2025), Period(9, "", "", 2025)), "length")
        self.assertEqual(measures.differ(Period(None, "", "", 2025), Period(3, "Q3", "", 2025)), "")
        self.assertEqual(measures.differ(Period(12, "", "fiscal", 2025), Period(12, "", "calendar", 2025)), "fiscal against calendar year")
        self.assertEqual(measures.differ(Period(None, "", "", 2024), Period(None, "", "", 2025)), "year")
        self.assertEqual(Period(None, "", "", 2025).filled_from(Period(9)), Period(9, "", "", 2025))
        self.assertEqual([p.shown() for p in (Period(9, "", "", 2025), Period(12, "", "fiscal", 2025), Period(None, "", "", 2025))],
                         ["9M 2025", "FY2025", "2025"])


class Labels(unittest.TestCase):
    def test_words_that_mean_the_same_line_read_the_same(self):
        self.assertEqual(measures.label_words("Total net sales, $M"), {"net", "revenue"})
        self.assertEqual(measures.label_words("Employees at year end"), measures.label_words("Staff"))
        self.assertEqual(measures.label_words("Backlog"), measures.label_words("Order book"))

    def test_a_qualifier_tells_two_lines_apart(self):
        clash = measures.qualifier_clash(measures.label_words("Gross margin"), measures.label_words("Net margin"))
        self.assertEqual(clash, "net where the note says gross")
        self.assertTrue(measures.qualifier_clash(measures.label_words("EPS, diluted"), measures.label_words("Basic earnings per share")))
        self.assertTrue(measures.qualifier_clash(measures.label_words("Revenue (restated)"), measures.label_words("Revenue as previously reported")))
        self.assertFalse(measures.qualifier_clash(measures.label_words("Revenue"), measures.label_words("Net sales")))


class Surroundings(unittest.TestCase):
    TABLE = "Nine months ended September 30\nItem | 2025 | 2024\nRevenue | 551.1 | 572.5\nGross margin | $ | 41.2% | $ | 44.9%"

    def test_a_cell_is_read_with_its_rows_label_and_its_columns_heading(self):
        at = self.TABLE.index("572.5")
        found = measures.source_context(self.TABLE, at, at + 5)
        self.assertEqual(found, measures.Context("Revenue", (Period(9, "", "", 2024),), True))

    def test_cells_out_of_line_with_the_heading_are_matched_in_order(self):
        at = self.TABLE.index("41.2")
        self.assertEqual(measures.source_context(self.TABLE, at, at + 4).periods, (Period(9, "", "", 2025),))

    def test_prose_is_read_by_the_clause_a_figure_stands_in(self):
        text = "Revenue was $551.1 million in Q3 2025, against $572.5 million in Q3 2024."
        at = text.index("572.5")
        found = measures.source_context(text, at, at + 5)
        self.assertEqual(found.periods, (Period(3, "Q3", "", 2024),))
        self.assertFalse(found.row)

    def test_a_comparative_in_brackets_is_a_clause_of_its_own(self):
        # As UK and European reports give the prior year: the 2024 is the bracketed figure's, not the one before it.
        text = "Revenue was £551.1m (2024: £572.5m), and we ended the year with 1,757 staff (FY24: 1,820)."
        at = text.index("551.1")
        self.assertEqual(measures.source_context(text, at, at + 5).periods, ())
        at = text.index("572.5")
        found = measures.source_context(text, at, at + 5)
        self.assertEqual((found.label, found.periods), ("2024: £572.5m", (Period(None, "", "", 2024),)))
        at = text.index("1,757")
        self.assertEqual(measures.source_context(text, at, at + 5).periods, ())
        at = text.index("1,820")
        self.assertEqual(measures.source_context(text, at, at + 5).periods, (Period(12, "", "fiscal", 2024),))
        # A period beside the figure still counts, and brackets that name no period are words of the clause.
        text = "Revenue for 2025 was £551.1m (2024: £572.5m) (see note 4: segments)."
        at = text.index("551.1")
        self.assertEqual(measures.source_context(text, at, at + 5).periods, (Period(None, "", "", 2025),))

    def test_a_note_row_is_read_with_its_tables_heading_and_its_sections(self):
        row = "| Revenue, $M | 551.1 | 572.5 |"
        at = row.index("572.5")
        found = measures.note_context(row, at, at + 5, ["Item", "2025", "2024"], "## Nine months to September")
        self.assertEqual(found, measures.Context("Revenue, $M", (Period(9, "", "", 2024),), True))

    def test_a_title_heading_gives_its_year_only_as_a_title_does(self):
        # A line directly under the title, with no section heading between, is read as a titled line (#73).
        title = Period(None, "", "", 2025)
        row = "- Net debt fell from £139.5m to £122.7m (S1)."
        at = row.index("139.5")
        found = measures.note_context(row, at, at + 5, [], "# Northbridge: 2025 results", title)
        self.assertEqual(found.periods, ())
        row = "- Net debt at year end: £139.5m (S1)."
        at = row.index("139.5")
        found = measures.note_context(row, at, at + 5, [], "# Northbridge: 2025 results", title)
        self.assertEqual((found.periods, found.titled), ((title,), True))
        # Nor does a title that names no whole year give its period to the lines under it.
        self.assertEqual(measures.note_context(row, at, at + 5, [], "# Northbridge: 2025 trading update", None).periods, ())
        # A section heading that sets its lines at another time keeps the title's year from them.
        found = measures.note_context(row, at, at + 5, [], "## Prior year comparatives", title)
        self.assertEqual(found.periods, ())

    def test_an_unreadable_surrounding_is_never_a_disagreement(self):
        note = measures.Context("Revenue", (Period(None, "", "", 2025),), True)
        self.assertEqual(measures.compare(note, measures.Context()), (measures.UNREAD, ""))
        self.assertEqual(measures.verdict(note, []), (measures.UNREAD, ""))
        self.assertEqual(measures.verdict(note, [measures.Context("Staff", (Period(None, "", "", 2024),), True),
                                                 measures.Context()]), (measures.UNREAD, ""))


class OnAWorkspace(unittest.TestCase):
    """`figures` on a workspace whose one note cites one page."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve() / "ws"
        shutil.copytree(CODE_ROOT / "example", root, ignore=shutil.ignore_patterns("data"))
        self.ws = workspace.Workspace(root, "test")
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)
        (root / "research" / "01_northbridge.md").unlink()

    def check(self, note: str, page: bytes = QUARTERLY_PAGE, url: str = QUARTERLY) -> dict[str, tuple[str, str]]:
        # A source is fetched once, so a test that gives one note several pages gives each an address of its own.
        (self.ws.root / "research" / "02_quarter.md").write_text(note + f"\n\n## Sources\n\n- **S1.** Q3 report. {url}\n",
                                                                  encoding="utf-8")
        sourcedb.record_sources(self.ws, self.con)
        sourcedb.fetch(self.ws, self.con, get=lambda url: (200, "text/html", url, page, None), say=lambda _: None)
        sourcedb.check_figures(self.ws, self.con)
        return {text: (status, detail) for text, status, detail in
                self.con.execute("SELECT number_text, status, detail FROM note_figures")}


class Figures(OnAWorkspace):
    """`figures` on a workspace whose note cites a quarterly report."""

    def test_the_right_number_for_the_wrong_period_is_said_so(self):
        found = self.check("## Nine months (S1)\n\n| Item | 9M 2025 | 9M 2024 |\n|---|---|---|\n| Revenue | 551.1 | 572.5 |")
        self.assertEqual(found["551.1"][0], "beside_another_period")
        self.assertIn("where the note says 9M 2025 (length)", found["551.1"][1])
        report = (self.ws.data / "figures_not_found.csv").read_text(encoding="utf-8")
        self.assertIn("beside_another_period", report)

    def test_the_right_period_agrees(self):
        found = self.check("## Q3 (S1)\n\n| Item | Q3 2025 | Q3 2024 |\n|---|---|---|\n| Revenue | 551.1 | 572.5 |")
        self.assertEqual({status for status, _ in found.values()}, {"found"})

    def test_a_figure_from_the_wrong_year_is_said_so(self):
        table_only = QUARTERLY_PAGE.split(b"<p>Revenue was")[0]
        found = self.check("## Q3 (S1)\n\n| Item | Q3 2025 |\n|---|---|\n| Revenue | 572.5 |", page=table_only)
        self.assertEqual(found["572.5"][0], "beside_another_period")

    def test_one_place_that_cant_be_read_leaves_a_figure_unjudged(self):
        # The release's sentence gives 572.5 no year, and it may be the place the note means.
        found = self.check("## Q3 (S1)\n\n| Item | Q3 2025 |\n|---|---|\n| Revenue | 572.5 |")
        self.assertEqual(found["572.5"][0], "found")

    def test_the_right_number_from_the_wrong_line_is_said_so(self):
        found = self.check("- Q3 2025 net profit was $227.0M (S1).")
        self.assertEqual(found["227.0"], ("beside_another_label", "beside 'Gross profit': gross where the note says net"))

    def test_a_figure_beside_its_prior_year_comparative_is_found(self):
        page = b"<p>Revenue was $551.1 million (2024: $572.5 million).</p>"
        found = self.check("## Results (S1)\n\n| Item | 2025 | 2024 |\n|---|---|---|\n| Revenue | 551.1 | 572.5 |", page=page)
        self.assertEqual(found, {"551.1": ("found", ""), "572.5": ("found", "")})

    def test_an_annual_rate_to_a_month_is_that_months_rate(self):
        page = b"<p>Consumer prices rose 3.4% in the year to October 2025, up from 3.1% in the year to September 2025.</p>"
        found = self.check("## Prices (S1)\n\n- Headline CPI: 3.4% y/y in October 2025 (S1).\n"
                           "- Headline CPI: 3.1% y/y in September 2025 (S1).", page=page)
        self.assertEqual(found, {"3.4": ("found", ""), "3.1": ("found", "")})
        found = self.check("## Prices (S1)\n\n- Headline CPI: 3.4% y/y in September 2025 (S1).", page=page)
        self.assertEqual(found["3.4"], ("beside_another_period",
                                        "beside year to Oct 2025 in the source where the note says Sep 2025 (length)"))
        # A change over the year to a month is a change on the year, not on the month.
        found = self.check("## Prices (S1)\n\n- CPI m/m: 3.4% in October 2025 (S1).", page=page)
        self.assertEqual(found["3.4"][0], "beside_another_label")
        self.assertIn("yoy where the note says mom", found["3.4"][1])

    def test_a_bracketed_comparative_is_the_prior_year_of_a_note_titled_for_one_year(self):
        # The line names no year, but the note's title does, and no heading in it names another (#53).
        page = (b"<p>The total dividend for the year was 13.9p (2024: 13.2p). Net debt at year end was "
                b"\xc2\xa3122.7m (2024: \xc2\xa3139.5m).</p>")
        note = "# Northbridge: 2025 results\n\n## Results (S1)\n\n- Total dividend for the year: {}p (S1).\n- Net debt at year end: \u00a3{}m (S1)."
        found = self.check(note.format("13.9", "122.7"), page=page)
        self.assertEqual(found, {"13.9": ("found", ""), "122.7": ("found", "")})
        found = self.check(note.format("13.2", "139.5"), page=page)
        self.assertEqual({k: v[0] for k, v in found.items()}, {"13.2": "beside_another_period", "139.5": "beside_another_period"})
        self.assertIn("beside 2024 in the source where the note says 2025 (year)", found["139.5"][1])

    def test_a_figure_in_cents_is_read(self):
        # "62 cents" is a whole number under 100, but no count or date: it's $0.62, or 62 as a source writes it (#57).
        note = "## Dividend (S1)\n\n- The proposed dividend is {} per share (S1)."
        dollars, cents = b"<p>A dividend of $0.62 per share.</p>", b"<p>A dividend of 62 cents a share.</p>"
        self.assertEqual(self.check(note.format("62 cents"), dollars, "https://example.com/d.html")["62"][0], "found")
        self.assertEqual(self.check(note.format("62\u00a2"), cents, "https://example.com/c.html")["62"][0], "found")
        self.assertEqual(self.check(note.format("72 cents"), dollars, "https://example.com/d.html")["72"][0], "not_found")
        self.assertEqual(self.check(note.format("62.5 cents"), b"<p>A dividend of $0.625 per share.</p>",
                                    "https://example.com/e.html")["62.5"][0], "found")
        # A per cent is no cent.
        self.assertEqual(self.check(note.format("62 per cent"), dollars, "https://example.com/d.html"), {})

    def test_whole_units_are_found_in_cents_at_that_scale_only(self):
        # The note's $0.30 is the source's 30 cents, and $0.45 its 45¢; but $125 is no 125 cents, 125 cents no $125,
        # and 62 cents no 620 or $620,000 (#78).
        note = "## Dividend (S1)\n\n- The interim dividend was {} per share (S1)."
        cents = "<p>An interim dividend of 30 cents a share, then 45\u00a2, and 125 cents in all.</p>".encode()
        self.assertEqual(self.check(note.format("$0.30"), cents, "https://example.com/c.html")["0.30"][0], "found")
        self.assertEqual(self.check(note.format("$0.45"), cents, "https://example.com/c.html")["0.45"][0], "found")
        self.assertEqual(self.check(note.format("$1.25"), cents, "https://example.com/c.html")["1.25"][0], "found")
        self.assertEqual(self.check(note.format("$125"), cents, "https://example.com/c.html")["125"][0], "not_found")
        dollars = b"<p>A payout of $125 a share, from 620 staff and $620,000 in all.</p>"
        self.assertEqual(self.check(note.format("125 cents"), dollars, "https://example.com/d.html")["125"][0], "not_found")
        self.assertEqual(self.check(note.format("62 cents"), dollars, "https://example.com/d.html")["62"][0], "not_found")
        # A per cent is no bare figure that may be in cents.
        self.assertEqual(self.check(note.format("62 cents"), b"<p>Up 62 per cent.</p>", "https://example.com/p.html")["62"][0],
                         "not_found")
        # Nor is a source's 125 cents a bare 125,000 at another scale, though a bare 125 may be it.
        self.assertEqual(self.check("## Dividend (S1)\n\n- Shares: 125,000 (S1).", cents, "https://example.com/c.html")["125,000"][0],
                         "not_found")
        self.assertEqual(self.check("## Dividend (S1)\n\n- In all: 125 (S1).", cents, "https://example.com/c.html")["125"][0], "found")
        # A bare figure may be in cents by a unit stated elsewhere: a table headed "cents" holds 62 cents.
        table = b"<table><tr><th>Dividend per share (cents)</th><th>2025</th></tr><tr><td>Interim</td><td>62</td></tr></table>"
        self.assertEqual(self.check(note.format("62 cents"), table, "https://example.com/t.html")["62"][0], "found")

    def test_a_figure_whose_surroundings_cant_be_read_is_found_and_not_judged(self):
        found = self.check("- Something came to 551.1 (S1).", page=b"<p>A total of 551.1 was recorded.</p>")
        self.assertEqual(found["551.1"], ("found", ""))


# Correct claims whose period `figures` can't read one way only: each must be found, never warned about or failed.
# Each is (the note's text under its title, the page).
FIGURES_ABSTAINS = {
    "year to a month": ("## Prices (S1)\n\n- Headline CPI: 3.4% y/y in October 2025 (S1).",
                        "<p>Consumer prices rose 3.4% in the year to October 2025.</p>"),
    "12 months to": ("## Prices (S1)\n\n- CPI inflation: 3.8% in September 2025 (S1).",
                     "<p>The CPI rose by 3.8% in the 12 months to September 2025.</p>"),
    "year to a month, no year": ("## Prices (S1)\n\n- Core CPI: 2.9% y/y in October 2025 (S1).",
                                 "<p>Core inflation was 2.9% in the year to October, unchanged from September.</p>"),
    "year to a quarter": ("## Prices (S1)\n\n- CPI: 3.2% y/y in Q3 2025 (S1).",
                          "<p>The CPI rose 3.2% in the twelve months to the September 2025 quarter.</p>"),
    "year to March": ("## Results (S1)\n\n- Revenue growth in Q1 2025: 4.1% on the year (S1).",
                      "<p>Revenue grew 4.1% in the year to March 2025.</p>"),
    "opening balance": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Opening net debt for 2025: \u00a3139.5m (S1).",
                        "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "start of the year": ("## Results (S1)\n\n- Net debt at the start of 2025: \u00a3139.5m (S1).",
                          "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "a year earlier": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Net debt a year earlier: \u00a3139.5m (S1).",
                       "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "from and to": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Net debt fell from \u00a3139.5m to \u00a3122.7m (S1).",
                    "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "a month under a year's title": ("# Northbridge: full year 2025\n\n## Results (S1)\n\n- December sales: \u00a345.1m (S1).",
                                     "<p>Sales were \u00a345.1m in December 2025.</p>"),
    "another year's section": ("# Northbridge: 2025 results\n\n## 1. Results (S1)\n\n- Revenue: \u00a3642.8m (S1).\n\n"
                               "## 2. The 2024 accounts (S1)\n\n### Debt\n\n- Net debt at year end: \u00a3139.5m (S1).",
                               "<p>Revenue was \u00a3642.8m. Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "two years in the title": ("# Northbridge: 2024 and 2025\n\n## Results (S1)\n\n- Net debt at year end: \u00a3139.5m (S1).",
                               "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "comparative table row": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n| Item | Value |\n|---|---|\n"
                              "| Net debt, prior year end | 139.5 |",
                              "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "a base year under a year's title": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Revenue: $812.4M (S1).",
                                         "<p>Revenue of $812.4 million was 7% above 2024.</p>"),
    "since a year under a year's title": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Cumulative investment: \u00a3450.0m (S1).",
                                          "<p>Since 2021 we have invested \u00a3450.0m.</p>"),
    "a later year's ambition": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Medium-term margin ambition: 12.5% (S1).",
                                "<p>Our margin was 11.1% (2028 ambition: 12.5%).</p>"),
    # A rate over a year to a month is the rate at that month, quarter or half (#54), but an amount isn't (#73).
    "twelve months to June, a rate": ("## Prices (S1)\n\n- CPI: 2.7% y/y in Q2 2025 (S1).",
                                      "<p>Consumer prices rose 2.7% in the twelve months to June 2025.</p>"),
    "a change on the year to a month": ("## Prices (S1)\n\n- CPI y/y, October 2025: 3.4 (S1).",
                                        "<p>The CPI rose 3.4 per cent in the year to October 2025.</p>"),
    "the same year to March": ("## Results (S1)\n\n- Revenue for the year to March 2025: \u00a3642.8m (S1).",
                               "<p>Revenue for the financial year to March 2025 was \u00a3642.8m.</p>"),
    "three years to March, said so": ("## Results (S1)\n\n- Revenue growth over three years to March 2025: 15.2% (S1).",
                                      "<p>Revenue grew 15.2% in the three years to March 2025.</p>"),
    # A split year, "2024/25", is the year a UK March year-end's note may title 2025 (#73).
    "a split-year comparative": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                                 "<p>Revenue was \u00a3700.0m (2024/25: \u00a3642.8m).</p>"),
    "a split-year comparative, the start year": ("# Northbridge: 2024 results\n\n## Results (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                                                 "<p>Revenue was \u00a3700.0m (2024/25: \u00a3642.8m).</p>"),
    # Words that compare a titled note's figure with another time's (#73).
    "above": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Revenue finished well above \u00a3642.8m (S1).",
              "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "below": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Net debt is now well below \u00a3139.5m (S1).",
              "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "higher": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Revenue is 9% higher on a \u00a3642.8m base (S1).",
               "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "lower": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Net debt is now lower: \u00a3139.5m a year on (S1).",
              "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "beat": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Revenue beat \u00a3642.8m (S1).",
             "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "exceeded": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Revenue exceeded \u00a3642.8m (S1).",
                 "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "when the year began": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Net debt when the year began: \u00a3139.5m (S1).",
                            "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "base year": ("# Northbridge: 2025 results\n\n## Results (S1)\n\n- Base year revenue: \u00a3642.8m (S1).",
                  "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    # A title that names a year but not that year's results (#73).
    "half-year title": ("# Northbridge: half-year 2025 results\n\n## Results (S1)\n\n- Net debt: \u00a3139.5m (S1).",
                        "<p>Net debt at 30 June 2025 was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "first-half title": ("# Northbridge: first-half 2025\n\n## Results (S1)\n\n- Net debt: \u00a3139.5m (S1).",
                         "<p>Net debt at 30 June 2025 was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "interim title": ("# Northbridge: 2025 interim results\n\n## Results (S1)\n\n- Net debt: \u00a3139.5m (S1).",
                      "<p>Net debt at 30 June 2025 was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "founded title": ("# Northbridge Robotics (founded 2011)\n\n## Results (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                      "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "AGM title": ("# Northbridge: 2025 AGM\n\n## Results (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                  "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "trading update title": ("# Northbridge: 2025 trading update\n\n## Results (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                             "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "fiscal year title": ("# Northbridge: FY2025\n\n## Results (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                          "<p>Revenue was \u00a3700.0m (2024: \u00a3642.8m).</p>"),
    "split-year interim heading": ("# Northbridge: 2025 results\n\n## 2025/26 interim (S1)\n\n### Debt\n\n"
                                   "- Net debt: \u00a3139.5m (S1).",
                                   "<p>Net debt at 30 September 2025 was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "a heading setting another time": ("# Northbridge: 2025 results\n\n## Prior year (S1)\n\n- Net debt at year end: \u00a3139.5m (S1).",
                                       "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    # Lines directly under the title, with no section heading, are read as titled lines, not by the title's words (#73).
    "from and to under the title": ("# Northbridge: 2025 results\n\n- Net debt fell from \u00a3139.5m to \u00a3122.7m (S1).",
                                    "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "prior year under the title": ("# Northbridge: 2025 results\n\n- Prior year net debt: \u00a3139.5m (S1).",
                                   "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "last year under the title": ("# Northbridge: 2025 results\n\n- Net debt last year: \u00a3139.5m (S1).",
                                  "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
    "a base year under the title": ("# Northbridge: 2025 results\n\n- Revenue: $812.4M (S1).",
                                    "<p>Revenue of $812.4 million was 7% above 2024.</p>"),
    # A note's $0.30 is a source's 30 cents, and a table headed in cents gives its figures bare (#78).
    "whole units in cents": ("## Dividend (S1)\n\n- Interim dividend: $0.30 per share (S1).",
                             "<p>The interim dividend was 30 cents per share (2024: 28 cents).</p>"),
    "cents in a table": ("## Dividend (S1)\n\n- Interim dividend: 62 cents per share (S1).",
                         "<table><tr><th>Dividend per share (cents)</th><th>2025</th></tr><tr><td>Interim dividend</td><td>62</td></tr></table>"),
    "cents in the source": ("## Dividend (S1)\n\n- Dividend: 62 cents per share (S1).",
                            "<p>The board proposes a dividend of 62 cents per share (2024: 58 cents).</p>"),
}


# Wrong claims whose period `figures` can read one way only: each must be warned of as another period's. Each is (the
# note's text under its title, the page).
FIGURES_MUST_WARN = {
    # A year to a month is the year ending in it: an amount for it is no amount for a quarter, a half or a month (#73).
    "financial year to March, an amount": ("## Results (S1)\n\n- Revenue in Q1 2025: \u00a3642.8m (S1).",
                                           "<p>Revenue for the financial year to March 2025 was \u00a3642.8m.</p>"),
    "fiscal year ended September, an amount": ("## Results (S1)\n\n- Q3 2025 revenue: $812.4M (S1).",
                                               "<p>Revenue for the fiscal year ended September 2025 was $812.4 million.</p>"),
    "fiscal year ended September, a rate": ("## Results (S1)\n\n- Revenue growth in Q3 2025: 4.1% (S1).",
                                            "<p>Revenue grew 4.1% in the fiscal year ended September 2025.</p>"),
    "twelve months to June against a half": ("## Results (S1)\n\n- H1 2025 revenue: \u00a31,204.5m (S1).",
                                             "<p>Revenue in the twelve months to June 2025 was \u00a31,204.5m.</p>"),
    "twelve months to June against a quarter": ("## Results (S1)\n\n- Q2 2025 revenue: \u00a31,204.5m (S1).",
                                                "<p>Revenue in the twelve months to June 2025 was \u00a31,204.5m.</p>"),
    "year to March against March": ("## Results (S1)\n\n- March 2025 sales: \u00a3642.8m (S1).",
                                    "<p>Sales in the year to March 2025 were \u00a3642.8m.</p>"),
    # Three years to a month are no year to it.
    "three years to March": ("## Results (S1)\n\n- Revenue growth in the year to March 2025: 15.2% (S1).",
                             "<p>Revenue grew 15.2% in the three years to March 2025.</p>"),
    # A split year is either of its years, but not the year after.
    "a split-year comparative against the next split year": ("## 2025/26 (S1)\n\n- Revenue: \u00a3642.8m (S1).",
                                                             "<p>Revenue was \u00a3700.0m (2024/25: \u00a3642.8m).</p>"),
    # A line directly under a whole year's title, saying nothing of another time, is that year's.
    "a comparative under the title": ("# Northbridge: 2025 results\n\n- Net debt at year end: \u00a3139.5m (S1).",
                                      "<p>Net debt at year end was \u00a3122.7m (2024: \u00a3139.5m).</p>"),
}


class FiguresMustWarn(OnAWorkspace):
    """A wrong claim whose period can be read one way only is warned of by `figures` as another period's."""

    def test_each_reading_that_can_go_one_way_only_is_warned_of(self):
        for at, (name, (note, page)) in enumerate(FIGURES_MUST_WARN.items()):
            with self.subTest(name):
                found = self.check(note, f"<html><body>{page}</body></html>".encode(), f"https://example.com/warn-{at}.html")
                self.assertTrue(found)
                self.assertEqual({status for status, _ in found.values()}, {"beside_another_period"})


class FiguresAbstain(OnAWorkspace):
    """A correct claim whose period can't be read one way only is never warned about or failed by `figures`."""

    def test_each_reading_that_could_go_two_ways_is_found(self):
        for at, (name, (note, page)) in enumerate(FIGURES_ABSTAINS.items()):
            with self.subTest(name):
                found = self.check(note, f"<html><body>{page}</body></html>".encode(), f"https://example.com/abstain-{at}.html")
                self.assertTrue(found)
                self.assertEqual({text: status for text, (status, _) in found.items() if status != "found"}, {})


if __name__ == "__main__":
    unittest.main()
