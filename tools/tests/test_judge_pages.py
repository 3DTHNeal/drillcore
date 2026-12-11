"""Tests for what the assay reads in a page a site builds from its notes: code named in a draft, a commit's hash, a page
written as HTML, figures given a direction, notes a later note replaces, drafts held to their own notes and figures held
to what they're about. Every note, draft and source here is made up, in a throwaway copy of the example workspace."""
import unittest

from support import write_docx  # noqa: F401  (support sets up the throwaway workspace before drillcore is imported)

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


if __name__ == "__main__":
    unittest.main()
