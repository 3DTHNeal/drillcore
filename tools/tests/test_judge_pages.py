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

    def test_a_one_digit_negative_figure_beside_a_word_of_increase_is_a_warning_too(self):
        self.draft("# Draft\n\nIts files save \u22129% of what communities save.\n")
        self.assertEqual([item for item, _ in self.warned()], ["9%"])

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

    def test_a_word_in_another_cell_of_a_table_row_gives_no_direction(self):
        self.draft("# Draft\n\n| Habit | Change |\n|---|---|\n| grow | -3.7% |\n| save | \u22129% |\n")
        self.assertEqual(self.warned(), [])

    def test_a_word_of_direction_far_from_the_figure_or_past_another_figure_says_nothing_of_it(self):
        self.draft("# Draft\n\nOrders grew in the year by 12.5% while revenue changed -3.7%.\n"
                   "Revenue rose over a long and difficult and eventful year, to a change of -3.7%.\n")
        self.assertEqual(self.warned(), [])


OLD_RUN = """# Run 1, first reading

| Measure | Value |
|---|---|
| Edge over novel pairs | 0.589 |
| Commits read | 8,071 |
"""
NEW_RUN = """# Run 1a, the narrower reading

| Measure | Value |
|---|---|
| Commits read | 8,071 |
| Edge over novel pairs, leave one out | 0.512 |
"""


class Superseded(Judged):
    """A figure only a note that a later note replaces holds is a warning, naming both."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "04_run1.md").write_text(OLD_RUN, encoding="utf-8")
        (self.ws.root / "research" / "05_run1a.md").write_text(NEW_RUN, encoding="utf-8")

    def test_a_figure_only_a_superseded_note_holds_is_a_warning(self):
        self.settings('[notes.superseded]\n"04_run1.md" = "05_run1a.md"')
        self.draft("# Draft\n\nThe edge over novel pairs was 0.589 over 8,071 commits.\n")
        found = [(r.verdict, r.item, r.detail) for r in self.results("numbers") if r.line]
        self.assertEqual([(verdict, item) for verdict, item, _ in found], [(judge.WARN, "0.589")])
        self.assertIn("only in 04_run1.md, which 05_run1a.md supersedes", found[0][2])

    def test_without_the_setting_nothing_is_said(self):
        self.draft("# Draft\n\nThe edge over novel pairs was 0.589 over 8,071 commits.\n")
        self.assertEqual(self.problems("numbers"), [])

    def test_a_setting_that_names_no_note_is_refused(self):
        self.settings('[notes.superseded]\n"04_run1.md" = "06_missing.md"')
        self.draft("# Draft\n\nThe edge was 0.589.\n")
        with self.assertRaises(ValueError) as raised:
            self.results("numbers")
        self.assertIn("06_missing.md", str(raised.exception))

    def test_the_setting_is_part_of_the_seal(self):
        self.draft("# Draft\n\nThe edge over novel pairs was 0.589.\n")
        before = self.results(judge.VERDICT)[0].item
        self.settings('[notes.superseded]\n"04_run1.md" = "05_run1a.md"')
        self.assertNotEqual(self.results(judge.VERDICT)[0].item, before)


LENS_A = """# Lens A on the repos

| Repo | Share |
|---|---|
| alpha | 41.0% |
| beta | 8.0% |
"""
LENS_B = """# Lens B on the repos

| Repo | Share |
|---|---|
| alpha | 77.7% |
"""


class Scopes(Judged):
    """A set of drafts held to its own notes, so a figure some other note happens to hold doesn't pass it."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "lens_a.md").write_text(LENS_A, encoding="utf-8")
        (self.ws.root / "research" / "lens_b.md").write_text(LENS_B, encoding="utf-8")
        self.settings('[[assay.scope]]\ndrafts = ["a-*.md"]\nnotes = ["lens_a.md"]\n\n'
                      '[[assay.scope]]\ndrafts = ["b-*", "home.md"]\nnotes = ["lens_b.md", "lens_a.md"]')

    def test_a_draft_in_a_scope_is_held_to_its_notes_alone(self):
        self.draft("# A on alpha\n\nalpha's share was 41.0%, and 77.7% elsewhere; revenue was $551.1M.\n", name="a-alpha.md")
        self.assertEqual([item for _, verdict, item in self.problems("numbers") if verdict == judge.FAIL], ["77.7%", "$551.1M"])

    def test_a_draft_in_no_scope_is_held_to_every_note(self):
        self.draft("# Other\n\nalpha's share was 41.0% and 77.7%; revenue was $551.1M.\n", name="other.md")
        self.assertEqual([item for _, verdict, item in self.problems("numbers") if verdict == judge.FAIL], [])

    def test_a_scope_can_hold_several_notes(self):
        self.draft("# Home\n\nalpha's shares were 41.0% and 77.7%.\n", name="home.md")
        self.assertEqual([item for _, verdict, item in self.problems("numbers") if verdict == judge.FAIL], [])

    def test_the_seal_names_the_scope_s_notes(self):
        self.draft("# A\n\nalpha's share was 41.0%.\n", name="a-alpha.md")
        before = self.results(judge.VERDICT)[0].item
        (self.ws.root / "research" / "lens_b.md").write_text(LENS_B + "\nMore.\n", encoding="utf-8")
        self.assertEqual(self.results(judge.VERDICT)[0].item, before)
        (self.ws.root / "research" / "lens_a.md").write_text(LENS_A + "\nMore.\n", encoding="utf-8")
        self.assertNotEqual(self.results(judge.VERDICT)[0].item, before)

    def test_a_draft_two_scopes_claim_is_refused(self):
        self.draft("# Both\n\n41.0%.\n", name="a-b-both.md")
        self.settings('[[assay.scope]]\ndrafts = ["*both*"]\nnotes = ["lens_b.md"]')
        with self.assertRaises(ValueError) as raised:
            self.results("numbers")
        self.assertIn("a-b-both.md", str(raised.exception))

    def test_a_scope_whose_notes_match_nothing_is_refused(self):
        self.settings('[[assay.scope]]\ndrafts = ["c-*"]\nnotes = ["lens_c.md"]')
        self.draft("# C\n\n41.0%.\n", name="c-alpha.md")
        with self.assertRaises(ValueError) as raised:
            self.results("numbers")
        self.assertIn("lens_c.md", str(raised.exception))


REPOS = """# Moves by repo

| Repo | Pulled that moved |
|---|---|
| scipy | 12% |
| pandas | 8% |

Across the run, 41% of judged functions stayed put.
"""


class AboutWhat(Judged):
    """A figure a draft's sentence ties to one entity must be one the notes give on a line about that entity."""

    def setUp(self):
        super().setUp()
        (self.ws.root / "research" / "06_repos.md").write_text(REPOS, encoding="utf-8")
        self.settings('[consistency]\nentities = ["scipy", "pandas", "numpy"]')

    def warned(self):
        return [(r.item, r.detail) for r in self.results("numbers") if r.verdict == judge.WARN and "given here for" in r.detail]

    def test_a_figure_the_notes_give_for_another_entity_or_for_none_is_a_warning(self):
        self.draft("# Draft\n\n41% of scipy's pulled functions moved, against 8% of pandas's and 12% of numpy's.\n")
        found = self.warned()
        self.assertEqual([item for item, _ in found], ["41%", "12%"])
        self.assertIn("for scipy", found[0][1])
        self.assertIn("about no one entity", found[0][1])
        self.assertIn("for numpy", found[1][1])
        self.assertIn("scipy", found[1][1])

    def test_a_figure_given_for_its_entity_passes(self):
        self.draft("# Draft\n\nscipy's pulled functions moved 12% of the time; pandas's 8%.\n\n"
                   "| Repo | Moved |\n|---|---|\n| pandas | 8% |\n| scipy | 12% |\n")
        self.assertEqual(self.warned(), [])

    def test_an_entity_named_only_in_code_or_a_path_ties_nothing(self):
        self.draft("# Draft\n\n| Rank | Function | Reach |\n|---|---|---|\n| 10 | `numpy/scipy.py:Array.sum` | 41% |\n\n"
                   "In numpy/scipy/core, 41% of judged functions stayed put.\n")
        self.assertEqual(self.warned(), [])

    def test_a_sentence_that_names_no_entity_is_not_held_to_one(self):
        self.draft("# scipy\n\nAcross the run, 41% of judged functions stayed put.\n")
        self.assertEqual(self.warned(), [])

    def test_without_entities_nothing_is_said(self):
        (self.ws.config_path).write_text(self.ws.config_path.read_text(encoding="utf-8").replace(
            'entities = ["scipy", "pandas", "numpy"]', "entities = []"), encoding="utf-8")
        self.draft("# Draft\n\n41% of scipy's pulled functions moved.\n")
        self.assertEqual(self.warned(), [])


if __name__ == "__main__":
    unittest.main()
