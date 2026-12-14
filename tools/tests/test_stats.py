"""Tests for `stats`: each reported test statistic recomputed to its p-value, and each mean held to what whole-number
answers can give (GRIM). Every result here is made up; the reference values are textbook critical values."""
import shutil
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, run_cli

from drillcore import identity, stats, workspace


class Distributions(unittest.TestCase):
    """The p-values against textbook critical values, each the point where a two-tailed test reaches .05 or .01."""

    def test_critical_values_give_the_level_they_are_tabled_for(self):
        for kind, dfs, value, p in [("t", (10,), 2.228, .05), ("t", (20,), 2.086, .05), ("t", (5,), 4.032, .01),
                                    ("t", (1,), 12.706, .05), ("t", (1000,), 1.962, .05),
                                    ("F", (1, 20), 4.351, .05), ("F", (2, 57), 3.159, .05), ("F", (5, 10), 5.636, .01),
                                    ("chi2", (1,), 3.841, .05), ("chi2", (2,), 5.991, .05), ("chi2", (10,), 23.209, .01),
                                    ("z", (), 1.960, .05), ("z", (), 2.576, .01), ("r", (28,), .361, .05), ("r", (8,), .765, .01)]:
            with self.subTest(kind=kind, dfs=dfs, value=value):
                self.assertAlmostEqual(stats.p_value(kind, dfs, value), p, delta=p * 0.01)

    def test_extremes(self):
        self.assertEqual(stats.p_value("t", (10,), 0.0), 1.0)
        self.assertAlmostEqual(stats.p_value("z", (), -1.96), .05, places=3)
        self.assertLess(stats.p_value("t", (30,), 40.0), 1e-20)
        self.assertEqual(stats.p_value("r", (10,), 1.0), 0.0)
        self.assertLess(stats.p_value("chi2", (3,), 500.0), 1e-50)
        self.assertAlmostEqual(stats.p_value("F", (3, 30), 0.0), 1.0)


class Reading(unittest.TestCase):
    def found(self, text: str) -> list[tuple[str, str]]:
        return [(r.verdict, r.item) for r in stats.judge_text("draft.md", text)]

    def test_consistent_results_of_each_kind_pass(self):
        text = ("The groups differed, t(28) = 2.10, p = .045. Condition mattered, F(2, 57) = 3.41, p < .05. "
                "Choice was related, χ2(1, N = 90) = 4.20, p = .040. Scores correlated, r(48) = .32, p = .023. "
                "The effect held, z = 1.96, p = .050. A null, t(40) = 0.52, p = .61, and another, F(1, 40) = 1.10, p > .05.")
        self.assertEqual({verdict for verdict, _ in self.found(text)}, {stats.PASS})
        self.assertEqual(len(self.found(text)), 7)

    def test_the_ways_a_result_is_written(self):
        for written in ["t(28)=2.10, p=0.045", "t (28) = 2.10, p = .045", "t(28) = −2.10, p = .045", "*t*(28) = 2.10, *p* = .045",
                        "t(28) = 2.10, d = 0.79, p = .045", "chi2(1) = 4.20, p = .04", "χ²(1) = 4.20, p = .04",
                        "X2(1, N = 90) = 4.20, p = .04", "F(1,20) = 4.40, p = .049", "t(27.4) = 2.10, p = .045",
                        "t(28) = 2.10, p ≤ .05", "r = .32, n = 50, p = .023"]:
            with self.subTest(written=written):
                self.assertEqual(self.found(f"Result: {written}."), [(stats.PASS, written)])

    def test_a_p_value_the_statistic_doesnt_give_fails(self):
        found = stats.judge_text("draft.md", "The groups differed, t(28) = 2.10, p = .02.")
        self.assertEqual([(r.verdict, r.check) for r in found], [(stats.FAIL, "p-value")])
        self.assertIn("p = .045", found[0].detail)

    def test_a_result_that_flips_significance_says_so(self):
        found = stats.judge_text("draft.md", "It was significant, t(28) = 1.80, p < .05.")
        self.assertEqual([r.verdict for r in found], [stats.FAIL])
        self.assertIn("significant at .05 as reported, and not as recomputed", found[0].detail)
        found = stats.judge_text("draft.md", "It was not significant, F(1, 20) = 9.10, p = .21.")
        self.assertIn("not significant at .05 as reported, and significant as recomputed", found[0].detail)

    def test_rounding_of_the_statistic_and_of_p_are_both_allowed(self):
        # t(28) = 2.05 gives p = .0498; t written as 2.0 could be anything from 1.95 to 2.05.
        self.assertEqual(self.found("t(28) = 2.0, p = .05."), [(stats.PASS, "t(28) = 2.0, p = .05")])
        self.assertEqual(self.found("t(28) = 2.10, p = .04."), [(stats.PASS, "t(28) = 2.10, p = .04")])
        self.assertEqual(self.found("t(28) = 2.10, p = .03."), [(stats.FAIL, "t(28) = 2.10, p = .03")])

    def test_a_one_tailed_result_is_halved_when_the_sentence_says_so_and_warned_when_it_doesnt(self):
        self.assertEqual(self.found("A one-tailed test gave t(28) = 1.80, p = .041."), [(stats.PASS, "t(28) = 1.80, p = .041")])
        found = stats.judge_text("draft.md", "It gave t(28) = 1.80, p = .041.")
        self.assertEqual([r.verdict for r in found], [stats.WARN])
        self.assertIn("one-tailed", found[0].detail)

    def test_p_written_as_zero_means_below_the_last_place(self):
        self.assertEqual(self.found("t(28) = 6.10, p = .000."), [(stats.PASS, "t(28) = 6.10, p = .000")])
        self.assertEqual(self.found("t(28) = 2.10, p = .000."), [(stats.FAIL, "t(28) = 2.10, p = .000")])

    def test_impossible_values_fail(self):
        self.assertEqual(self.found("r(20) = 1.30, p = .01."), [(stats.FAIL, "r(20) = 1.30, p = .01")])
        self.assertEqual(self.found("F(2, 30) = -1.0, p = .5."), [(stats.FAIL, "F(2, 30) = -1.0, p = .5")])
        self.assertEqual(self.found("t(20) = 2.1, p = 1.4."), [(stats.FAIL, "t(20) = 2.1, p = 1.4")])

    def test_a_statistic_with_no_p_and_text_that_only_looks_like_one_arent_judged(self):
        self.assertEqual(self.found("The model gave t(28) = 2.10. Page p = 4. Revenue (2025) = 3.1, p. 7."), [])
        self.assertEqual(self.found("Use `t(28) = 2.10, p = .02` in code."), [])


class Grim(unittest.TestCase):
    def found(self, text: str) -> list[tuple[str, str]]:
        return [(r.verdict, r.item) for r in stats.judge_text("draft.md", text) if r.check == "GRIM" and r.verdict != stats.PASS]

    def test_a_mean_no_whole_number_total_gives_warns(self):
        # 25 answers: totals give means in steps of .04, so 3.48 (87/25) is possible and 3.49 isn't.
        self.assertEqual(self.found("Ratings (M = 3.48, SD = 1.1, N = 25) were high."), [])
        found = stats.judge_text("draft.md", "Ratings (M = 3.49, SD = 1.1, N = 25) were high.")
        self.assertEqual([(r.verdict, r.check) for r in found], [(stats.WARN, "GRIM")])
        self.assertIn("3.48 or 3.52", found[0].detail)

    def test_ways_a_mean_and_its_n_are_written(self):
        self.assertEqual(self.found("Mean age was 21.38 years (n = 30)."), [(stats.WARN, "21.38, n = 30")])
        self.assertEqual(self.found("M = 2.51, n = 17"), [(stats.WARN, "2.51, n = 17")])
        self.assertEqual(self.found("(N = 17, M = 2.53)"), [])

    def test_too_many_answers_to_test_and_a_mean_with_one_place_arent_judged_wrongly(self):
        # With 150 answers, two places can always be reached.
        self.assertEqual(self.found("M = 3.49, N = 150"), [])
        self.assertEqual(self.found("M = 3.5, N = 7"), [(stats.WARN, "3.5, n = 7")])
        self.assertEqual(self.found("M = 3.4, N = 5"), [])


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "ws"
        shutil.copytree(CODE_ROOT / "example", self.root, ignore=shutil.ignore_patterns("data"))
        shutil.rmtree(self.root / "drafts")
        (self.root / "drafts").mkdir()

    def run_here(self, *argv: str) -> tuple[str, str, int]:
        with mock.patch.dict(workspace.os.environ, {identity.HOME_VARIABLE: str(self.root)}):
            return run_cli(*argv)

    def test_the_drafts_and_notes_are_read_and_a_failure_exits_1(self):
        (self.root / "drafts" / "paper.md").write_text("# Results\n\nThe groups differed, t(28) = 2.10, p = .02.\n", encoding="utf-8")
        (self.root / "research" / "02_trial.md").write_text("# Trial\n\n- Effect: t(28) = 2.10, p = .045 (S1).\n", encoding="utf-8")
        out, _, code = self.run_here("stats")
        self.assertEqual(code, 1)
        self.assertIn("FAIL p-value drafts/paper.md:3", out)
        self.assertIn("1 failed, 0 warned, 1 passed", out)
        report = (self.root / "data" / "stats.csv").read_text(encoding="utf-8")
        self.assertIn("research/02_trial.md,3,p-value,pass", report)

    def test_a_draft_named_alone_and_nothing_to_read(self):
        (self.root / "drafts" / "paper.md").write_text("t(28) = 2.10, p = .045.\n", encoding="utf-8")
        (self.root / "drafts" / "other.md").write_text("t(28) = 2.10, p = .02.\n", encoding="utf-8")
        out, _, code = self.run_here("stats", "paper.md")
        self.assertEqual(code, 0)
        self.assertNotIn("other.md", out)
        (self.root / "drafts" / "paper.md").write_text("No statistics here.\n", encoding="utf-8")
        out, _, code = self.run_here("stats", "paper.md")
        self.assertIn("No reported statistics or means were found", out)
        out, err, code = self.run_here("stats", "missing.md")
        self.assertEqual(code, 1)
        self.assertIn("No such draft", err)


if __name__ == "__main__":
    unittest.main()


class FoundInReview(unittest.TestCase):
    """What adversarial review and QA found."""

    def found(self, text: str) -> list[tuple[str, str]]:
        return [(r.verdict, r.item) for r in stats.judge_text("draft.md", text)]

    def test_an_n_that_isnt_a_number_is_passed_over_not_a_crash(self):
        for text in ["r = .30, N = ~50, p = .03.", "r = .30, n = fifty, p = .03.", "r = .30, n = N/A, p = .03."]:
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [])

    def test_a_result_wrapped_across_lines_of_one_paragraph_is_read(self):
        found = stats.judge_text("draft.md", "Intro.\n\nThe groups differed, t(28) = 2.10, p =\n.01, as a\none-tailed test.\n")
        self.assertEqual([(r.line, r.verdict) for r in found], [(3, stats.FAIL)])
        found = stats.judge_text("draft.md", "We found t(28) = 1.80, p = .041, as a\none-tailed test.\n")
        self.assertEqual([r.verdict for r in found], [stats.PASS])
        # Two rows of a table are no paragraph.
        self.assertEqual(self.found("| t(28) = 2.10 |\n| p = .02 |\n"), [])

    def test_a_p_goes_with_the_nearest_statistic_before_it_in_its_sentence(self):
        self.assertEqual(self.found("Here z = 1.00 and z = 2.50, p = .01."), [(stats.PASS, "z = 2.50, p = .01")])
        self.assertEqual(self.found("r = .45, n = 60, and r = .12, n = 60, p = .36."), [(stats.PASS, "r = .12, n = 60, p = .36")])
        self.assertEqual(self.found("We saw z = 1.20 in study 1. In study 2, p = .03."), [])

    def test_more_layouts(self):
        for written, verdict in [("t(28) = 2.10 (p = .45)", stats.FAIL), ("t(28) = 2.10; p = .45", stats.FAIL),
                                 ("t(28) = 2.10, P = .45", stats.FAIL), ("χ2(1, n = 90) = 4.20, p = .04", stats.PASS),
                                 ("F(1, 1,024) = 4.00, p = .046", stats.PASS),
                                 ("t(28) = 2.10, d = 0.79 (95% CI [0.05, 1.50]), p = .045", stats.PASS),
                                 ("z = 5.60, p = 2.1 × 10^-8", stats.PASS), ("t(4000) = 6.1, p = 1.2e-9", stats.PASS),
                                 ("z = 5.60, p = 2.1e-3", stats.FAIL)]:
            with self.subTest(written=written):
                self.assertEqual([r.verdict for r in stats.judge_text("d.md", f"Result: {written}.")], [verdict])

    def test_a_corrected_p_an_effect_size_z_and_a_bare_z_arent_judged(self):
        for text in ["t(28) = 2.10, Bonferroni-corrected p = .14.", "t(28) = 2.10, Holm-adjusted p = .09.",
                     "Fisher's z = 0.31, 95% CI [0.20, 0.42], p < .001.", "We set z = 3 and p = .5 in the simulation."]:
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [])

    def test_a_denied_one_tailed_test_isnt_one(self):
        found = stats.judge_text("d.md", "The test was two-tailed, not one-tailed: t(28) = 2.10, p = .023.")
        self.assertEqual([r.verdict for r in found], [stats.WARN])
        found = stats.judge_text("d.md", "The hypothesis was not directional, t(28) = 2.10, p = .023.")
        self.assertEqual([r.verdict for r in found], [stats.WARN])

    def test_p_written_as_a_bare_zero_is_below_the_third_place(self):
        self.assertEqual(self.found("t(28) = 0.70, p = 0."), [(stats.FAIL, "t(28) = 0.70, p = 0")])
        self.assertEqual(self.found("t(28) = 9.70, p = 0."), [(stats.PASS, "t(28) = 9.70, p = 0")])

    def test_hidden_text_and_code_arent_read(self):
        for text in ["<!-- t(28) = 2.10, p = .45 -->", "``t(28) = 2.10, p = .45``", "```\nt(28) = 2.10, p = .45\n~~~\n```"]:
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [])

    def test_r_with_too_small_a_sample_and_extreme_values(self):
        found = stats.judge_text("d.md", "r = .30, n = 1, p = .03.")
        self.assertEqual([r.verdict for r in found], [stats.FAIL])
        self.assertIn("degrees of freedom must be above 0", found[0].detail)
        self.assertEqual([r.verdict for r in stats.judge_text("d.md", "r = 1.00, n = 2, p = .5.")], [stats.FAIL])
        self.assertAlmostEqual(stats.p_value("t", (1e15,), 1.96), .05, places=3)
        self.assertAlmostEqual(stats.p_value("F", (2, 1e15), 2.996), .05, places=3)
        self.assertEqual([r.verdict for r in stats.judge_text("d.md", "t(28) = " + "9" * 400 + ".1, p = .04.")], [stats.FAIL])
        self.assertEqual(self.found("M = " + "9" * 400 + ".5, n = 3"), [])

    def test_the_rounding_range_says_below_when_its_low_end_is(self):
        found = stats.judge_text("d.md", "r = 1.00, n = 3, p = .5.")
        self.assertIn("from p < .001", found[0].detail)

    def test_grim_takes_the_n_of_the_mean_s_own_group(self):
        g = [(r.verdict, r.item) for r in stats.judge_text(
            "d.md", "Controls (n = 20; M = 3.45, SD = 1.10) and treated (n = 25; M = 3.48, SD = 0.9).") if r.check == "GRIM" and r.verdict != stats.PASS]
        self.assertEqual(g, [])
        g = [(r.verdict, r.item) for r in stats.judge_text(
            "d.md", "M = 3.48 for controls (n = 25) and M = 3.45 for the treated group (n = 40).") if r.check == "GRIM" and r.verdict != stats.PASS]
        self.assertEqual(g, [])
