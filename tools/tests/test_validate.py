"""Tests for the validation benchmark: the seeded errors it makes, the corpus it makes them from, how it scores what the
checks report, and that the results published in validation/ are the ones the code gives now."""
import json
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from support import CODE_ROOT

import validate


class Intervals(unittest.TestCase):
    def test_wilson_matches_published_values(self):
        low, high = validate.wilson(8, 10)
        self.assertAlmostEqual(low, 0.4902, places=4)
        self.assertAlmostEqual(high, 0.9433, places=4)

    def test_wilson_at_the_ends_stays_inside_zero_and_one(self):
        low, high = validate.wilson(0, 10)
        self.assertEqual(low, 0.0)
        self.assertAlmostEqual(high, 0.2775, places=4)
        low, high = validate.wilson(10, 10)
        self.assertAlmostEqual(low, 0.7225, places=4)
        self.assertEqual(high, 1.0)

    def test_wilson_of_nothing_says_nothing(self):
        self.assertIsNone(validate.wilson(0, 0))


class Operators(unittest.TestCase):
    def test_last_digit_moves_the_last_digit_by_one(self):
        self.assertEqual(validate.last_digit("551.1"), "551.2")
        self.assertEqual(validate.last_digit("$43.8M"), "$43.9M")
        self.assertEqual(validate.last_digit("4,219"), "4,218")
        self.assertEqual(validate.last_digit("+6.8%"), "+6.9%")

    def test_inner_digit_changes_the_second_digit_by_five(self):
        self.assertEqual(validate.inner_digit("551.1"), "501.1")
        self.assertEqual(validate.inner_digit("£642.8m"), "£692.8m")
        self.assertEqual(validate.inner_digit("$0.62"), "$0.12")
        self.assertIsNone(validate.inner_digit("7%"))

    def test_transpose_swaps_the_first_unequal_neighbours(self):
        self.assertEqual(validate.transpose("551.1"), "515.1")
        self.assertEqual(validate.transpose("1,284.6"), "2,184.6")
        self.assertEqual(validate.transpose("4.7%"), "7.4%")
        self.assertIsNone(validate.transpose("1.1"))

    def test_only_the_first_number_of_a_range_is_changed(self):
        self.assertEqual(validate.last_digit("$835M to $845M"), "$836M to $845M")

    def test_flip_sign(self):
        self.assertEqual(validate.flip_sign("+6.8%"), "-6.8%")
        self.assertEqual(validate.flip_sign("-3.7%"), "+3.7%")
        self.assertEqual(validate.flip_sign("11.9%"), "-11.9%")

    def test_quotation_operators(self):
        self.assertEqual(validate.drop_word("a b c d e"), "a b d e")
        self.assertEqual(validate.swap_words("a b c d e"), "a b d c e")
        self.assertIsNone(validate.swap_words("a b c c e"))


def write_case(root: Path, toml: str, note: str = "# N\n\n- Revenue was $5.1M (S1).\n", source: str = "<p>Revenue was $5.1 million.</p>") -> Path:
    case = root / "c"
    (case / "sources").mkdir(parents=True)
    (case / "note.md").write_text(note, encoding="utf-8")
    (case / "draft.md").write_text("# D\n\nRevenue was $5.1M.\n", encoding="utf-8")
    (case / "sources" / "s.html").write_text(source, encoding="utf-8")
    (case / "case.toml").write_text('title = "t"\n[sources]\nS1 = { url = "https://example.com/s.html", file = "s.html" }\n' + toml, encoding="utf-8")
    return case


class Loading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def claim(self, **fields):
        body = "\n".join(f'{k} = "{v}"' for k, v in fields.items())
        return "[[claims]]\n" + body + "\n"

    def test_a_claim_whose_line_is_missing_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Profit was", target="5.1", kind="figure"))
        with self.assertRaisesRegex(validate.CorpusError, "no line"):
            validate.load_case(case)

    def test_a_claim_whose_line_is_ambiguous_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="5.1", kind="figure"),
                          note="# N\n\n- Revenue was $5.1M (S1).\n- Revenue rose (S1).\n")
        with self.assertRaisesRegex(validate.CorpusError, "2 lines"):
            validate.load_case(case)

    def test_a_target_missing_from_its_line_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="9.9", kind="figure"))
        with self.assertRaisesRegex(validate.CorpusError, "in its line 0 times"):
            validate.load_case(case)

    def test_an_unknown_field_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="5.1", kind="figure") + 'error.period = "4.0"\n')
        with self.assertRaisesRegex(validate.CorpusError, "unknown field error"):
            validate.load_case(case)

    def test_a_working_without_its_formula_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="5.1", kind="working"))
        with self.assertRaisesRegex(validate.CorpusError, "formula"):
            validate.load_case(case)

    def test_a_cited_key_the_case_doesnt_list_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="5.1", kind="figure"),
                          note="# N\n\n- Revenue was $5.1M (S2).\n")
        with self.assertRaisesRegex(validate.CorpusError, "cites S2"):
            validate.load_case(case)

    def test_a_missing_file_or_field_says_which(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", kind="figure"))
        with self.assertRaisesRegex(validate.CorpusError, "no target"):
            validate.load_case(case)
        (case / "draft.md").unlink()
        with self.assertRaisesRegex(validate.CorpusError, "draft.md"):
            validate.load_case(case)

    def test_a_target_twice_in_its_line_says_so(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="5", kind="figure"),
                          note="# N\n\n- Revenue was $5.5M (S1).\n")
        with self.assertRaisesRegex(validate.CorpusError, "2 times"):
            validate.load_case(case)

    def test_a_restatement_that_is_a_planted_error_is_refused(self):
        case = validate.load_case(write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="$5.1M", kind="figure")
                                             + 'legit.near = "$5.2M"\n'))
        with self.assertRaisesRegex(validate.CorpusError, "same text as a planted error"):
            validate.variants(case)

    def test_two_cases_giving_one_address_are_refused(self):
        write_case(self.root, "")
        (self.root / "c").rename(self.root / "a")
        write_case(self.root, "")
        with self.assertRaisesRegex(validate.CorpusError, "source of a too"):
            validate.load_corpus(self.root)

    def test_an_unknown_kind_is_refused(self):
        case = write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="5.1", kind="guess"))
        with self.assertRaisesRegex(validate.CorpusError, "kind"):
            validate.load_case(case)

    def test_variants_keep_every_other_line_and_name_the_one_changed(self):
        case = validate.load_case(write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="$5.1M", kind="figure")
                                             + 'errors.scale = "$5.1bn"\nlegit.spelled = "$5.1 million"\n'))
        made = {v.name: v for v in validate.variants(case)}
        self.assertEqual(set(made), {"last_digit", "inner_digit", "transpose", "scale", "spelled"})
        self.assertTrue(made["scale"].expect_error)
        self.assertFalse(made["spelled"].expect_error)
        base = case.note.splitlines()
        for variant in made.values():
            lines = variant.text.splitlines()
            self.assertEqual(len(lines), len(base))
            self.assertEqual([i for i, (a, b) in enumerate(zip(base, lines, strict=True)) if a != b], [variant.line_no - 1])

    def test_a_variant_the_same_as_another_is_made_once(self):
        case = validate.load_case(write_case(self.root, self.claim(id="x", file="note", line="Revenue", target="$5.1M", kind="figure")
                                             + 'errors.near = "$5.2M"\n'))
        names = [v.name for v in validate.variants(case)]
        self.assertIn("near", names)
        self.assertNotIn("last_digit", names)


class Corpus(unittest.TestCase):
    """The ground truth itself, checked without the tool: what each clean claim says is what its source says."""

    @classmethod
    def setUpClass(cls):
        cls.cases = validate.load_corpus(validate.CORPUS)

    def test_there_is_a_corpus(self):
        self.assertGreaterEqual(len(self.cases), 5)

    def test_every_clean_figure_is_in_what_it_comes_from(self):
        for case in self.cases:
            sources = " ".join(validate.source_text(case.path / "sources" / f) for _, f in case.sources.values())
            for claim in case.claims:
                if claim.kind != "figure":
                    continue
                against = sources if claim.file == "note" else case.note
                for number in ([claim.support] if claim.support else validate.numbers(claim.target)):
                    with self.subTest(case=case.name, claim=claim.id, number=number):
                        self.assertRegex(against, rf"(?<![\d.,]){re.escape(number)}(?![\d]|[.,]\d)")
                if claim.support:
                    with self.subTest(case=case.name, claim=claim.id, support=claim.support):
                        self.assertTrue(validate.written_in(claim.target, claim.support))

    def test_every_true_figure_planted_in_the_wrong_place_is_in_what_its_line_cites(self):
        """A figure of another period, line or date is one the source really gives: otherwise it's a figure no source
        holds, and belongs with the digit errors."""
        for case in self.cases:
            texts = {key: validate.source_text(case.path / "sources" / f) for key, (_, f) in case.sources.items()}
            for variant in validate.variants(case):
                if variant.name not in ("period", "line", "superseded"):
                    continue
                line = variant.text.splitlines()[variant.line_no - 1]
                cited = validate.KEY.findall(line) or list(texts)  # a table row takes its heading's key
                held = " ".join(texts[k] for k in cited) if variant.claim.file == "note" else case.note + " ".join(texts.values())
                with self.subTest(case=case.name, claim=variant.claim.id, variant=variant.name):
                    self.assertTrue(validate.written_in(variant.value, held), line)

    def test_every_planted_rounding_rounds_a_figure_the_note_gives_but_isnt_written_there(self):
        """A rounding of another line's or period's figure is a figure the note gives more exactly, so only where it
        stands makes it wrong: otherwise it belongs with the digit errors."""
        for case in self.cases:
            given = [Decimal(n.replace(",", "")) for n in validate.numbers(case.note)]
            for variant in validate.variants(case):
                if variant.name not in ("rounded_line", "rounded_period"):
                    continue
                written = validate.numbers(variant.value)[0]
                value = Decimal(written.replace(",", ""))
                with self.subTest(case=case.name, claim=variant.claim.id, variant=variant.name):
                    self.assertNotRegex(case.note, rf"(?<![\d.,]){re.escape(written)}(?![\d]|[.,]\d)")
                    self.assertTrue(any(n != value and n.quantize(value) == value for n in given), written)

    def test_every_clean_quotation_is_word_for_word_in_its_source(self):
        for case in self.cases:
            sources = " ".join(validate.source_text(case.path / "sources" / f) for _, f in case.sources.values())
            for claim in case.claims:
                if claim.kind == "quote":
                    with self.subTest(case=case.name, claim=claim.id):
                        self.assertIn(claim.target, sources)

    def test_every_clean_working_comes_out_to_what_it_says(self):
        for case in self.cases:
            for claim in case.claims:
                if claim.kind != "working":
                    continue
                with self.subTest(case=case.name, claim=claim.id):
                    stated = Decimal(validate.numbers(claim.target)[0].replace(",", ""))
                    value = validate.evaluate(claim.formula)
                    if claim.target.endswith("%"):
                        value *= 100
                    if claim.target.startswith("-"):
                        stated = -stated
                    places = -stated.as_tuple().exponent
                    self.assertEqual(round(value, places), stated)

    def test_every_variant_changes_its_line(self):
        for case in self.cases:
            for variant in validate.variants(case):
                with self.subTest(case=case.name, claim=variant.claim.id, variant=variant.name):
                    self.assertNotEqual(variant.text, case.text(variant.claim.file))

    def test_evaluate_reads_only_arithmetic(self):
        self.assertEqual(validate.evaluate("(3 + 1) / 2 - 1"), Decimal(1))
        with self.assertRaises(ValueError):
            validate.evaluate("__import__('os')")


class Scoring(unittest.TestCase):
    def finding(self, verdict, item=""):
        return validate.Finding("n.md", 7, verdict, item, "numbers", "")

    def test_a_finding_counts_against_the_claim_it_names(self):
        found = [self.finding("fail", "812.4")]
        self.assertEqual(validate.outcome("812.4", "figure", ["812.4", "760.9"], found), "fail")
        self.assertEqual(validate.outcome("760.9", "figure", ["812.4", "760.9"], found), "pass")

    def test_a_finding_that_names_no_claim_counts_against_every_claim_on_its_line(self):
        found = [self.finding("warn", "")]
        self.assertEqual(validate.outcome("760.9", "figure", ["812.4", "760.9"], found), "warn")

    def test_the_worst_verdict_on_a_claim_stands(self):
        found = [self.finding("not judged", "5.1"), self.finding("fail", "5.1"), self.finding("warn", "5.1")]
        self.assertEqual(validate.outcome("5.1", "figure", ["5.1"], found), "fail")

    def test_a_quotation_is_matched_on_its_words(self):
        found = [self.finding("fail", "We chose to spend through the downturn")]
        self.assertEqual(validate.outcome("We chose to spend through the downturn rather than", "quote", ["We chose to spend through the downturn rather than"], found), "fail")

    def test_written_in_reads_a_figure_rounded_and_at_a_thousandfold_scale(self):
        self.assertTrue(validate.written_in("$1,197.3M", "Net revenue | 1,284,617 | 1,197,342"))
        self.assertTrue(validate.written_in("144.2", "Operating income | 168,739 | 144,199"))
        self.assertTrue(validate.written_in("63.1%", "compared with 63.1% a year ago"))
        self.assertFalse(validate.written_in("63.2%", "compared with 63.1% a year ago"))
        self.assertFalse(validate.written_in("119.7", "Net revenue | 1,197,342"))

    def test_written_in_holds_a_percentage_to_percentages(self):
        self.assertFalse(validate.written_in("4.2%", "We employed 4,215 people"))
        self.assertTrue(validate.written_in("4.2%", "food 4.2% in September"))

    def test_every_variant_named_in_the_corpus_is_in_a_class_or_correct(self):
        classed = {name for _, names in validate.CLASSES for name in names}
        for case in validate.load_corpus(validate.CORPUS):
            for variant in validate.variants(case):
                if variant.expect_error:
                    with self.subTest(case=case.name, variant=variant.name):
                        self.assertIn(variant.name, classed)

    def test_tally(self):
        rows = [{"checker": "check", "kind": "figure", "variant": "period", "expect": "error", "outcome": o} for o in ("fail", "warn", "pass")]
        counts = validate.tally(rows)
        self.assertEqual(counts["check"]["figure"]["period"], {"n": 3, "fail": 1, "warn": 1, "not judged": 0, "pass": 1})


class Published(unittest.TestCase):
    """The figures in validation/ are the ones this code and corpus give: anyone can rerun them, and a change to the
    checks that moves a figure fails here until the results are written again with `python tools/validate.py --write`."""

    def test_the_published_results_are_current(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
            fresh = validate.run(validate.CORPUS, Path(work))
        published = json.loads((CODE_ROOT / "validation" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(published, fresh, "run `python tools/validate.py --write` and commit validation/")
        self.assertEqual((CODE_ROOT / "validation" / "RESULTS.md").read_text(encoding="utf-8"), validate.render(fresh))


class Quoted(unittest.TestCase):
    """Every rate in the README's table is what results.json gives, and so is the corpus's size in the one sentence each of
    two pages gives it in. The table is held whole, so it can't leave out a class of error the checks do badly on. The words
    around the table aren't held: when a rate moves, read them again."""

    HEADER = "| What was planted | Notes: `check` | Notes: `figures` | Drafts: `assay` |"

    @classmethod
    def setUpClass(cls):
        cls.results = json.loads((CODE_ROOT / "validation" / "results.json").read_text(encoding="utf-8"))
        cls.readme = (CODE_ROOT / "README.md").read_text(encoding="utf-8")

    def cell(self, checker: str, expect: str, variants: tuple[str, ...] | None) -> str:
        picked = [r for r in self.results["rows"] if r["checker"] == checker and r["expect"] == expect
                  and (variants is None or r["variant"] in variants)]
        if not picked:
            return "–"
        failed, flagged = (sum(r["outcome"] in outcomes for r in picked) for outcomes in (("fail",), ("fail", "warn")))
        return f"{100 * failed / len(picked):.0f}% / {100 * flagged / len(picked):.0f}%"

    def test_the_readmes_table_is_what_the_results_give(self):
        rows = [(label, "error", variants) for label, variants in validate.CLASSES]
        rows.append(("nothing: the claim is right", "correct", None))
        wanted = [f"| {label} | " + " | ".join(self.cell(checker, expect, variants) for checker in ("check", "figures", "assay")) + " |"
                  for label, expect, variants in rows]
        lines = self.readme.splitlines()
        self.assertEqual(lines.count(self.HEADER), 1, "the README has no table under this header")
        start = lines.index(self.HEADER) + 2
        end = next(i for i in range(start, len(lines)) if not lines[i].startswith("|"))
        self.assertEqual(lines[start:end], wanted)

    def test_each_page_gives_the_corpus_its_real_size(self):
        cases, claims = self.results["corpus"]["cases"], self.results["corpus"]["claims"]
        self.assertEqual(cases, 5, "the pages below write the number of cases as a word")
        guide = (CODE_ROOT / "validation" / "README.md").read_text(encoding="utf-8")
        for page, text, words in (("README.md", self.readme, f"{claims} labelled claims in five fictional cases"),
                                  ("validation/README.md", guide, f"five cases with {claims} labelled claims")):
            with self.subTest(page):
                self.assertTrue(words in text, f"{page} doesn't say {words!r}")


if __name__ == "__main__":
    unittest.main()
