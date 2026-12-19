"""Notes that cite by links, as a pilot wrote them, where four things read as failures that weren't: figures that are
the notes' own measurements on rows that link the thing measured; a link that is the whole first cell of a table row,
naming the row's subject; a label in brackets, such as "(S2, a side test)", in a workspace with no Sources list; and a
quotation held to every link on its line rather than the one beside it. A fifth part is `status` noticing a bot check
an older version stored as a page's text. Every workspace here is a throwaway, nothing reaches the network, and
everything in them is fictional."""
import unittest

from support import run_cli  # noqa: F401  (imported first: it points the tool at a throwaway workspace)

from drillcore import entry_details, identity, research, sourcedb
from drillcore import quotes as quotes_module
from drillcore.workspace import Workspace
from test_inline_links import BLOCKED, CODE, GLOSSARY, OTHER, PAGES, PAPER, Links

REPO = "https://codeberg.org/example/scanner"
PULL = "https://codeberg.org/example/scanner/pulls/17"
REPO_PAGES = {
    **PAGES,
    REPO: (200, b"<html><head><title>scanner</title></head><body><p>A scanner for narrowband signals. It reads 512 "
                b"channels.</p></body></html>"),
    PULL: (200, b"<html><head><title>Faster dedispersion</title></head><body><p>This change makes the search "
                b"faster.</p></body></html>"),
}


class Checked(Links):
    def statuses(self) -> dict[tuple[str, int], list[str]]:
        found: dict[tuple[str, int], list[str]] = {}
        con = sourcedb.connect(Workspace(self.root))
        self.addCleanup(con.close)
        for result in research.results(Workspace(self.root), con):
            found.setdefault((result.check, result.line_no), []).append(result.status)
        return found

    def details(self, check: str, line: int) -> list[str]:
        con = sourcedb.connect(Workspace(self.root))
        self.addCleanup(con.close)
        return [r.detail for r in research.results(Workspace(self.root), con) if r.check == check and r.line_no == line]


OWN = f"""# Scanner runs

- The survey covered 1,284 stars ([survey]({PAPER})).

## Our runs (MEASURED)

| Branch | Commits | Tests passed |
|---|---|---|
| [scanner]({REPO}) | 412 | 98 |
| [pull 17]({PULL}) | 6 | 97 |

## Repository

- [The repo]({REPO}) has 412 commits.

## More runs

Our own counts, from the logs (OWN):

- [pull 17]({PULL}): 6 commits, 97 tests passed.
- The readme says "reads 512 channels" ([readme]({REPO})).
"""


class OwnMeasures(Checked):
    """A heading, a table's lead-in or a row marked MEASURED or OWN gives the notes' own measurements: its figures
    aren't judged against the links on their rows, and are reported as not judged for that reason. Quotations are still
    judged, and a figure on an unmarked line still is."""

    def test_marked_figures_are_not_judged_against_their_links(self):
        self.notes(**{"01_runs": OWN})
        self.fetched(REPO_PAGES)
        out, err, code = self.run_with("check", pages=REPO_PAGES)
        found = self.statuses()
        self.assertEqual(found[("numbers", 3)], ["supported"])
        for line in (9, 10, 20):
            self.assertEqual(found[("numbers", line)], ["own_measure"], line)
        self.assertIn("own measurements", self.details("numbers", 9)[0])
        self.assertIn("MEASURED", self.details("numbers", 9)[0])
        # A line not marked is judged as before: the repo's page doesn't give 412 commits.
        self.assertIn("not_in_source", found[("numbers", 14)])
        # A quotation under the marker is judged all the same: someone else's words come from somewhere.
        self.assertEqual(found[("quotations", 21)], ["exact"])
        self.assertEqual(code, 1, out + err)
        self.assertIn("FAIL numbers 01_runs.md:14", out)
        self.assertNotIn("01_runs.md:9 ", out)
        self.assertIn("own measurements", out)
        # Where a figure fails against a code repository's page, check says how to mark the notes' own.
        self.assertIn("(MEASURED)", err)
        self.assertIn("code repository", err)
        out, _, _ = self.run_with("status", pages=REPO_PAGES)
        self.assertIn("(MEASURED)", out.split("Next: ", 1)[1])

    def test_a_marked_lead_in_covers_the_table_below_it_and_no_further(self):
        self.notes(**{"01_n": f"# N\n\nCounted by us (MEASURED):\n\n| Run | Hits |\n|---|---|\n| [scanner]({REPO}) | 7 |\n\n"
                              f"## Next\n\n- Hits: 7 ([survey]({PAPER})).\n"})
        self.fetched(REPO_PAGES)
        self.run_with("check", pages=REPO_PAGES)
        found = self.statuses()
        self.assertEqual(found[("numbers", 7)], ["own_measure"])
        self.assertIn("not_in_source", found[("numbers", 11)])

    def test_marked_rows_are_not_lines_with_nothing_judged(self):
        self.notes(**{"01_runs": OWN})
        self.fetched(REPO_PAGES)
        self.run_with("check", pages=REPO_PAGES)
        ws, con = Workspace(self.root), self.connect()
        # Every row is judged or marked as the notes' own, and the one prose line leads into the rows below it.
        self.assertEqual(research.nothing_judged(ws, list(sourcedb.note_lines(ws, con)), research.results(ws, con)), 0)

    def test_a_link_on_a_marked_row_is_not_reported_by_citations(self):
        pages = {**REPO_PAGES, PULL: (403, b"")}
        self.notes(**{"01_runs": f"# Runs (MEASURED)\n\n- [pull 17]({PULL}): 6 commits.\n- The survey covered 1,284 stars "
                                 f"([survey]({PAPER})).\n"})
        self.fetched(pages)
        out, _, code = self.run_with("citations", pages=pages)
        self.assertNotIn(PULL, out)
        self.assertEqual(code, 0, out)


class SubjectLinks(Checked):
    """In a note with no Sources list, a link to a code host's page that is the whole first cell of a table row names
    what the row is about, and cites nothing by itself. A link anywhere else on the row, a first cell's link to any
    other page, and in a note with a Sources list any first cell's link, cites as before."""

    def test_a_first_cell_link_names_the_rows_subject(self):
        self.notes(**{"01_n": f"# N\n\n| Repo | Commits |\n|---|---|\n| [scanner]({REPO}) | 412 |\n| [readme]({CODE}) | 999 |\n"
                              f"| Scanner ([readme]({CODE})) | 512 |\n| Scanner | 512 | [readme]({CODE}) |\n"
                              f"| Scanner | 999 | [readme]({CODE}) |\n| [scanner]({REPO}) | 512 | [readme]({CODE}) |\n"
                              f"| {REPO} | 413 |\n"})
        self.fetched(REPO_PAGES)
        out, err, _ = self.run_with("check", pages=REPO_PAGES)
        found = self.statuses()
        # A code host's page in the first cell names the row's subject: not judged, and so neither failed nor passed.
        self.assertEqual(found[("numbers", 5)], ["no_source_key"])
        self.assertEqual(found[("numbers", 11)], ["no_source_key"])
        # Any other page there cites the row, as a paper's does in a literature table: the readme doesn't give 999.
        self.assertIn("not_in_source", found[("numbers", 6)])
        self.assertIn("first cell", self.details("numbers", 5)[0])
        self.assertIn("names what the row is about", self.details("numbers", 5)[0])
        # A link that isn't the whole cell, or stands elsewhere on the row, cites it, both ways.
        self.assertEqual(found[("numbers", 7)], ["supported"])
        self.assertEqual(found[("numbers", 8)], ["supported"])
        self.assertIn("not_in_source", found[("numbers", 9)])
        # Beside a subject link, a link elsewhere on the row is what the row cites.
        self.assertEqual(found[("numbers", 10)], ["supported"])
        lines = {line.line_no: line.keys for line in sourcedb.note_lines(Workspace(self.root), self.connect())}
        self.assertEqual(lines[10], (CODE,))
        self.assertNotIn("FAIL numbers 01_n.md:5", out)
        self.assertNotIn(f"[{REPO}]", out)

    def test_a_first_cell_link_still_cites_in_a_note_with_a_sources_list(self):
        self.notes(**{"01_keyed": f"# Keyed\n\n## Results (S1)\n\n| Item | Value |\n|---|---|\n| [scanner]({CODE}) | 512 |\n"
                                  f"| [stars]({CODE}) | 1,284 |\n\n## Sources\n\n- **S1.** Survey. {PAPER}\n"})
        self.fetched()
        self.run_with("check")
        found = self.statuses()
        self.assertEqual(found[("numbers", 7)], ["supported"])
        self.assertEqual(found[("numbers", 8)], ["supported"])
        lines = {line.line_no: line.keys for line in sourcedb.note_lines(Workspace(self.root), self.connect())}
        self.assertEqual(lines[7], ("S1", CODE))

    def test_a_heading_link_still_cites_the_rows_under_it(self):
        self.notes(**{"01_n": f"# N\n\n## The scanner ([readme]({CODE}))\n\n| Repo | Channels |\n|---|---|\n"
                              f"| [scanner]({REPO}) | 512 |\n| [scanner]({REPO}) | 999 |\n"})
        self.fetched(REPO_PAGES)
        self.run_with("check", pages=REPO_PAGES)
        found = self.statuses()
        self.assertEqual(found[("numbers", 7)], ["supported"])
        self.assertIn("not_in_source", found[("numbers", 8)])
        lines = {line.line_no: line.keys for line in sourcedb.note_lines(Workspace(self.root), self.connect())}
        self.assertEqual(lines[7], (CODE,))

    def test_a_quotation_on_a_subject_row_is_held_to_every_link_on_it(self):
        self.notes(**{"01_n": f"# N\n\n| Repo | Says |\n|---|---|\n| [scanner]({REPO}) | \"reads 640 channels\" |\n"
                              f"| [scanner]({REPO}) | \"reads 640 channels\" ([readme]({CODE})) |\n"
                              f"| [scanner]({REPO}) | \"reads 512 channels\" |\n"})
        self.fetched(REPO_PAGES)
        self.run_with("check", pages=REPO_PAGES)
        found = self.statuses()
        self.assertEqual(found[("quotations", 5)], ["not_in_source"])
        self.assertEqual(found[("quotations", 6)], ["not_in_source"])
        self.assertEqual(found[("quotations", 7)], ["exact"])


PREDICTIONS = f"""# Lens

The survey is the starting point ([survey]({PAPER})).

## Predictions

- S1. The drift stays below 3 Hz.
- S2. A narrowband signal repeats every 27 days.
- S3. No signal above 5 sigma.

## Results

- S1 held in 4 of 4 runs.
- S2 held in 3 of 4 runs (S2, a side test).
- S2 came back in 2 runs.
- S2 failed once, in run 7.
- S3 held (S3).
"""


class BracketedLabels(Checked):
    """In a workspace where no note has a Sources list, a key-shaped word in brackets is at most one warning in each
    note for each key, saying no Sources list defines it, never a failure on every line that writes it. Where the
    workspace does cite by keys, a key no list defines still fails, as before."""

    def test_a_label_in_brackets_is_one_warning_a_note_not_a_failure_a_line(self):
        self.notes(**{"01_lens": PREDICTIONS, "02_more": PREDICTIONS.replace("# Lens", "# More")})
        self.fetched()
        out, _, code = self.run_with("citations")
        self.assertEqual(code, 0, out)
        for note in ("01_lens.md", "02_more.md"):
            for key in ("S2", "S3"):
                self.assertEqual(sum(f"{note}:" in line and f" {key} " in line for line in out.splitlines()), 1,
                                 (note, key, out))
        self.assertNotIn("S1 ", out)
        out, err, code = self.run_with("check")
        self.assertNotIn("FAIL citations", out)
        warned = [line for line in out.splitlines() if line.startswith("  WARNING citations")]
        self.assertEqual(len(warned), 4, out)
        self.assertIn("no Sources list defines it", warned[0])
        self.assertIn("link", warned[0])
        lines = {line.line_no: line.keys for line in sourcedb.note_lines(Workspace(self.root), self.connect())}
        self.assertEqual(lines[14], ())

    def test_where_the_workspace_cites_by_keys_a_missing_key_still_fails_on_each_line(self):
        self.notes(**{"01_keyed": f"# Keyed\n\n- Hits: 42 (S1).\n\n## Sources\n\n- **S1.** Survey. {PAPER}\n",
                      "02_n": "# N\n\n- Stars: 1,284 (S2).\n- Dishes: 64 (S2).\n"})
        self.fetched()
        out, _, code = self.run_with("check")
        self.assertEqual(code, 1)
        self.assertIn("FAIL citations 02_n.md:3 [S2]", out)
        self.assertIn("FAIL citations 02_n.md:4 [S2]", out)


class StaleBotChecks(Checked):
    """A workspace fetched by an older version may hold a bot check stored as a page's text. `status` notices it,
    without writing anything, and says to run `fetch --reread`."""

    def test_status_names_a_stored_bot_check_and_writes_nothing(self):
        from unittest import mock
        self.notes(**{"01_lens": f"# Lens\n\n- The abstract gives 77 rows ([abstract]({BLOCKED})).\n"
                                 f"- The survey covered 1,284 stars ([survey]({PAPER})).\n"})
        self.run_with("sources")
        with mock.patch.object(sourcedb, "bot_check", return_value=False):
            self.run_with("fetch")
        self.run_with("check")
        database = Workspace(self.root).database_path
        before = database.read_bytes()
        out, _, code = self.run_with("status")
        self.assertEqual(code, 0)
        self.assertEqual(database.read_bytes(), before)
        self.assertIn("1 stored as text that reads as a bot check", out)
        self.assertIn(f"Next: `{identity.SLUG} fetch --reread`", out)
        self.run_with("fetch", "--reread")
        out, _, _ = self.run_with("status")
        self.assertNotIn("reads as a bot check", out)
        self.assertNotIn("fetch --reread", out)

    def test_text_gathered_by_hand_is_not_named(self):
        import json
        self.notes(**{"01_lens": f"# Lens\n\n- The abstract gives 77 rows ([abstract]({BLOCKED})).\n"})
        self.fetched()
        gathered = self.root / "gathered.jsonl"
        gathered.write_text(json.dumps({"url": BLOCKED, "title": "Just a moment...", "text": "Checking your browser."}) + "\n",
                            encoding="utf-8")
        self.run_with("import-text", str(gathered))
        out, _, _ = self.run_with("status")
        self.assertNotIn("reads as a bot check", out)

    def test_request_access_is_a_challenge_title(self):
        for title in ("Federal Register :: Request Access", "Request Access"):
            with self.subTest(title=title):
                self.assertTrue(entry_details.challenge("Due to aggressive automated scraping, access is limited.", title))
        for title, text in (("How to request access", "Write to the archive to request access to its 2025 tables."),
                            ("Request access to the archive", "The archive holds 1,284 surveys."),
                            ("", "Request access to the 2025 data by writing to the archive."),
                            ("Federal Register :: Rules", "The rule takes effect on 1 March.")):
            with self.subTest(title=title, text=text):
                self.assertFalse(entry_details.challenge(text, title))


TWO_LINKS = (f"# Q\n\n- The readme labels its button \"Scroll Up\" ([readme]({OTHER})), and the survey covered 1,284 stars "
             f"([survey]({PAPER})).\n"
             f"- The survey says \"a narrowband signal repeats every 27 days\" ([survey]({PAPER})); the readme says \"flags "
             f"a hit above 3.5 sigma\" ([readme]({CODE})).\n"
             f"- The readme says \"a narrowband signal repeats every 27 days\" ([readme]({CODE})); see also [the survey]({PAPER}).\n"
             f"- \"A narrowband signal repeats every 27 days\", as we read it. Pages: [readme]({CODE}), [survey]({PAPER}).\n"
             f"- In [the readme]({CODE}) the scanner \"flags a hit above 3.5 sigma\"; [the survey]({PAPER}) has 1,284 stars.\n")


class QuotationBinding(Checked):
    """On a line with several links, a quotation is held to the link straight after it, or else to the links in its own
    sentence, and only when its sentence has none to every link on the line."""

    def test_a_quotation_is_held_to_its_own_link(self):
        pages = {**PAGES, OTHER: (403, b"")}
        self.notes(**{"01_q": TWO_LINKS})
        self.fetched(pages)
        quotes = {(quote.line_no, quote.text): quote.keys for quote in quotes_module.find_quotes(
            "01_q.md", TWO_LINKS, {OTHER: [OTHER], PAPER: [PAPER], CODE: [CODE]})}
        self.assertEqual(quotes[(3, "Scroll Up")], (OTHER,))
        self.assertEqual(quotes[(4, "a narrowband signal repeats every 27 days")], (PAPER,))
        self.assertEqual(quotes[(4, "flags a hit above 3.5 sigma")], (CODE,))
        self.assertEqual(quotes[(5, "a narrowband signal repeats every 27 days")], (CODE,))
        self.assertEqual(quotes[(6, "A narrowband signal repeats every 27 days")], (CODE, PAPER))
        self.assertEqual(quotes[(7, "flags a hit above 3.5 sigma")], (CODE,))
        self.run_with("check", pages=pages)
        found = self.statuses()
        # Its own page refused, the quotation waits on it, rather than failing against the survey beside it.
        self.assertEqual(found[("quotations", 3)], ["source_text_unavailable"])
        self.assertEqual(found[("quotations", 4)], ["exact", "exact"])
        # Not in the readme beside it, but in the survey the line links too: the link beside it is the first place to
        # look, not the only one.
        self.assertEqual(found[("quotations", 5)], ["exact"])
        self.assertEqual(found[("quotations", 6)], ["exact"])
        self.assertEqual(found[("quotations", 7)], ["exact"])

    def test_a_quotation_with_keys_keeps_them(self):
        text = (f"# Q\n\n- It says \"a narrowband signal repeats every 27 days\" (S1), and [the readme]({CODE}) and "
                f"[the survey]({PAPER}) agree.\n")
        quotes = {quote.line_no: quote.keys for quote in quotes_module.find_quotes(
            "01_q.md", text, {"S1": [PAPER], PAPER: [PAPER], CODE: [CODE]})}
        self.assertEqual(quotes[3][0], "S1")


# A note's literature table, as a reader writes one: the first cell names the paper and links it, and the row's figures
# and words are the paper's.
LITERATURE = f"""# Literature

| Paper | Stars | Key line |
|---|---|---|
| [Drift survey]({PAPER}) | 9,999 | "We call it a loud sky" |
| [Drift survey]({PAPER}) | 1,284 | "A narrowband signal repeats every 27 days" |
"""


class LiteratureTables(Checked):
    """A link that is the whole first cell of a row names the row's subject only when it's a code host's page, or the
    row is marked as the notes' own: a paper's link in a literature table cites the row's figures, and a quotation is
    always held to the links on its row."""

    def test_a_papers_link_in_the_first_cell_cites_the_row(self):
        self.notes(**{"01_lit": LITERATURE})
        self.fetched()
        out, _, code = self.run_with("check")
        found = self.statuses()
        self.assertIn("not_in_source", found[("numbers", 5)])
        self.assertEqual(found[("quotations", 5)], ["not_in_source"])
        self.assertEqual(found[("numbers", 6)], ["supported"])
        self.assertEqual(found[("quotations", 6)], ["exact"])
        self.assertEqual(code, 1, out)

    def test_a_first_cell_link_on_a_marked_row_names_its_subject(self):
        self.notes(**{"01_n": f"# N\n\n| Paper | Our reruns |\n|---|---|\n| [Drift survey]({PAPER}) | 9,999 (MEASURED) |\n"})
        self.fetched()
        self.run_with("check")
        self.assertEqual(self.statuses()[("numbers", 5)], ["own_measure"])


class OwnMarkers(Checked):
    """MEASURED or OWN marks a line only as a tag: in brackets of its own, as "(MEASURED)", a cell or heading that is the
    word alone, or a lead-in that opens with it, as "COMPUTED from the table above:" does. A heading in capitals that
    says the word, an address, code or a quotation doesn't. A row that cites a source with a key or a link that isn't a
    code host's is judged whatever marks it, and a lead-in's marker covers the rows straight after it."""

    def marked(self, text: str) -> dict[int, bool]:
        self.notes(**{"01_n": text})
        return {line.line_no: line.own for line in sourcedb.note_lines(Workspace(self.root), self.connect())}

    def test_what_is_a_marker(self):
        for heading, own in (("## Runs (MEASURED)", True), ("## Runs ( OWN )", True), ("## MEASURED", True),
                             ("## OWN", True), ("MEASURED from the logs:", True), ("OWN:", True),
                             ("## WHAT THE SURVEY MEASURED", False), ("## OWN RESULTS", False),
                             ("## MEASURED RESULTS", False), ("## Results as MEASURED by the survey", False),
                             ("## THE OWN GOAL", False), ("## Runs `(OWN)`", False), ('## Runs "(MEASURED)"', False),
                             ("## Runs (MEASURED by the survey)", False), ("## Runs (measured)", False),
                             ("## SHOWN here", False), ("## KNOWN issues", False), ("## OWNER counts", False),
                             ("## UNMEASURED", False)):
            with self.subTest(heading=heading):
                self.assertEqual(self.marked(f"# N\n\n{heading}\n\n- [pull 17]({PULL}): 6 commits.\n")[5], own)

    def test_a_marker_in_an_address_is_none(self):
        found = self.marked(f"# N\n\n- [pull 17]({PULL}?view=(OWN)): 6 commits.\n- [pull 17]({PULL}#MEASURED): 6 commits.\n")
        self.assertFalse(found[3])
        self.assertFalse(found[4])

    def test_a_cell_that_is_the_marker(self):
        found = self.marked(f"# N\n\n| Run | Source | Hits |\n|---|---|---|\n| [scanner]({REPO}) | OWN | 7 |\n"
                            f"| [scanner]({REPO}) | OWNER | 7 |\n| OWN | - | 7 |\n")
        self.assertTrue(found[5])
        self.assertFalse(found[6])
        # A first cell is the row's label.
        self.assertFalse(found[7])

    def test_a_row_that_cites_a_source_is_judged_under_a_marked_heading(self):
        self.notes(**{"01_n": f"# N\n\n## Runs (MEASURED)\n\n- [pull 17]({PULL}): 6 commits.\n"
                              f"- The survey covered 9,999 stars ([survey]({PAPER})).\n"
                              f"| Stars (S1) | 9,999 |\n\n## Sources\n\n- **S1.** Survey. {PAPER}\n"})
        self.fetched(REPO_PAGES)
        out, _, code = self.run_with("check", pages=REPO_PAGES)
        found = self.statuses()
        self.assertEqual(found[("numbers", 5)], ["own_measure"])
        self.assertIn("not_in_source", found[("numbers", 6)])
        self.assertIn("not_in_source", found[("numbers", 7)])
        self.assertEqual(code, 1, out)

    def test_a_lead_in_marker_covers_the_rows_straight_after_it(self):
        self.notes(**{"01_n": f"# N\n\nCounted by us (MEASURED):\n\n| Run | Hits |\n|---|---|\n| [scanner]({REPO}) | 7 |\n\n"
                              f"- [pull 17]({PULL}): 6 commits.\n"})
        found = {line.line_no: line.own for line in sourcedb.note_lines(Workspace(self.root), self.connect())}
        self.assertTrue(found[7])
        self.assertFalse(found[9])

    def test_a_marked_row_that_cites_a_source_is_judged_and_warned_of(self):
        self.notes(**{"01_n": f"# N\n\n| Item | Value | Source |\n|---|---|---|\n| Stars (OWN) | 1,284 | [survey]({PAPER}) |\n"
                              f"| Commits (OWN) | 412 | [scanner]({REPO}) |\n"})
        self.fetched(REPO_PAGES)
        out, err, code = self.run_with("check", "--strict", pages=REPO_PAGES)
        found = self.statuses()
        self.assertEqual(found[("numbers", 5)], ["supported"])
        self.assertEqual(found[("citations", 5)], ["resolves", "marked_but_cited"])
        self.assertEqual(found[("numbers", 6)], ["own_measure"])
        self.assertEqual(code, 1, out + err)
        # Strict lists each own measurement, and the count reads as one.
        self.assertIn("1 own measurement, not judged", out)
        self.assertIn("OWN MEASUREMENT numbers 01_n.md:6", out)


QUOTED_TWICE = f"""# Q

As [the survey]({PAPER}) puts it, "A narrowband signal repeats every 27 days" ([what a hit is]({GLOSSARY})).

| Source | Line | See |
|---|---|---|
| [the survey]({PAPER}) | "A narrowband signal repeats every 27 days" | [hits]({GLOSSARY}) |

| Term | Says |
|---|---|
| repeat | [the survey]({PAPER}) says "A narrowband signal repeats every 27 days" — [glossary]({GLOSSARY}) |

The survey says "A narrowband signal repeats every 28 days" ([survey]({PAPER}), [glossary]({GLOSSARY})).
"""


class QuotationFallback(Checked):
    """The link beside a quotation is the first place it's looked for, then the links in its sentence or cell, then
    every link on its line: a quotation another link on the line gives isn't failed for the one beside it."""

    def test_a_quotation_falls_back_to_the_other_links_on_its_line(self):
        self.notes(**{"01_q": QUOTED_TWICE})
        self.fetched()
        self.run_with("check")
        found = self.statuses()
        for line in (3, 7, 11):
            self.assertEqual(found[("quotations", line)], ["exact"], line)
        self.assertEqual(found[("quotations", 13)], ["not_in_source"])
        self.assertIn(PAPER, self.details("quotations", 13)[0])


REQUEST_ACCESS = (200, b"<html><head><title>Federal Register :: Request Access</title></head><body><p>Due to aggressive "
                       b"automated scraping, please complete the form.</p></body></html>")


class StoredBotChecksAreNotJudged(Checked):
    """A bot check an older version stored as a page's text is no source: `check` and `assay` judge nothing against it,
    say to run `fetch --reread`, and change nothing that's stored."""

    def test_nothing_is_judged_against_a_stored_bot_check(self):
        from unittest import mock

        from drillcore import judge
        pages = {**PAGES, BLOCKED: REQUEST_ACCESS}
        self.notes(**{"01_n": f"# N\n\n- The survey covered 1,284 stars ([survey]({PAPER})).\n"
                              f"- The rule says \"aggressive automated scraping\" ([rule]({BLOCKED})).\n"
                              f"- The rule took 1 form ([rule]({BLOCKED})).\n"})
        self.run_with("sources", pages=pages)
        with mock.patch.object(sourcedb, "bot_check", return_value=False):
            self.run_with("fetch", pages=pages)
        con = self.connect()
        stored = con.execute("SELECT * FROM documents ORDER BY url").fetchall()
        out, err, _ = self.run_with("check", pages=pages)
        found = self.statuses()
        self.assertEqual(found[("quotations", 4)], ["source_text_unavailable"])
        self.assertEqual(found[("numbers", 5)], ["source_text_unavailable"])
        for line in (4, 5):
            self.assertIn("fetch --reread", " ".join(self.details("quotations" if line == 4 else "numbers", line)))
        self.assertIn("fetch --reread", out + err)
        self.assertEqual(con.execute("SELECT * FROM documents ORDER BY url").fetchall(), stored)
        self.assertNotIn(BLOCKED, judge.fact_bank(Workspace(self.root), con).sources)
        self.assertIn(PAPER, judge.fact_bank(Workspace(self.root), con).sources)


class RequestAccessTitles(unittest.TestCase):
    """"Request Access" is a bot check's title only as a whole title, or after a site's name and a double colon, on a
    short page. No other challenge title takes a prefix."""

    def test_which_titles_are_a_bot_check(self):
        short = "Due to aggressive automated scraping, access is limited."
        for title, text, check in (("Federal Register :: Request Access", short, True), ("Request Access", short, True),
                                   ("Request Access | Example Journal", short, False),
                                   ("Members | Request Access", short, False),
                                   ("Federal Register :: Request Access", "The rule. " * 80, False),
                                   ("Our archive | Just a moment", short, False),
                                   ("Guide: Just a moment", short, False),
                                   ("Just a moment...", short, True),
                                   ("Attention Required! | Cloudflare", short, True)):
            with self.subTest(title=title, chars=len(text)):
                self.assertEqual(entry_details.challenge(text, title), check)


if __name__ == "__main__":
    unittest.main()
