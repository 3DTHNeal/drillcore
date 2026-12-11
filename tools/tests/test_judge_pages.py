"""Tests for what the assay reads in a page a site builds from its notes: code named in a draft, a commit's hash, a page
written as HTML, figures given a direction, notes a later note replaces, drafts held to their own notes and figures held
to what they're about. Every note, draft and source here is made up, in a throwaway copy of the example workspace."""
import unittest

from support import (
    CODE_ROOT,
    write_docx,  # noqa: F401  (support sets up the throwaway workspace before drillcore is imported)
)

from drillcore import judge
from test_judge import Judged


class CodeInADraft(Judged):
    """A page about code names functions and commits. `Flask.run` in a code span is code, and a hash is no figure."""

    def test_a_dotted_name_in_a_code_span_is_code_not_a_domain(self):
        self.draft("# Draft\n\n| `src/app.py` | `Flask.run` | `AppContext.pop` |\n\n"
                   "It calls `os.path.join()` and `View.as_view.view` through `src/flask/views.py:View.as_view.view`.\n")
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
        self.assertIn("the notes give it as a fall", detail)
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
        # A scope whose drafts pattern matches no draft is refused, so each has one to match.
        for name in ("a-0.md", "b-0.md", "home.md"):
            self.draft("# Placeholder\n", name=name)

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


class ReviewFindings(Judged):
    """What the adversarial review and QA found in this work, each kept as a test so it stays fixed."""

    def fails(self, check="numbers"):
        return [item for _, verdict, item in self.problems(check) if verdict == judge.FAIL]

    def warned(self, marker):
        return [r.item for r in self.results("numbers") if r.verdict == judge.WARN and marker in r.detail]

    # HTML a browser shows in full, which the reader must read in full.
    def test_a_table_without_its_optional_end_tags_keeps_every_cell_and_what_follows(self):
        self.draft("<h1>D</h1><table><tr><th>Item<th>Value</tr><tr><td>Revenue<td>$560M</tr></table>"
                   "<p>Costs were $888.8M.</p>", name="p.html")
        self.assertEqual(self.fails(), ["$560M", "$888.8M"])

    def test_a_nested_table_keeps_the_outer_row(self):
        self.draft("<table><tr><td>Revenue $560M<table><tr><td>inner 551.1</td></tr></table></td></tr></table>",
                   name="p.html")
        self.assertEqual(self.fails(), ["$560M"])

    def test_cells_holding_paragraphs_stay_in_their_row(self):
        self.draft("<table><tr><td><p>Item</p></td><td><p>Value</p></td></tr>"
                   "<tr><td><p>Revenue</p></td><td><p>multi</p><p>$560M</p></td></tr></table>", name="p.html")
        self.assertEqual(self.fails(), ["$560M"])

    def test_svg_text_is_read(self):
        self.draft('<h1>D</h1><p>Chart below.</p><svg><style>.a{}</style><text x="1" y="9">Revenue $560M</text></svg>',
                   name="p.html")
        self.assertEqual(self.fails(), ["$560M"])

    def test_an_image_s_description_is_read(self):
        self.draft('<h1>D</h1><p><img src="chart.png" alt="Figure 2: revenue of $560M"></p>', name="p.html")
        self.assertEqual(self.fails(), ["$560M"])

    def test_every_address_a_page_can_send_a_reader_to_is_judged(self):
        for page in ('<p>Read <a href="https://evil.xyz/login">our page</p>',
                     '<p>Docs: <code>see <a href="//evil.xyz">here</a></code></p>',
                     '<head><base href="https://evil.xyz/"></head><p><a href="login">Sign in</a></p>',
                     '<head><meta http-equiv="refresh" content="0;url=https://evil.xyz/"></head><p>Hi.</p>',
                     '<img usemap="#m"><map name="m"><area href="https://evil.xyz/" shape="default"></map>',
                     '<form action="https://evil.xyz/"><button>Go</button></form>',
                     '<iframe src="https://evil.xyz/frame"></iframe>'):
            with self.subTest(page):
                self.draft("<h1>D</h1>" + page, name="p.html")
                self.assertTrue([item for item in self.fails("links") if "evil.xyz" in item], self.problems("links"))

    # A domain in a code span.
    def test_a_domain_in_a_code_span_is_judged_unless_it_reads_as_code(self):
        self.draft("# D\n\nLog in at `paypal-secure.xyz`, `bit.ly`, `evil.ru` or `Evil.xyz`.\n"
                   "It calls `Flask.run`, `AppContext.pop`, `Visitor.visit`, `View.as_view()` and `src/attr/_make.py:attrs.wrap`.\n")
        self.assertEqual(self.fails("links"), ["paypal-secure.xyz", "bit.ly", "evil.ru", "Evil.xyz"])

    # Scopes.
    def test_a_scope_s_drafts_pattern_matches_in_any_case(self):
        (self.ws.root / "research" / "lens_a.md").write_text(LENS_A, encoding="utf-8")
        (self.ws.root / "research" / "lens_b.md").write_text(LENS_B, encoding="utf-8")
        self.settings('[[assay.scope]]\ndrafts = ["alpha-*.md"]\nnotes = ["lens_a.md"]')
        self.draft("# A\n\nalpha's share was 77.7%.\n", name="Alpha-page.md")
        self.assertEqual(self.fails(), ["77.7%"])

    def test_a_scope_whose_drafts_or_notes_match_nothing_is_refused_whatever_is_judged(self):
        (self.ws.root / "research" / "lens_a.md").write_text(LENS_A, encoding="utf-8")
        self.draft("# A\n\n41.0%.\n", name="alpha-page.md")
        for scope in ('drafts = ["alpah-*.md"]\nnotes = ["lens_a.md"]', 'drafts = ["alpha-*.md"]\nnotes = ["lens_c.md"]'):
            with self.subTest(scope):
                self.ws.config_path.write_text((CODE_ROOT / "example" / "workspace.toml").read_text(encoding="utf-8")
                                               + f"\n[[assay.scope]]\n{scope}\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.results("numbers")

    def test_a_scope_with_no_notes_says_so(self):
        self.settings('[[assay.scope]]\ndrafts = ["a-*"]')
        self.draft("# A\n\n41.0%.\n", name="a-1.md")
        with self.assertRaises(ValueError) as raised:
            self.results("numbers")
        self.assertIn("has no notes", str(raised.exception))

    # Superseded notes.
    def test_superseded_notes_in_a_cycle_are_refused_and_a_chain_names_its_last_note(self):
        (self.ws.root / "research" / "04_run1.md").write_text(OLD_RUN, encoding="utf-8")
        (self.ws.root / "research" / "05_run1a.md").write_text(NEW_RUN, encoding="utf-8")
        (self.ws.root / "research" / "06_run1b.md").write_text("# Run 1b\n\nNothing yet.\n", encoding="utf-8")
        self.settings('[notes.superseded]\n"04_run1.md" = "05_run1a.md"\n"05_run1a.md" = "06_run1b.md"')
        self.draft("# D\n\nThe edge over novel pairs was 0.589.\n")
        [detail] = [r.detail for r in self.results("numbers") if r.verdict == judge.WARN and "superseded" in r.detail]
        self.assertIn("which 06_run1b.md supersedes", detail)
        self.ws.config_path.write_text(self.ws.config_path.read_text(encoding="utf-8").replace(
            '"05_run1a.md" = "06_run1b.md"', '"05_run1a.md" = "04_run1.md"'), encoding="utf-8")
        with self.assertRaises(ValueError) as raised:
            self.results("numbers")
        self.assertIn("cycle", str(raised.exception))

    # Entities.
    def test_a_comparison_gives_each_figure_the_entity_on_its_side(self):
        (self.ws.root / "research" / "07_margins.md").write_text(
            "# Margins\n\n- Alpha Widgets gross margin was 41.2%.\n- Beta Gears gross margin was 37.5%.\n", encoding="utf-8")
        self.settings('[consistency]\nentities = ["Alpha Widgets", "Beta Gears"]')
        self.draft("# D\n\nAlpha Widgets' margin of 41.2% beat Beta Gears' 37.5% in 2025.\n")
        self.assertEqual(self.warned("given here for"), [])
        self.draft("# D\n\nAlpha Widgets' margin of 37.5% beat Beta Gears' 41.2% in 2025.\n")
        self.assertEqual(self.warned("given here for"), ["37.5%", "41.2%"])

    def test_the_entities_are_part_of_the_seal(self):
        (self.ws.root / "research" / "06_repos.md").write_text(REPOS, encoding="utf-8")
        path = self.draft("# D\n\nscipy moved 8% of the time.\n")
        self.results("numbers")
        self.settings('[consistency]\nentities = ["scipy", "pandas"]')
        self.assertIn("rules", judge.stale(self.ws, self.con, path))

    def test_a_long_word_with_no_slash_is_read_quickly(self):
        import time
        figures = " ".join(f"scipy {n}.5%" for n in range(10, 40))
        (self.ws.root / "research" / "06_repos.md").write_text(REPOS, encoding="utf-8")
        self.settings('[consistency]\nentities = ["scipy", "pandas"]')
        self.draft("# D\n\n" + "x" * 10000 + " " + figures + ".\n")
        began = time.monotonic()
        self.results("numbers")
        self.assertLess(time.monotonic() - began, 3)

    # Direction.
    def test_a_level_after_to_or_from_has_no_direction_and_a_move_against_the_notes_words_does(self):
        (self.ws.root / "research" / "07_dir.md").write_text(
            "# Moves\n\n| Item | 2025 |\n|---|---|\n| Inflation | -2.4% |\n| Balance | -$3.2 million |\n"
            "| Operating margin | -5.2% |\n\nRevenue rose 12.5% in the year.\n", encoding="utf-8")
        self.draft("# D\n\nInflation rose to -2.4%. The balance fell to -$3.2 million.\n"
                   "Operating margin improved from -5.2% to 3.4%.\n")
        self.assertEqual(self.warned("direction"), [])
        self.draft("# D\n\nRevenue fell 12.5% in the year.\n")
        self.assertEqual(self.warned("direction"), ["12.5%"])

    # Hashes.
    def test_a_figure_in_scientific_notation_is_no_hash(self):
        self.draft("# D\n\nThe count was 5511e10.\n")
        self.assertEqual(self.fails(), ["5511"])


if __name__ == "__main__":
    unittest.main()
