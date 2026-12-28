"""An unsupported claim is found however its percentage is written, and the words found are always the draft's own."""
import re
import time
import unittest
from unittest import mock

from support import CODE_ROOT  # noqa: F401  (set up before the assay is imported)

from assay import claims

DENY = [r"\bnot\b", r"\bno\b"]
WRITTEN = ("35%", "35 %", "35 percent", "35-percent", "35 per cent", "35-per-cent", "35 pct", "35-pct", "35 Percent",
           "35percent", "35 per-cent", "35pct", "35+ percent", "35+%")
PATTERNS = (r"\b35%", r"35 %", r"\b35\s*%", r"35[%]", r"\b35 percent\b", r"35-percent", r"35 per cent", r"35 pct\b", r"\d+ percent",
            r"35-pct", r"35-per-cent", r"35 per-cent", r"35percent", r"35-per cent", r"35pct")
# The same with a plus sign let in, which "35+ percent" has.
PLUS = tuple(pattern.replace("35", r"35\+?").replace(r"\d+", r"\d+\+?") for pattern in PATTERNS)


class PercentHoweverWritten(unittest.TestCase):
    def test_every_way_to_write_it_is_every_other(self):
        for pattern in PLUS:
            for written in WRITTEN:
                with self.subTest(pattern, written=written):
                    line = f"Raised uptime by {written} on the test rig."
                    found = claims.explain(line, [], [pattern], DENY)
                    self.assertTrue(found["blocked"])
                    self.assertEqual([line[hit["start"]:hit["end"]] for hit in found["hits"]], [written])
                    errors, denied = claims.unsupported(line, [pattern], DENY, "Draft")
                    self.assertEqual((len(errors), denied), (1, []))

    def test_a_denial_of_it_still_denies_in_the_drafts_own_words(self):
        for pattern in PLUS:
            for written in WRITTEN:
                with self.subTest(pattern, written=written):
                    line = f"I have not raised uptime {written} or more."
                    self.assertEqual(claims.unsupported(line, [pattern], DENY, "Draft"), ([], [written]))
                    self.assertFalse(claims.explain(line, [], [pattern], DENY)["blocked"])

    def test_a_mention_is_the_drafts_words_and_their_place(self):
        text = "Cut cost 12 pct, then raised uptime by 35-percent on two rigs and 35% on a third."
        found = claims.mentions(re.compile(r"uptime by 35% on \w+|\b35%"), text)
        self.assertEqual([found_.group() for found_ in found], ["uptime by 35-percent on two", "35%"])
        for each in found:
            self.assertEqual(text[each.start():each.end()], each.group(0))
            self.assertEqual(each.span(), (each.start(), each.end()))
        self.assertEqual([m.group() for m in claims.mentions(r"PERCENT", "Up 5% and 6 percent")], ["%", "percent"])

    def test_what_a_pattern_finds_as_written_is_found_first_and_once(self):
        for pattern, text in ((r"uptime|35%", "uptime 35% uptime"), (r"35 ?(?:%|percent)", "35 percent, 35%"), (r"35% on|35 percent", "35% on it"), (r"", "a 5%"), (r"x*", "x 5%")):
            with self.subTest(pattern):
                self.assertEqual([m.span() for m in claims.mentions(pattern, text)], [m.span() for m in re.finditer(pattern, text, re.I)])

    def test_what_an_exception_lets_by_stays_let_by_however_its_written(self):
        """Whatever a plain search leaves out because of an exception isn't found by respelling it. The list crosses each
        way to make an exception for 12% with each way to write 12%."""
        ends = (r"(?:%|percent)", r"(?:%|per ?cent|pct)", r"\W?(?:%|percent)")
        before = (r"(?!12\b)", r"(?!12%)", r"(?!12\W)", r"(?!12)", r"(?!(?:12|15)\b)", r"(?!12 ?(?:%|per))", r"(?!12(?:%| percent|-percent))")
        patterns = [rf"by {refused}\d+{gap}{end}" for refused in before for gap in ("", r"\s?", r"\s*") for end in ends]
        patterns += [r"\b(?!12\b)\d+\s*(?:%|percent) on", r"(?<!12)% on", r"(?<!\b12)(?:%| percent) on", r"(?<! 12)\s?(?:%|percent) on", r"by \d+(?<!12)\s?(?:%|percent)",
                     r"uptime(?! by 12%).{0,20}%", r"by 12[^%]*it", r"by 12[^]%]*it(?:%|)", r"by \d+[^ ]*%? on", r"by \d+[^a-z]*%? on it%?", r"by 12\b(?!%).*it", r"by 12\b(?! ?per)\D*it",
                     r"(?x) by [ ] (?!12\b) \d+ \s? (?:%|percent)", r"(?:by )(?<!\d)(?!12\b)\d+ ?%"]
        for pattern in patterns:
            for written in ("12%", "12 %", "12 percent", "12-percent", "12percent", "12 per cent", "12 pct"):
                text = f"Raised uptime by {written} on it."
                with self.subTest(pattern, written=written):
                    self.assertEqual([m.span() for m in claims.mentions(pattern, text)], [m.span() for m in re.finditer(pattern, text, re.I)])

    def test_a_character_that_mustnt_stand_beside_it_is_no_such_exception(self):
        for pattern in (r"(?<!\d)35%", r"(?<![\d.])35 ?%", r"(?<!\d)\d\d%(?!\w)", r"by [^.]{0,20}35%", r"\(?by 35%(?![\w%])"):
            for written in WRITTEN[:9]:
                with self.subTest(pattern, written=written):
                    self.assertEqual(len(claims.mentions(pattern, f"Raised uptime by {written} on it.")), 1)
        self.assertEqual(claims.mentions(r"(?<!\d)35%", "Raised uptime by 135 percent."), [])

    def test_a_bracket_that_refuses_the_sign_is_read_at_once(self):
        # Respelled, each "35%" would start a search over all that follows: 20 seconds for 20,000 characters.
        with mock.patch.object(claims, "_found_written") as respelled:
            self.assertEqual(claims.mentions(r"\d+[^%]*uptime", "35% " * 5000), [])
        respelled.assert_not_called()

    def test_a_percentage_over_a_line_break_is_found(self):
        self.assertEqual([m.group() for m in claims.mentions(r"by 35%", "Up by 35\npercent on it.")], ["by 35\npercent"])
        self.assertEqual(claims.mentions(r"35%", "Ran 35\n\npercent of it."), [])

    def test_one_claim_is_said_once(self):
        text = "Cut 5 percent of cost, then 12% more uptime."
        for pattern in (r"\d+% .*uptime|\d+% more uptime", r"\d+%[^.]*uptime"):
            found = claims.mentions(pattern, text)
            with self.subTest(pattern):
                self.assertEqual([m.group() for m in found], ["12% more uptime"])
                self.assertEqual(len(claims.explain(text, [], [pattern], DENY)["hits"]), 1)

    def test_a_number_that_mustnt_be_a_percentage_isnt_found_in_one(self):
        # The pattern names 12 of something, never 12%. Read as "12 percent" it would match for what isn't there.
        for text in ("Cut cost 12% on it.", "Cut cost 12 percent on it."):
            with self.subTest(text):
                self.assertEqual(claims.mentions(r"\b12\b(?!\s?(?:%|per))", text), [])
        self.assertEqual([m.group() for m in claims.mentions(r"\b12\b(?!%)", "Cut cost 12% on it.")], [])

    def test_a_match_that_stops_before_the_next_percentage_keeps_to_the_text(self):
        for text in ("Up 35 pct on 12%.", "Up 35% on 12 percent.", "Up 35-percent on 12-pct."):
            for pattern in (r"35% on 12", r"35 percent on 12 ?", r"35 percent on 12\b"):
                with self.subTest(text, pattern=pattern):
                    [found] = claims.mentions(pattern, text)
                    self.assertTrue(text[3:-1].startswith(found.group().rstrip()))
                    self.assertTrue(found.group().rstrip().endswith("on 12"))
        self.assertEqual(claims.mentions(r"\b12 (?!percent)", "Up 12% on it."), [])

    def test_words_that_only_look_like_it_are_left_alone(self):
        for text in ("Raised it 35 percentage points.", "Held 35 percentile.", "Set 35%20 in the address.", "Paid 35 per center."):
            with self.subTest(text):
                self.assertEqual(claims.mentions(r"35 percent\b|35%(?!\d)|35 per cent\b", text), [])

    def test_a_confidential_figure_is_found_as_well(self):
        self.assertEqual([hit["kind"] for hit in claims.explain("A margin of 35 percent.", [r"margin of 35%"], [], DENY)["hits"]], ["never"])

    def test_a_long_line_is_read_in_linear_time(self):
        for piece in ("35 percent of ", "5% ", "% ", "a ", "per cent ", " ", "35 ", "35%", "- "):
            for pattern in (r"\b35%", r"[a-z ]{0,20}%", r"35 percent of \d+", r"\b35(?!%)"):
                with self.subTest(piece, pattern=pattern):
                    def took(size: int, piece: str = piece, pattern: str = pattern) -> float:
                        text, runs = "35" + piece * size, 1
                        while True:
                            start = time.process_time()
                            for _ in range(runs):
                                claims.mentions(pattern, text)
                            seconds = time.process_time() - start
                            if seconds >= 0.05:
                                return seconds / runs
                            runs *= 4
                    # Four times the text takes four times as long, and sixteen if it's read quadratically.
                    self.assertTrue(any(took(3200) < 9 * took(800) for _ in range(5)))


if __name__ == "__main__":
    unittest.main()
