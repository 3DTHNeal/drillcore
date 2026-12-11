"""Tests for what the assay reads in a page a site builds from its notes: code named in a draft, a commit's hash, a page
written as HTML, figures given a direction, notes a later note replaces, drafts held to their own notes and figures held
to what they're about. Every note, draft and source here is made up, in a throwaway copy of the example workspace."""
import unittest

from support import write_docx  # noqa: F401  (support sets up the throwaway workspace before drillcore is imported)

from drillcore import judge
from test_judge import Judged


class CodeInADraft(Judged):
    """A page about code names functions and commits. `Flask.run` in a code span is code, and a hash is no figure."""

    def test_a_dotted_name_in_a_code_span_is_code_not_a_domain(self):
        self.draft("# Draft\n\n| `src/app.py` | `Flask.run` | `AppContext.pop` |\n\n"
                   "It calls `os.path.join` and `View.as_view.view` through `src/flask/views.py:View.as_view.view`.\n")
        self.assertEqual(self.problems("links"), [])

    def test_a_web_address_in_a_code_span_is_still_judged(self):
        self.draft("# Draft\n\nSee `https://elsewhere.example/page`, `other.com` and `Evil.org`.\n")
        self.assertEqual([item for _, _, item in self.problems("links")],
                         ["https://elsewhere.example/page", "other.com", "Evil.org"])

    def test_outside_a_code_span_a_dotted_name_is_still_a_domain(self):
        self.draft("# Draft\n\nIt calls Flask.run at start.\n")
        self.assertEqual([item for _, _, item in self.problems("links")], ["Flask.run"])

    def test_a_commit_hash_is_not_a_number(self):
        self.draft("# Draft\n\nRead from [`314e623`](https://github.com/acme/app/commit/314e623304f32e7e9e31c49d63e58bc73b54dcd0)"
                   " and 3e71b00bc1a6. Revenue was 551.1.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], [])

    def test_a_figure_beside_a_word_is_still_a_figure(self):
        self.draft("# Draft\n\nRevenue was 551.1 and 999e9 and 4471b3.\n")
        self.assertEqual([item for _, _, item in self.problems("numbers")], ["999", "4471"])




class HtmlDrafts(Judged):
    """A site's page is judged as a Markdown draft is, without the data its scripts draw from."""

    def test_an_html_page_is_judged_and_its_script_data_isnt(self):
        self.draft("<html><head><script>var points = [999.9, 123.4];</script></head><body>"
                   "<h1>Results</h1><p>Revenue was $551.1M, not <b>$560M</b>.</p>"
                   "<p>See <a href='https://elsewhere.example/x'>this</a>.</p></body></html>", name="page.html")
        self.assertEqual([(line, item) for line, _, item in self.problems("numbers")], [(3, "$560M")])
        self.assertEqual([(line, item) for line, _, item in self.problems("links")], [(5, "https://elsewhere.example/x")])


DIRECTION_NOTE = """# Moves notes

Fictional, for the tests.

## Results (S1)

| Item | 2025 |
|---|---|
| Revenue change | -3.7% |
| Order growth | +12.5% |
| Files saved against communities | -40% |
| Staff change | 2.2% |

## Sources

- **S1.** Northbridge Robotics. Annual report. https://example.com/northbridge/annual-2025.html
"""


class Direction(Judged):
    """A figure written negative beside a word of increase, or one the notes give as a fall stated as a rise."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "03_moves.md").write_text(DIRECTION_NOTE, encoding="utf-8")

    def warned(self):
        return [(r.item, r.detail) for r in self.results("numbers") if r.verdict == judge.WARN and "direction" in r.detail]

    def test_a_negative_figure_beside_a_word_of_increase_is_a_warning(self):
        self.draft("# Draft\n\nIts files save \u221240% of what communities save.\n")
        [(item, detail)] = self.warned()
        self.assertEqual(item, "40%")
        self.assertIn("written negative beside 'save'", detail)

    def test_a_negative_figure_beside_a_word_of_decrease_reads_as_a_double_negative(self):
        self.draft("# Draft\n\nRevenue fell -3.7% in the year.\n")
        [(_, detail)] = self.warned()
        self.assertIn("beside 'fell'", detail)

    def test_a_fall_in_the_notes_stated_as_a_rise_is_a_warning(self):
        self.draft("# Draft\n\nRevenue rose 3.7% in the year, and orders grew 12.5%.\n")
        [(item, detail)] = self.warned()
        self.assertEqual(item, "3.7%")
        self.assertIn("the notes give it as -3.7%", detail)
        self.assertIn("01_northbridge.md:22 and 1 more", detail)

    def test_a_rise_in_the_notes_stated_as_a_fall_is_a_warning(self):
        self.draft("# Draft\n\nOrders fell by 12.5%.\n")
        [(item, _)] = self.warned()
        self.assertEqual(item, "12.5%")

    def test_figures_stated_as_the_notes_give_them_pass(self):
        self.draft("# Draft\n\nRevenue fell 3.7%, orders rose 12.5%, revenue change was -3.7%, and staff grew 2.2%.\n"
                   "A range of 10-40% is no negative, and up to 2025 revenue was -3.7% on the year.\n")
        self.assertEqual(self.warned(), [])

    def test_a_word_of_direction_far_from_the_figure_or_past_another_figure_says_nothing_of_it(self):
        self.draft("# Draft\n\nOrders grew in the year by 12.5% while revenue changed -3.7%.\n"
                   "Revenue rose over a long and difficult and eventful year, to a change of -3.7%.\n")
        self.assertEqual(self.warned(), [])


if __name__ == "__main__":
    unittest.main()
