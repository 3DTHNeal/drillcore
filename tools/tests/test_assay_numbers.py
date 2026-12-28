"""The assay's number check gives its verdict as data as well as sentences, and takes a policy for how closely the
evidence must state a figure. With the default policy nothing about a verdict may change: the first tests here hold the
new code to the check as it was, line for line."""
import dataclasses
import functools
import re
import time
import unittest
from decimal import Decimal

from support import CODE_ROOT

from assay import numbers
from assay import text as assay_text
from assay.findings import Finding
from assay.numbers import EXACT, MEASURED, NUMERIC_MULTIPLE, Policy

# The example workspace's notes, as the evidence a draft is held to.
SOURCES = "\n".join(path.read_text(encoding="utf-8") for path in sorted((CODE_ROOT / "example" / "research").glob("*.md")))

# Lines that sit where the patterns meet: a percentage beside a currency sign, a scale word after a gap, digits that
# aren't a number, and each kind of multiple.
EDGES = [
    "Revenue of $440.1M, up 3.7% on 1,757 staff; costs doubled to twelve million, an 8x rise.",
    "$5%3m and 3 5% million and $ 50% 3M", "1,,2 and 1,2,3 and .83 seconds and 4.0", "$3 MM, $3 mil, 30m, 300 K, 5 mil",
    "up 2.5 percentage points, 40 pct, 12 per cent, 7pp", "3-fold, 3 times faster, 2.5× and 10x", "cut in half, by a third",
    "five million users and $1.5 million and hundreds of tests", "", "no numbers here", "100%", "%", "$", "x",
]


def corpus() -> list[str]:
    """Every line of the example workspace and the guide, and the edge cases above."""
    lines = list(EDGES)
    for folder in ("example", "docs"):
        for path in sorted((CODE_ROOT / folder).rglob("*")):
            if path.suffix in (".md", ".txt", ".toml") and path.is_file():
                lines += path.read_text(encoding="utf-8").splitlines()
    return list(dict.fromkeys(lines))


@functools.lru_cache(maxsize=4)
def known_as_it_was(known: str) -> tuple[set[str], set[str], set[str], set[str], set[str]]:
    """What the check read from the known text, each part by the call it made. Kept apart only so that judging a
    thousand lines against one text reads that text once."""
    return (numbers._percents(known), numbers._numbers(known), numbers._spelled(known),
            {numbers.multiple_value(m.group(0)) for m in numbers.word_multiples(known)},
            {f"{numbers.value(m.group(1))}x" for m in NUMERIC_MULTIPLE.finditer(known)})


def errors_as_they_were(label: str, body: str, known: str, where: str) -> list[str]:
    """`numbers.number_errors` as it stood before findings and policies, kept here to compare the new one with. Since
    assay 1.5 a multiple in words with a number in it ("tenfold") is that multiple in digits ("10x"), and a count of
    figures ("the seven figures accepted") is no multiple, so a multiple written either way is held to both; the rest
    is as it was. Since 1.11 "2/3" and its like are read by what they say, which `unchanged` leaves out."""
    known_percents, known_numbers, known_spelled, known_phrases, known_times = known_as_it_was(known)
    errors = []
    invented_pct = sorted(numbers._percents(body) - known_percents)
    if invented_pct:
        errors.append(f"{label} has percentages {where}: {', '.join(p + '%' for p in invented_pct)}")
    invented = sorted(numbers._numbers(body) - known_numbers)
    if invented:
        errors.append(f"{label} has numbers {where}: {', '.join(invented)}")
    words = sorted(numbers._spelled(body) - known_spelled)
    if words:
        errors.append(f"{label} spells out numbers {where}: {', '.join(words)}. Write numbers as digits, as measured.")
    multiples = sorted(({numbers.multiple_value(m.group(0)) for m in numbers.word_multiples(body)}
                        | {f"{numbers.value(m.group(1))}x" for m in NUMERIC_MULTIPLE.finditer(body)}) - (known_phrases | known_times))
    if multiples:
        errors.append(f"{label} claims a multiple {where}: {', '.join(multiples)}. Give the measured number instead.")
    return errors


class ReadsEachNumberOnce(unittest.TestCase):
    def test_the_reader_finds_what_the_views_find(self):
        lines = corpus()
        self.assertGreater(len(lines), 300)
        for line in lines:
            read = numbers.quantities(line)
            with self.subTest(line=line[:80]):
                self.assertEqual({q.value for q in read if q.kind == "number"}, numbers.numbers(line))
                self.assertEqual({q.value for q in read if q.kind == "percent"}, numbers.percents(line))
                self.assertEqual({q.value for q in read if q.kind == "spelled"}, numbers.spelled(line))
                self.assertEqual({q.value for q in read if q.kind == "multiple"}, numbers.multiples(line))

    def test_each_one_knows_its_place(self):
        for line in corpus():
            for q in numbers.quantities(line):
                with self.subTest(line=line[:80], found=q.text):
                    self.assertEqual(line[q.start:q.end], q.text)
                    self.assertTrue(q.text.strip())
                    if q.kind == "spelled":
                        self.assertEqual(q.text.lower(), q.value)
                    elif q.kind in ("number", "percent"):
                        self.assertRegex(q.text, r"\d")

    def test_a_line_read_in_full(self):
        read = numbers.quantities(EDGES[0])
        self.assertEqual([(q.kind, q.value, q.text) for q in read], [
            ("number", "440100000", "$440.1M"), ("percent", "3.7", "3.7%"), ("number", "1757", "1,757"),
            ("multiple", "doubled", "doubled"), ("spelled", "twelve", "twelve"), ("spelled", "million", "million"),
            ("number", "8", "8"), ("multiple", "8x", "8x")])
        amounts = {q.text: (q.amount, q.exponent, q.figures) for q in read if q.amount is not None}
        self.assertEqual(amounts["$440.1M"], (Decimal("440100000"), 5, 4))  # Written to the hundred thousand, in four digits.
        self.assertEqual(amounts["3.7%"], (Decimal("3.7"), -1, 2))
        self.assertEqual(amounts["1,757"], (Decimal("1757"), 0, 4))
        self.assertEqual(numbers._amount("0.55", "B"), (Decimal("550000000"), 7, 2))

    def test_digits_that_arent_a_number_are_kept_as_written(self):
        odd = [q for q in numbers.quantities("part 1,,2") if q.kind == "number"]
        self.assertEqual([(q.value, q.amount) for q in odd], [("12", Decimal("12"))])
        self.assertEqual(numbers._amount("1.2.3"), (None, 0, 0))


def unchanged(line: str) -> bool:
    """Whether a line's verdict should be as it was. The deliberate changes since are a number with a scale letter after
    a space, as in 300 K, which `SpacedScale` tests on its own, and a figure `Policy.forms` reads, which `FormsReadPast`
    does. Any line may be the evidence: it holds for the others what it did."""
    return not numbers.spaced_forms(line) and not any(q.also for q in numbers.quantities(line))


class TheSameVerdictAsBefore(unittest.TestCase):
    def test_every_line_gets_the_sentences_it_got(self):
        lines = [line for line in corpus() if unchanged(line)]
        held = numbers.evidence(SOURCES)
        for line in lines:
            with self.subTest(line=line[:80]):
                was = errors_as_they_were("Draft", line, SOURCES, "not in the fact bank")
                self.assertEqual(numbers.number_errors("Draft", line, SOURCES, "not in the fact bank"), was)
                self.assertEqual(numbers.number_errors("Draft", line, held, "not in the fact bank"), was)

    def test_and_against_other_evidence_too(self):
        lines = [line for line in corpus() if unchanged(line)]
        for body, known in zip(lines, lines[1:] + lines[:1], strict=True):
            with self.subTest(body=body[:60], known=known[:60]):
                self.assertEqual(numbers.number_errors("Draft", body, known, "there"), errors_as_they_were("Draft", body, known, "there"))
        whole = "\n".join(lines)
        for body in filter(unchanged, EDGES):
            with self.subTest(body=body):
                self.assertEqual(numbers.number_errors("Draft", body, whole, "there"), errors_as_they_were("Draft", body, whole, "there"))

    def test_the_default_is_exact(self):
        known = "Raised 3 rounds."
        self.assertEqual(numbers.number_findings("Raised $3M.", known), numbers.number_findings("Raised $3M.", known, EXACT))
        self.assertEqual([f.value for f in numbers.number_findings("Raised $3M.", known)], ["3000000"])
        self.assertEqual(numbers.number_errors("Draft", "Raised $3M.", known, "not in the sources"),
                         ["Draft has numbers not in the sources: 3000000"])


class FindingsAreData(unittest.TestCase):
    KNOWN = "Cut build time from 42 s to 9 s with Bazel"

    def test_each_finding_says_what_it_is_and_where(self):
        body = "Cut build time by 79%, a 4.7x gain across 212K tests, from 42 s."
        found = numbers.number_findings(body, self.KNOWN)
        self.assertTrue(all(isinstance(f, Finding) and f.check == "numbers" for f in found))
        self.assertEqual([(f.kind, f.value, f.text) for f in found],
                         [("percent", "79", "79%"), ("number", "4.7", "4.7"), ("multiple", "4.7x", "4.7x"), ("number", "212000", "212K")])
        for f in found:
            self.assertEqual(body[f.start:f.end], f.text)

    def test_the_same_number_twice_is_two_findings_and_one_mention_in_the_sentence(self):
        body = "Shipped 83 builds, then 83 more."
        self.assertEqual(len(numbers.number_findings(body, self.KNOWN)), 2)
        self.assertEqual(numbers.number_errors("Draft", body, self.KNOWN, "not in the sources"), ["Draft has numbers not in the sources: 83"])

    def test_nothing_found_is_an_empty_list(self):
        self.assertEqual(numbers.number_findings("From 42 s to 9 s.", self.KNOWN), [])
        self.assertEqual(numbers.number_findings("", self.KNOWN), [])


class SpacedScale(unittest.TestCase):
    """212 K could be a temperature or $212,000. It's read as 212, as it always was, but 212 alone no longer supports it."""

    def flagged(self, body: str, known: str, policy: Policy = EXACT) -> list[tuple[str, str]]:
        return [(f.value, f.text) for f in numbers.number_findings(body, known, policy)]

    def test_a_bare_number_in_the_evidence_doesnt_support_it(self):
        self.assertEqual(self.flagged("Paid 212 K a year.", "Ran 212 tests."), [("212 K", "212 K")])
        self.assertEqual(self.flagged("Paid 212 k a year.", "Ran 212 tests."), [("212 K", "212 k")])
        self.assertEqual(numbers.number_errors("Draft", "Paid 212 K.", "Ran 212 tests.", "not in the sources"),
                         ["Draft has numbers not in the sources: 212 K"])

    def test_the_same_writing_or_the_figure_at_that_scale_does(self):
        for known in ("Cooled to 300 K.", "Cooled to 300 k.", "Paid $300K.", "Paid 300,000.", "Paid $300 thousand."):
            with self.subTest(known):
                self.assertEqual(self.flagged("Cooled to 300 K.", known), [])
                self.assertEqual(self.flagged("Cooled to 300 K.", known, MEASURED), [])

    def test_the_letter_must_be_the_same(self):
        self.assertEqual(self.flagged("Paid 300 M.", "Cooled to 300 K."), [("300 M", "300 M")])

    def test_a_scale_against_the_digits_or_after_a_currency_sign_is_read_as_before(self):
        self.assertEqual(self.flagged("Ran 212K tests, paid $212 K.", "Ran 212 tests."), [("212000", "212K"), ("212000", "$212 K")])

    def test_a_table_in_thousands_holds_it_under_the_measured_policy(self):
        self.assertEqual(self.flagged("Paid 212 K.", "In thousands of dollars.\nSalaries | 212", MEASURED), [])
        self.assertEqual(self.flagged("Paid 212 K.", "Ran 212 tests.", MEASURED), [])  # The same shift of scale.
        self.assertEqual(self.flagged("Paid 213 K.", "Ran 212 tests.", MEASURED), [("213 K", "213 K")])

    def test_the_evidence_records_how_it_was_written(self):
        self.assertEqual(numbers.evidence("Cooled to 300 K, then 4 k and 12%.").spaced, frozenset({"300 K", "4 K"}))
        self.assertEqual(numbers.evidence("Cooled to 300 K.", policy=MEASURED).spaced, frozenset({"300 K"}))


class Measured(unittest.TestCase):
    """Evidence nobody wrote as a list of facts: a filing's table in thousands, with its unit said once."""
    FILING = ("In thousands of dollars.\nRevenue | 551,102 | 572,458\nGross margin | 41.2 | 44.9\n"
              "Goodwill was $101.6 million. Staff 1,757. Growth of 3.68% in services.")

    def flagged(self, body: str, policy: Policy) -> list[str]:
        return [f.text for f in numbers.number_findings(body, self.FILING, policy)]

    def test_the_exact_policy_wants_the_figure_as_written(self):
        self.assertEqual(self.flagged("Revenue was $551.1M, or 551.1.", EXACT), ["$551.1M", "551.1"])
        self.assertEqual(self.flagged("Goodwill $101.6M with 1,757 staff.", EXACT), [])

    def test_a_figure_the_evidence_gives_more_exactly_or_at_another_scale_is_supported(self):
        for body in ("Revenue was $551.1M.", "Revenue was 551.1.", "Revenue was 572.5 the year before.",
                     "Revenue of 551,102 thousand.", "Revenue of $551 million.", "Goodwill of 101.6.", "Services grew 3.7%."):
            with self.subTest(body):
                self.assertEqual(self.flagged(body, MEASURED), [])

    def test_a_percentage_may_be_a_plain_number_in_a_table(self):
        self.assertEqual(self.flagged("Gross margin was 41.2%.", EXACT), ["41.2%"])
        self.assertEqual(self.flagged("Gross margin was 41.2%.", MEASURED), [])
        self.assertEqual(self.flagged("Gross margin was 41.2%.", Policy(rounded=True)), ["41.2%"])

    def test_a_figure_the_evidence_doesnt_hold_is_still_flagged(self):
        for body, text in (("Revenue was $999.9M.", "$999.9M"), ("Revenue was 551.2.", "551.2"), ("Revenue was $552M.", "$552M"),
                           ("Services grew 3.6%.", "3.6%"), ("Margin of 41.25%.", "41.25%"), ("Staff of 1,758.", "1,758")):
            with self.subTest(body):
                self.assertEqual(self.flagged(body, MEASURED), [text])

    def test_nothing_is_worked_out_under_any_policy(self):
        # 572,458 less 551,102 is 21,356, and the fall is 3.7% of the earlier year. Neither is in the filing as such.
        self.assertEqual(self.flagged("Revenue fell by 21,356 thousand.", MEASURED), ["21,356 thousand"])
        self.assertEqual(self.flagged("Revenue fell 3.73%.", MEASURED), ["3.73%"])
        self.assertEqual(self.flagged("Revenue nearly doubled, to twelve times the staff, a 2x gain.", MEASURED), ["doubled", "twelve", "2", "2x"])

    def test_a_figure_too_round_to_tell_apart_isnt_matched_at_another_scale(self):
        # 1,757 read as thousands rounds to 2, and 551,102 thousand is about $0.55B. Neither says enough to be matched.
        self.assertEqual(self.flagged("A team of 2 and about $0.55B.", MEASURED), ["2", "$0.55B"])
        self.assertEqual(self.flagged("About $0.551B.", MEASURED), [])
        self.assertEqual(self.flagged("About $0.55B.", Policy(rounded=True, shifts=(0, 3), figures=2)), [])
        # At the evidence's own scale a short figure is matched as usual: 44.9 is about 45, though 1,757 isn't 1,760.
        self.assertEqual(self.flagged("Staff of 1,760 and a margin near 45.", Policy(rounded=True)), ["1,760"])
        self.assertEqual(self.flagged("A margin near 45.", MEASURED), [])

    def test_a_percentage_in_the_evidence_supports_no_plain_number(self):
        self.assertEqual(self.flagged("A team of 3.68 engineers.", MEASURED), ["3.68"])

    def test_the_policy_says_which_scales_and_whether_to_round(self):
        rounded_only = Policy(rounded=True)
        self.assertEqual(self.flagged("Revenue was 551.1.", rounded_only), ["551.1"])        # No shift of scale allowed,
        self.assertEqual(self.flagged("Goodwill of $101.6 million.", rounded_only), [])      # and none needed here.
        thousands_only = Policy(shifts=(0, 3))
        self.assertEqual(self.flagged("Revenue of $551,102,000.", thousands_only), [])       # 551,102 thousand, exactly,
        self.assertEqual(self.flagged("Revenue of $551.1M.", thousands_only), ["$551.1M"])   # but not rounded.

    def test_evidence_is_read_once_for_many_claims(self):
        held = numbers.evidence(self.FILING)
        self.assertIn(Decimal("551102"), held.number_amounts)
        self.assertEqual(list(held.number_amounts), sorted(held.number_amounts))
        for body in ("Revenue was $551.1M.", "Revenue was $999.9M.", "Margin 41.2%."):
            self.assertEqual(numbers.number_findings(body, held, MEASURED), numbers.number_findings(body, self.FILING, MEASURED))

    def test_sentences_come_from_the_same_findings(self):
        self.assertEqual(numbers.number_errors("Note", "Revenue was $551.1M and $999.9M.", self.FILING, "not in its source", MEASURED),
                         ["Note has numbers not in its source: 999900000"])


class TheLineBetweenTheTwo(unittest.TestCase):
    def test_the_pattern_for_a_percent_and_the_reader_agree_on_awkward_spacing(self):
        for line in EDGES:
            with self.subTest(line):
                blanked, places = numbers._blanked(numbers.PERCENT, line)
                self.assertEqual(blanked, numbers.PERCENT.sub(" ", line))
                self.assertEqual(len(places), len(blanked) + 1)
                self.assertEqual(places, sorted(places))
        self.assertTrue(re.search(r"\$\s3m", numbers._blanked(numbers.PERCENT, "$5%3m")[0]))


class NotMeasured(unittest.TestCase):
    """Digits a source writes without measuring anything. `MEASURED` sets them aside and `EXACT` reads them as before."""
    KINDS = [
        ("date", "Filed on 2025-03-31 by the board.", "2025-03-31"),
        ("date", "Filed on 31 March 2025 by the board.", "31 March 2025"),
        ("date", "Filed on Mar. 31, 2025 by the board.", "Mar. 31, 2025"),
        ("day", "The offer ran from Sept 28 to its close.", "Sept 28"),
        ("day", "A premium to the June 12 close.", "June 12"),
        ("day", "Reported Mar 3-4, 2025 by two papers.", "Mar 3-4, 2025"),
        ("day", "The board met on 6 October again.", "6 October"),
        ("period", "Sales for 9M 2025 rose.", "9M"),  # Its year is set aside as a year.
        ("identifier", "Under Regulation 2023/1230 the plant was cleared.", "2023/1230"),
        ("identifier", "Solvent 7732-18-5 was used.", "7732-18-5"),
        ("identifier", "Proposed in COM(2024) 123 last spring.", "COM(2024) 123"),
        ("identifier", "Its annual report on Form 20-F is due.", "20-F"),
        ("unit label", "Revenue (in thousands of dollars) is shown.", "(in thousands of dollars)"),
        ("unit label", "Revenue (Millions) is shown.", "(Millions)"),
        ("reference", "See Note 4 for the terms.", "Note 4"),
        ("reference", "Lists 2-4 carry the higher rate.", "Lists 2-4"),
        ("reference", "See item 6 below.", "item 6"),
        ("reference", "Sections 2b and 2c give the detail.", "Sections 2b and 2c"),
        ("year", "In 2024, the mill reopened.", "2024"),
    ]

    def found(self, body: str, policy: Policy, known: str = "") -> list[str]:
        return [f.text for f in numbers.number_findings(body, known, policy)]

    def test_each_kind_is_set_aside_under_measured(self):
        for kind, body, text in self.KINDS:
            with self.subTest(body):
                start = body.index(text)
                self.assertIn((kind, start, start + len(text)), numbers.not_measured(body, MEASURED))
                self.assertEqual(self.found(body, MEASURED), [])
                self.assertEqual(numbers.quantities(body, MEASURED), [])

    def test_and_read_as_before_under_exact(self):
        for _kind, body, _text in self.KINDS:
            with self.subTest(body):
                self.assertEqual(numbers.not_measured(body, EXACT), [])
                self.assertEqual(numbers.quantities(body, EXACT), numbers.quantities(body))
                self.assertEqual(numbers.number_errors("Draft", body, "", "there", EXACT), errors_as_they_were("Draft", body, "", "there"))
                self.assertTrue(self.found(body, EXACT))

    def test_the_default_sets_nothing_aside_across_the_corpus(self):
        for line in corpus():
            with self.subTest(line=line[:80]):
                self.assertEqual(numbers.quantities(line, EXACT), numbers.quantities(line))

    def test_nine_months_isnt_nine_million(self):
        body = "Revenue for 9M 2025 was $9M."
        self.assertEqual([(q.value, q.text) for q in numbers.quantities(body)], [("9000000", "9M"), ("2025", "2025"), ("9000000", "$9M")])
        self.assertEqual([(q.value, q.text) for q in numbers.quantities(body, MEASURED)], [("9000000", "$9M")])
        self.assertEqual(self.found(body, MEASURED, known="Revenue was 9,000,000 (in dollars)."), [])
        self.assertEqual(self.found("Revenue for 9M 2025 was $8M.", MEASURED, known="Revenue was 9,000."), ["$8M"])

    def test_an_accounting_negative_is_its_number(self):
        body = "Net loss was $(103,567) thousand."
        self.assertEqual(numbers.not_measured(body, MEASURED), [("negative", body.index("("), body.index(")") + 1)])
        read = numbers.quantities(body, MEASURED)
        self.assertEqual([(q.value, q.text) for q in read], [("103567000", "$(103,567) thousand")])
        self.assertEqual([(q.value, q.text) for q in numbers.quantities(body)], [("103567", "103,567"), ("thousand", "thousand")])
        self.assertEqual(self.found(body, MEASURED, known="Net loss | (103,567) | (98,210)"), [])
        self.assertEqual(self.found("Net loss was $(103,568) thousand.", MEASURED, known="Net loss | (103,567)"), ["$(103,568) thousand"])
        self.assertEqual([(q.kind, q.text) for q in numbers.quantities("Margin fell (12.5)% and (3.1)%.", MEASURED)],
                         [("percent", "(12.5)%"), ("percent", "(3.1)%")])
        # Brackets against a word or other digits keep apart what they keep apart, and are read as before.
        for body in ("See note(3).", "Items (3)(4) and (5)6."):
            with self.subTest(body):
                self.assertEqual(numbers.not_measured(body, MEASURED), [])
                self.assertEqual(numbers.quantities(body, MEASURED), numbers.quantities(body))

    def test_findings_keep_their_place_in_the_text_as_written(self):
        body = "On 31 March 2025, (in thousands) revenue was $(551,102) and 2024 staff 1,757 at a 41.2% margin."
        found = numbers.number_findings(body, "", MEASURED)
        self.assertEqual([f.text for f in found], ["$(551,102)", "1,757", "41.2%"])
        for f in found:
            self.assertEqual(body[f.start:f.end], f.text)
        self.assertEqual([body[start:end] for _kind, start, end in numbers.not_measured(body, MEASURED)],
                         ["31 March 2025", "(in thousands)", "(551,102)", "2024"])

    def test_a_year_written_as_an_amount_is_still_an_amount(self):
        for body, text in (("Spent $2050 on parts.", "$2050"), ("Grew 2000% in a decade.", "2000%"),
                           ("A budget of 1950 million.", "1950 million"), ("A 2020-fold rise.", "2020-fold")):
            with self.subTest(body):
                self.assertEqual(numbers.not_measured(body, MEASURED), [])
                self.assertIn(text, self.found(body, MEASURED))
        self.assertEqual(self.found("Staff of 2,024 and 2024.5 tonnes.", MEASURED), ["2,024", "2024.5"])

    def test_evidence_is_read_the_same_way(self):
        # A date in the evidence supports no number, as a date in the text judged is no claim.
        self.assertEqual(self.found("A team of 31.", EXACT, known="Filed 31 March 2025."), [])
        self.assertEqual(self.found("A team of 31.", MEASURED, known="Filed 31 March 2025."), ["31"])
        held = numbers.evidence("Filed 31 March 2025. Loss $(4,120) thousand.", policy=MEASURED)
        self.assertEqual(held.numbers, frozenset({"4120000"}))
        self.assertEqual(numbers.number_findings("Loss of $4.12M.", held, MEASURED), [])

    def test_a_policy_names_the_kinds_it_sets_aside(self):
        years_only = Policy(set_aside=("year",))
        body = "On 2025-03-31, in 2024, (103,567) thousand."
        self.assertEqual([kind for kind, _start, _end in numbers.not_measured(body, years_only)], ["year", "year"])
        self.assertEqual([q.text for q in numbers.quantities(body, years_only) if q.kind == "number"], ["03", "31,", "103,567"])
        self.assertEqual([kind for kind, _start, _end in numbers.not_measured(body, Policy(negatives=True))], ["negative"])
        self.assertEqual(set(MEASURED.set_aside), set(numbers.NOT_MEASURED))
        self.assertTrue(MEASURED.negatives)
        self.assertEqual((EXACT.set_aside, EXACT.negatives), ((), False))

    def test_a_day_or_a_reference_that_is_an_amount_is_still_one(self):
        for body, texts in (("In May 5 million units shipped.", ["5 million"]), ("By March 3.5% had left.", ["3.5%"]),
                            ("The Notes 85,000 holders signed.", ["85,000"]), ("Under Section 3 million was set aside.", ["3 million"]),
                            ("See Exhibit 99.1 and Table 2.5.", ["99.1", "2.5"])):
            with self.subTest(body):
                self.assertEqual(numbers.not_measured(body, MEASURED), [])
                self.assertEqual(self.found(body, MEASURED), texts)

    def test_a_word_that_only_starts_like_a_month_or_reads_as_a_verb_is_no_label(self):
        # "Margin 12" is no date, and "lists 44" may be what a filing does, so the count is still read.
        for body, texts in (("Margin 12 and Market 5.", ["12", "5"]), ("The filing lists 44 deals and notes 11 more.", ["44", "11"]),
                            ("It may 24 times over.", ["24"])):
            with self.subTest(body):
                self.assertEqual(numbers.not_measured(body, MEASURED), [])
                self.assertEqual(self.found(body, MEASURED), texts)

    def test_a_number_as_often_written_without_its_word_is_read_the_same_with_it(self):
        # "Schedule 14A" and "the 14A" are one thing. Set aside in one and read in the other, a note that drops the word
        # would be failed by a source that keeps it. So both are read, and a form's name is set aside either way.
        self.assertEqual(self.found("The 14A was late.", MEASURED, known="Filed on Schedule 14A."), [])
        self.assertEqual(self.found("Under Rule 144 it sold.", MEASURED, known="A sale under 144."), [])
        self.assertEqual(self.found("The 20-F is due.", MEASURED, known="Its report on Form 20-F."), [])
        self.assertEqual(self.found("A staff of 20.", MEASURED, known="Its report on Form 20-F."), ["20"])

    def test_a_day_in_the_evidence_supports_no_number(self):
        self.assertEqual(self.found("A team of 28.", MEASURED, known="The offer opened on Sept 28."), ["28"])
        self.assertEqual(self.found("A team of 4.", MEASURED, known="See Note 4."), ["4"])
        self.assertEqual(self.found("A team of 28 with 4 leads.", EXACT, known="The offer opened on Sept 28. See Note 4."), [])


class Wide(unittest.TestCase):
    """Scale as evidence nobody wrote as facts writes it: after a currency code, in the plural, and once for a range.
    `MEASURED` reads it and `EXACT` reads every line as before."""

    def read(self, body: str, policy: Policy = MEASURED) -> list[tuple[str, str, str]]:
        return [(q.kind, q.value, q.text) for q in numbers.quantities(body, policy)]

    def found(self, body: str, known: str, policy: Policy = MEASURED) -> list[str]:
        return [f.text for f in numbers.number_findings(body, known, policy)]

    def test_a_currency_code_counts_as_a_currency_sign(self):
        self.assertEqual(self.read("A cash part of EUR 2.4m."), [("number", "2400000", "EUR 2.4m")])
        self.assertEqual(self.read("A profit of RMB208.31 million."), [("number", "208310000", "RMB208.31 million")])
        self.assertEqual(self.read("Sales of ¥6.2B and JPY (3.0)B."), [("number", "6200000000", "¥6.2B"), ("number", "3000000000", "JPY (3.0)B")])
        # A code is one only as a word of its own: the EUR of kEUR and of EUROPE says nothing about the scale.
        self.assertEqual(self.read("Sales of 12,000 kEUR in EUROPE 3m away."), [("number", "12000", "12,000"), ("number", "3", "3")])
        self.assertEqual(self.found("A cash part of about EUR 2.4M.", "a cash component of approximately EUR 2.4m"), [])
        self.assertEqual(self.found("A profit of RMB 208.31m.", "a profit of approximately RMB208.31 million"), [])
        self.assertEqual(self.found("A profit of RMB 208.31m.", "a profit of approximately RMB209.31 million"), ["RMB 208.31m"])

    def test_a_scale_word_may_be_plural(self):
        self.assertEqual(self.read("Settled with 27 thousands ordinary shares."), [("number", "27000", "27 thousands")])
        self.assertEqual(self.found("Settled with 27k shares.", "the issuance of 27 thousands ordinary shares"), [])
        self.assertEqual(self.found("Settled with 28k shares.", "the issuance of 27 thousands ordinary shares"), ["28k"])

    def test_a_range_states_its_scale_once(self):
        self.assertEqual(self.read("Guidance of $40-50M."), [("number", "40000000", "$40"), ("number", "50000000", "50M")])
        self.assertEqual(self.read("A margin of 1.2-1.8%."), [("percent", "1.2", "1.2"), ("percent", "1.8", "1.8%")])
        self.assertEqual(self.read("A loss of RMB 31-38m."), [("number", "31000000", "RMB 31"), ("number", "38000000", "38m")])
        self.assertEqual(self.read("Sales of 10 – 12 million units."), [("number", "10000000", "10"), ("number", "12000000", "12 million")])
        self.assertEqual(self.read("Between $5-$6 billion."), [("number", "5000000000", "$5"), ("number", "6000000000", "$6 billion")])
        self.assertEqual(self.found("Guidance raised to $40-50M from $30-45M.",
                                    "to $40 million to $50 million, from $30 million to $45 million"), [])
        self.assertEqual(self.found("A margin of 1.2-1.8%.", "margins in a range of 1.2% to 1.8%"), [])
        self.assertEqual(self.found("A margin of 1.3-1.8%.", "margins in a range of 1.2% to 1.8%"), ["1.3"])
        self.assertEqual(self.found("Guidance of $40-50M.", "guidance of $40 thousand to $50 million"), ["$40"])

    def test_a_minus_or_a_range_with_no_scale_is_read_as_before(self):
        for body in ("Sales of 500 -3% on the year.", "| 5.3 | -12% |", "In 3-5 years, on pages 12-14.", "Sales of 150,000-160,000 units."):
            with self.subTest(body):
                self.assertEqual(numbers.quantities(body, MEASURED), numbers.quantities(body))

    def test_findings_keep_their_place_in_the_text_as_written(self):
        body = "A loss of RMB (31)-38m, a margin of 1.2-1.8% and EUR 2.4m in cash."
        found = numbers.number_findings(body, "", MEASURED)
        self.assertEqual([f.text for f in found], ["RMB (31)", "38m", "1.2", "1.8%", "EUR 2.4m"])
        for f in found:
            self.assertEqual(body[f.start:f.end], f.text)

    def test_the_exact_policy_reads_none_of_it(self):
        # But a code against its digits, RMB208.31, which `FormsReadPast` tests: nothing else reads that at all.
        for body in ("A cash part of EUR 2.4m.", "A profit of RMB 208.31 million.", "Settled with 27 thousands ordinary shares.",
                     "Guidance of $40-50M.", "A margin of 1.2-1.8%.", "Sales of ¥6.2B."):
            with self.subTest(body):
                self.assertNotEqual(numbers.quantities(body, MEASURED), numbers.quantities(body))
                self.assertEqual(numbers.number_errors("Draft", body, "", "there", EXACT), errors_as_they_were("Draft", body, "", "there"))
        self.assertFalse(EXACT.wide)
        self.assertTrue(MEASURED.wide)
        self.assertEqual(self.read("A cash part of EUR 2.4m.", Policy(wide=True)), [("number", "2400000", "EUR 2.4m")])
        held = numbers.evidence("a cash component of approximately EUR 2.4m", policy=Policy(wide=True))
        self.assertEqual(held.numbers, frozenset({"2400000"}))


class AsAWriterStatesIt(unittest.TestCase):
    """Multiples in words, a count of figures, and a figure rounded from one the evidence gives more exactly."""

    def multiples(self, text: str, policy: Policy = EXACT) -> list[str]:
        return [q.value for q in numbers.quantities(text, policy) if q.kind == "multiple"]

    def test_a_multiple_in_words_is_the_multiple_in_digits(self):
        for text, value in (("cut the cost tenfold", "10x"), ("a two-fold rise", "2x"), ("a three fold rise", "3x"),
                            ("a hundredfold gain", "100x"), ("a 10x saving", "10x"), ("a 10-fold saving", "10x")):
            with self.subTest(text):
                self.assertEqual(self.multiples(text), [value])
                self.assertEqual(self.multiples(text, MEASURED), [value])
        self.assertEqual(numbers.number_findings("Shared tooling cut test time tenfold.", "a 10x saving in test time"), [])
        # The 10 of 10x is read as a number too, as the 8 of 8x always was, so only the multiple is matched here.
        self.assertEqual([f.kind for f in numbers.number_findings("A 10x saving.", "the cost fell tenfold")], ["number"])
        self.assertEqual([f.value for f in numbers.number_findings("A ninefold saving.", "a 10x saving")], ["9x"])
        self.assertEqual(numbers.multiples("tenfold, doubled and 3 times faster"), {"10x", "doubled", "3x"})

    def test_a_count_of_figures_isnt_the_idiom_for_a_sum(self):
        for text in ("The check showed seven figures accepted after review.", "The nine figures in the table.",
                     "These six figures were checked.", "Seven figures listed below."):
            with self.subTest(text):
                self.assertEqual(self.multiples(text), [])
        for text in ("He earns six figures.", "A six-figure salary.", "Revenue reached seven figures.", "A seven figure sum."):
            with self.subTest(text):
                self.assertEqual(len(self.multiples(text)), 1)

    def test_the_figure_a_rounding_comes_from(self):
        held = numbers.evidence("a return of 7.36%, cash of $37.6 million, 22.97% and 1,234", policy=MEASURED)

        def rounded(text: str) -> object:
            [claim] = [q for q in numbers.quantities(text, MEASURED) if q.kind in ("number", "percent")]
            return numbers.rounds(held, claim)
        self.assertEqual(rounded("7.4%"), Decimal("7.36"))
        self.assertEqual(rounded("23%"), Decimal("22.97"))
        self.assertEqual(rounded("$38M"), Decimal("37600000"))
        self.assertIsNone(rounded("1,230"))  # 1,234 doesn't round to 1,230 at the units 1,230 is written to.
        self.assertIsNone(rounded("8.6%"))
        self.assertIsNone(rounded("$46M"))
        # Nothing is shifted in scale: 37.6 thousand isn't $37.6 million.
        self.assertIsNone(rounded("38,000"))
        # Evidence read under the exact policy without amounts holds none to round.
        self.assertIsNone(numbers.rounds(numbers.evidence("7.36%", amounts_too=False), numbers.quantities("7.4%")[0]))


class SpacedThousands(unittest.TestCase):
    """Thousands grouped by spaces, as the SI and many countries write them, read as one number by a policy that asks."""

    SPACED = Policy(spaced_thousands=True)

    def read(self, text: str, policy: Policy) -> list[tuple[str, str]]:
        return [(q.value, q.text) for q in numbers.quantities(text, policy) if q.kind == "number"]

    def test_a_policy_that_asks_reads_one_number_and_keeps_its_place(self):
        body = "Orders of 58 000 or fewer, and 1 250 000 units in all."
        self.assertEqual(self.read(body, self.SPACED), [("58000", "58 000"), ("1250000", "1 250 000")])
        self.assertEqual(numbers.number_findings("Orders of up to 58,000.", "orders of 58 000 or fewer", self.SPACED), [])
        self.assertEqual(numbers.number_findings("Orders of up to 58 000.", "orders of 58,000 or fewer", self.SPACED), [])
        [found] = numbers.number_findings("Orders of up to 59 000.", "orders of 58 000 or fewer", self.SPACED)
        self.assertEqual((found.value, found.text, found.start), ("59000", "59 000", 16))
        # A no-break or thin space is a space once text is read as a reader sees it, as every check reads it.
        self.assertEqual(self.read(assay_text.matchable("58\u202f000 and 64\u00a0000"), self.SPACED), [("58000", "58 000"), ("64000", "64 000")])

    def test_groups_that_arent_thousands_stay_apart(self):
        # A year never starts a group, and a group of other than three digits ends one.
        for body, values in (("In 2025 100 units shipped.", ["2025", "100"]), ("Scores of 7 12 and 300.", ["7", "12", "300"]),
                             ("A code of 58 0001.", ["58", "1"]), ("At 1,250 000 apart.", ["1250", "0"])):
            with self.subTest(body):
                self.assertEqual([value for value, _ in self.read(body, self.SPACED)], values)

    def test_the_exact_and_measured_policies_read_as_before(self):
        self.assertFalse(EXACT.spaced_thousands)
        self.assertFalse(MEASURED.spaced_thousands)  # A PDF's columns of figures are often a space apart.
        self.assertEqual(self.read("orders of 58 000 or fewer", EXACT), [("58", "58"), ("0", "000")])
        self.assertEqual(numbers.number_errors("Draft", "Orders of 58,000.", "orders of 58 000", "there", EXACT),
                         errors_as_they_were("Draft", "Orders of 58,000.", "orders of 58 000", "there"))


class Cents(unittest.TestCase):
    """A figure in cents is the same amount in whole units: 62 cents is $0.62, under a policy that reads cents (#74)."""

    def flagged(self, body: str, known: str, policy: Policy = MEASURED) -> list[str]:
        return [found.text for found in numbers.number_findings(body, known, policy)]

    def test_a_figure_in_cents_is_found_in_whole_units(self):
        for body, known in (("The dividend is 62 cents per share.", "a final dividend of $0.62 per share"),
                            ("A dividend of 125 cents.", "a dividend of $1.25"), ("A 62¢ dividend.", "a dividend of $0.62"),
                            ("A 62-cent dividend.", "a dividend of $0.62"), ("One cent: 1 cent.", "a fee of $0.01"),
                            # As written, too, as a bare 62 always supported it.
                            ("The dividend is 62 cents.", "a dividend of 62 cents"), ("The dividend is 62 cents.", "62")):
            with self.subTest(body):
                self.assertEqual(self.flagged(body, known), [])

    def test_whole_units_are_found_in_cents(self):
        for body, known in (("The dividend is $0.30 a share.", "a dividend of 30 cents a share"),
                            ("The dividend is $0.3 a share.", "30¢ a share"), ("A dividend of $1.25.", "125 cents")):
            with self.subTest(body):
                self.assertEqual(self.flagged(body, known), [])

    def test_another_amount_is_still_flagged(self):
        self.assertEqual(self.flagged("The dividend is 63 cents.", "a dividend of $0.62"), ["63 cents"])
        self.assertEqual(self.flagged("The dividend is $0.31.", "a dividend of 30 cents"), ["$0.31"])
        self.assertEqual(self.flagged("The dividend is $0.062.", "a dividend of 62 cents"), ["$0.062"])
        [found] = numbers.number_findings("The dividend is 63 cents.", "a dividend of $0.62", MEASURED)
        self.assertEqual((found.kind, found.value, found.text), ("number", "63 cents", "63 cents"))
        # A cents figure isn't shifted in scale: 62 cents isn't $620 in a table in thousands.
        self.assertEqual(self.flagged("A fee of 62 cents.", "In thousands. Fees 0.00062"), ["62 cents"])

    def test_a_figure_in_cents_is_matched_at_its_own_scale_only(self):
        # 62 cents is $0.62, never $620,000, 620 employees or $620 million, on either side; nor is 125 cents $1.25
        # billion or 125,000 of anything (#78).
        for body, known in (("A total of $620,000.", "a dividend of 62 cents per share"), ("It has 620 employees.", "62 cents"),
                            ("Sales of $620 million.", "62 cents"), ("Sales of $1.25 billion.", "125 cents"),
                            ("It has 125,000 employees.", "125 cents"), ("A dividend of 125 cents.", "125,000 employees"),
                            ("A dividend of 125 cents.", "$125 million"), ("A dividend of 62 cents.", "In thousands. Fees 620")):
            with self.subTest(body=body, known=known):
                self.assertEqual(len(self.flagged(body, known)), 1)

    def test_a_figure_in_cents_is_no_figure_in_whole_units_written_so(self):
        # $62 is no 62 cents, either way, under any policy that reads cents (#78).
        notes = dataclasses.replace(EXACT, cents=True)
        for policy in (MEASURED, notes):
            for body, known in (("The dividend was $62.", "a dividend of 62 cents"), ("The dividend was 62 cents.", "a dividend of $62"),
                                ("The interim dividend was $30.", "an interim dividend of 30 cents"), ("A fee of \u20ac45.", "45\u00a2"),
                                ("Fees of $125.", "125 cents"), ("Fees of 125 cents.", "US$125"), ("A fee of $0.62M.", "62 cents")):
                with self.subTest(body=body, known=known, policy=policy):
                    self.assertEqual(len(self.flagged(body, known, policy)), 1)

    def test_a_bare_figure_may_be_in_cents(self):
        # A bare 62 may be in cents by a unit stated once, as a table headed "cents" gives it, so it holds 62 cents and
        # 62 cents holds it, at that scale only. Abstaining is the rule where a figure can be read two ways (#78).
        notes = dataclasses.replace(EXACT, cents=True)
        for policy in (MEASURED, notes):
            for body, known in (("Dividend per share, cents: 62.", "a dividend of 62 cents"),
                                ("The dividend was 62 cents.", "Dividend per share (cents) 62"),
                                ("The dividend was $0.62.", "62 cents"), ("The dividend was 62 cents.", "62\u00a2"),
                                ("The dividend was 0.62.", "62 cents")):
                with self.subTest(body=body, known=known, policy=policy):
                    self.assertEqual(self.flagged(body, known, policy), [])

    def test_a_rounding_keeps_to_cents_or_whole_units(self):
        # The figure a claim rounds is one in its own units: $30 rounds no 30.4 cents, where $0.3 and 30 cents do.
        held = numbers.evidence("an interim dividend of 30.4 cents", policy=MEASURED)
        [dollars] = numbers.quantities("$30", MEASURED)
        self.assertIsNone(numbers.rounds(held, dollars))
        for text in ("30 cents", "$0.3"):
            with self.subTest(text):
                [claim] = numbers.quantities(text, MEASURED)
                self.assertEqual(numbers.rounds(held, claim), Decimal("0.304"))
        held = numbers.evidence("a dividend of $30.4", policy=MEASURED)
        [cents] = numbers.quantities("30 cents", MEASURED)
        self.assertIsNone(numbers.rounds(held, cents))

    def test_a_percentage_is_no_cents(self):
        self.assertEqual([q.kind for q in numbers.quantities("12 per cent and 5 percent", MEASURED)], ["percent", "percent"])
        self.assertEqual(self.flagged("Up 62 per cent.", "a dividend of $0.62"), ["62 per cent"])

    def test_the_exact_policy_reads_as_before(self):
        self.assertFalse(EXACT.cents)
        self.assertTrue(MEASURED.cents)
        self.assertEqual(numbers.number_errors("Draft", "A dividend of 62 cents.", "a dividend of $0.62", "there", EXACT),
                         errors_as_they_were("Draft", "A dividend of 62 cents.", "a dividend of $0.62", "there"))
        self.assertEqual([(q.value, q.text) for q in numbers.quantities("62 cents", EXACT)], [("62", "62")])


if __name__ == "__main__":
    unittest.main()


class Half(unittest.TestCase):
    """"Half the URLs" and "half of the URLs" claim the same share, so either in the evidence supports the other."""

    def flagged(self, body: str, known: str) -> list[str]:
        return [found.text for found in numbers.number_findings(body, known)]

    def test_half_the_and_half_of_are_one_claim(self):
        self.assertEqual(self.flagged("The year half the repo's URLs became HTTPS.", "HTTPS URLs are half of those in code."), [])
        self.assertEqual(self.flagged("Half of the URLs were HTTPS.", "By then half the URLs were HTTPS."), [])

    def test_half_is_still_a_claim_the_evidence_must_make(self):
        self.assertEqual(self.flagged("Half the URLs were HTTPS.", "The URLs were HTTPS."), ["Half the"])
        self.assertEqual(self.flagged("Half of the URLs were HTTPS.", "The URLs were HTTPS."), ["Half of"])
        self.assertEqual(self.flagged("Costs were halved.", "Half of the costs were HTTPS."), ["halved"])

    def test_the_second_half_of_a_year_is_no_claim(self):
        self.assertEqual(self.flagged("In the second half of the year, and the first half of the decade.", "Nothing."), [])



# Each line whose figure used to be read past, or by its digits alone, with the kind and value it's read as, and evidence
# that gives that figure in some form.
FORMS = [
    ("Made the build x8 faster.", "multiple", "8x", ("Made the build 8x faster", "An eightfold gain", "Ran the build 8 times as often",
                                                     "Made the build x8 faster", "The bench ran 8 times", "Made it eight times faster")),
    ("Made the build ×8 faster.", "multiple", "8x", ("Made the build ×8 faster",)),
    ("Made the build x2.5 faster.", "multiple", "2.5x", ("Made the build 2.5x faster",)),
    ("Raised sales x3 across two regions.", "multiple", "3x", ("Tripled sales", "Raised sales threefold")),
    ("Raised sales x2.", "multiple", "2x", ("Doubled sales", "Sold twice as much")),
    ("Cut the build time x3-x4.", "multiple", "3x", ("Cut the build time threefold, even fourfold",)),
    ("Took output up x4.", "multiple", "4x", ("Quadrupled output", "Raised output fourfold")),
    ("Sales rose x10,000.", "multiple", "10000x", ("Sales rose 10,000x",)),
    ("Shipped a build that cut cost by 2/3.", "multiple", "2/3", ("Cut cost by two thirds",)),
    ("Sped up the build 8-times.", "multiple", "8x", ("Made the build 8x faster",)),
    ("The bench paid for itself 8 times over.", "multiple", "8x", ("The bench made back 8x its cost",)),
    ("Cut the build time twentyfold.", "multiple", "20x", ("Cut the build time 20x", "Cut the build time twentyfold", "Made the build x20 faster")),
    ("Cut the build time twenty-fivefold.", "multiple", "25x", ("Cut the twenty steps 25x",)),
    ("Made the build fifteenfold faster.", "multiple", "15x", ("Made the build 15 times faster",)),
    ("Closed a 7-figure deal.", "multiple", "7-figure", ("Closed a deal worth $2.4M", "Closed a seven-figure deal", "Closed a $1,200,000 deal",
                                                         "Closed a 7-figure deal", "Closed a deal worth USD 2.4m")),
    ("Saved 7 figures a year.", "multiple", "7-figure", ("Saved $4 million a year", "Savings reached 7 figures")),
    ("Cut the build time by 2/3.", "multiple", "2/3", ("Cut the build time by two thirds", "Cut the build time by two-thirds", "Cut the build time 66%",
                                                       "Cut the build time 66.7%", "Cut the build time 67%", "Build time: 2/3 less", "2 of 3 steps cut")),
    ("2/3 of the fleet runs it.", "multiple", "2/3", ("2 out of 3 robots run it", "Fleet share: 2/3")),
    ("Wrote 2/3 as much code.", "multiple", "2/3", ("Wrote two thirds as much code",)),
    ("A 2/3 reduction in build time.", "multiple", "2/3", ("Cut the build time by two thirds",)),
    ("Cut the build time by about ⅔.", "multiple", "2/3", ("Cut the build time by 2/3", "Cut the build time by ⅔")),
    ("Cut the build time by ¾.", "multiple", "3/4", ("Cut the build time by three quarters", "Cut the build time 75%", "Cut the build time by three-quarters")),
    ("Cut the build time by ½.", "multiple", "1/2", ("Halved the build time", "Cut the build time in half", "Cut the build time by a half")),
    ("Raised uptime by 9/10.", "multiple", "9/10", ("Raised uptime by nine-tenths",)),
    ("Saved $3.000.000 a year.", "number", "3000000", ("Saved $3M a year", "Saved $3,000,000 a year", "Saved $3 million a year", "Saved $3.000.000 a year")),
    ("Shipped 9.000.000 units.", "number", "9000000", ("Shipped 9 million units",)),
    ("Shipped 9_000 units.", "number", "9000", ("Shipped 9,000 units", "Shipped 9_000 units")),
    ("Raised USD900K.", "number", "900000", ("Raised $900K", "Raised USD 900K", "Raised USD900K", "Raised $900,000")),
    ("Raised EUR2.4m.", "number", "2400000", ("Raised €2.4M", "Raised EUR 2.4m")),
    ("Ran 4O test benches.", "number", "40", ("Ran 40 test benches", "Ran 4O test benches")),
    ("Ran 1OO test benches.", "number", "100", ("Ran 100 test benches",)),
    ("Ran 1o0 test benches.", "number", "100", ("Ran 100 test benches",)),
    ("Shipped 1O,OOO units.", "number", "10000", ("Shipped 10,000 units",)),
    ("Cut the build time 4O%.", "percent", "40", ("Cut the build time 40%",)),
    ("A 35-percent improvement.", "percent", "35", ("A 35% improvement", "Improved it 35 percent")),
    ("A 35-per-cent improvement.", "percent", "35", ("A 35% improvement",)),
    ("A 35-percentage-point rise.", "percent", "35", ("Rose 35 percentage points",)),
]
# The digits of each, given for something else.
ELSEWHERE = "Ran 8 benches, 2 labs, 3 lines, 4 sites, 7 robots, 9 teams, 10 carts, 1 van, 2.5 days, 15 posts, 20 racks, 25 maps, 35 parts, 900 pins."
# The same shapes, saying something else. Each is read as it was before.
LOOKALIKES = [
    "Kept the bench running 24/7.", "Split the work 50/50.", "Moved the tools from Python 2/3 to one version.", "Bridged ROS 1/2 nodes.",
    "Led phase 2/3 of the rollout.", "Drilled 3/8-inch holes.", "Built a 1/4 scale model.", "Wired I/O and SPI/I2C.", "Shipped it on 3/4.",
    "Milled about 3/8 inch off.", "Cut it to within ½ inch.", "Worked ¾ time.", "Fitted a ¾ ton truck.", "Sent 2/3 of 2024 abroad.",
    "Fitted a PCIe x8 card.", "Fitted an x16 slot.", "Built for x86 and x64.", "Printed 3 x 4 grids.", "Fitted H100 x8 trays.",
    "Bought x2 monitors.", "Won the lab award (x2).", "Made the list x4.", "Promoted x2 in 3 years.", "Solved it for x2 and x3.",
    "Used an x40 objective.", "Served x2 as captain.", "A 3-times national champion.", "Tested it 8 times over.", "Rated over 4/5 on reviews.",
    "Delivered the plan by 3/4.", "Reviewed module 2/3 of the course.", "Used ½ watt parts.", "Ran about 1/2 km of cable.", "Sold 12 figures of the toy.",
    "Ran twenty fold-out tables.", "Set the mode to 0o755.", "Voted best by the crew x3.", "Set up rigs x3.", "Set the address to 192.168.100.200.", "Drew a report with 7 figures and 3 tables.",
    "Fixed Figure 7.", "Measured 3.300 V rails.", "Used GPT-4o, GPT 4O and CO2 sensors.", "Read H2O levels.", "Ran a third-party audit.",
    "Tuned the l2 norm.", "Turned manifold data into maps.", "Released v1.200.300.", "Launched the third quarter's plan.", "Ran it 8 times.",
    "Audited it 8 times over 3 weeks.", "Kept I2C and O2 lines.", "Named it test_7_000.", "Drew parts in CAD2019.", "Met EUR6 rules.",
    "Checked the part 3 times over the year.", "Shipped in 2024, OK to use.", "Filed 2024,OK.",
    "Ran the lab for three quarters.", "Cut the cost by a half.", "Three quarters of the fleet runs it.", "Nine-tenths of the fleet runs it.",
]

# The digits of any figure below, each given for something else, so a line that blocks does so for what it says.
DIGITS = f"{ELSEWHERE} Ran 5 bays, 6 docks, 11 pens, 12 cups, 16 pins, 64 keys, 11 mugs, 50 lamps, 90 cards, 250 jars, 3.25 lb, 1.25 lb."
# A figure in ordinary wording that says a change, a share or an amount, and what it's read as.
CLAIMED = [
    ("Paid EUR3.000.000.", "3000000"), ("Saved EUR3.250.000 a year.", "3250000"), ("Saved USD3.000.000 a year.", "3000000"), ("Paid SEK3.000.000.", "3000000"),
    ("Lost $-3.000.000 that year.", "3000000"), ("Closed a $3.000.000-plus deal.", "3000000"),
    ("Raised usd900k.", "900000"), ("Raised SGD900K.", "900000"), ("Raised SEK900K.", "900000"), ("Raised NZD900K.", "900000"),
    ("Reduced scrap by up to 2/3.", "2/3"), ("Reduced scrap by as much as 2/3.", "2/3"), ("Reduced scrap by ~2/3.", "2/3"), ("Reduced scrap by an average of 2/3.", "2/3"),
    ("Reduced scrap by 2/3rds.", "2/3"), ("Cut the build time 2/3.", "2/3"), ("Cut the build time to 2/3.", "2/3"), ("Cut 2/3 off the build time.", "2/3"),
    ("Reduced scrap ⅔.", "2/3"), ("Won 9/10 bids.", "9/10"), ("2/3 of last year's sales were mine.", "2/3"), ("2/3 of revenue growth came from it.", "2/3"),
    ("Reduced average monthly manufacturing and rework scrap by 2/3.", "2/3"), ("Ran it in 2/3 the time.", "2/3"), ("Automated 2/3 of the tests.", "2/3"),
    ("The suite covers 2/3 of the code.", "2/3"), ("Cut scrap by 2/3 across both plants.", "2/3"), ("Cut finished-goods scrap by 2/3.", "2/3"), ("Revenue was up by 2/3.", "2/3"),
    ("Managed 7 figures in ad spend.", "7-figure"), ("Saved over 7 figures.", "7-figure"), ("Saved 7 figures in year one.", "7-figure"), ("Closed a mid-7-figure deal.", "7-figure"),
    ("Closed a 7\u2011figure deal.", "7-figure"),
    ("Achieved x8 throughput.", "8x"), ("Revenue x8 in two years.", "8x"), ("Grew revenue X8.", "8x"), ("Scaled users x64.", "64x"), ("Made the build x64 faster.", "64x"),
    ("Grew the business 8 times over.", "8x"), ("Cut the build time 8 times over.", "8x"), ("Raised throughput to x8.", "8x"),
    ("Made the build 4Ox faster.", "40x"), ("Made the build x1O faster.", "10x"), ("Cut the build time 1O-fold.", "10x"), ("Used ×1OO less power.", "100x"),
    ("Cut the build time twenty-fold.", "20x"), ("Cut scrap by 2/3 (audited).", "2/3"), ("Scrap is down 2/3.", "2/3"), ("Scrap fell 2/3 in a year.", "2/3"),
    ("Scrap dropped to 1/3.", "1/3"), ("On 9/10 of days it held.", "9/10"), ("Handles x8 the load.", "8x"), ("Made the build x3-x4 faster.", "3x"),
    ("Made the build x3-x4 faster.", "4x"), ("Revenue up X8.", "8x"), ("Reduced the time to close by 2/3.", "2/3"), ("Improved on-time delivery by 2/3.", "2/3"), ("Rebuilt 2/3 of the stack.", "2/3"),
    ("Sped up the build x8.", "8x"), ("Grew x3 in a year.", "3x"), ("Got a speedup of x8.", "8x"), ("Runs 8-times faster.", "8x"), ("Outdid the old line by ⅔.", "2/3"),
    ("Raised usage to 4/5.", "4/5"), ("Reducing scrap by 2/3 was the first job.", "2/3"), ("Took revenue to 8 figures.", "8-figure"), ("Saved us 8 figures.", "8-figure"),
    ("Saved the company 8 figures.", "8-figure"),
]
# A true line, and a source that gives the same figure in other words. The digits are somewhere too, so it's only judged by
# what it says.
HELD = [
    ("Paid EUR9.000.", "Paid EUR9.000"), ("Paid USD1.250.", "Paid USD1.250"), ("Paid USD1.250.", "Paid $1,250"), ("Saved EUR3.250.000 a year.", "Saved €3.25M a year"),
    ("Raised usd900k.", "Raised $900K"), ("Released 1.200.300.", "Released v1.200.300"),
    *(("Cut scrap by 2/3.", known) for known in ("Reduced scrap two thirds", "Scrap fell two thirds in a year", "Scrap down two thirds", "Cut scrap by 2/3rds")),
    *(("Cut scrap by 1/3.", known) for known in ("Reduced scrap a third", "Reduced scrap one third", "Scrap fell a third", "Scrap fell a third in a year")),
    ("Took ½ the time.", "Took half the time"), ("1/2 of users stayed.", "Half of users stayed"), ("1/2 of users stayed.", "Half the users stayed"),
    ("1/3 of users pay.", "A third of users pay"), ("Cut scrap by 1/3.", "Beat the scrap goal by a third"),
    ("2/3 of the fleet runs it.", "Two of three robots run it"), ("2/3 of the fleet runs it.", "Two out of three robots run it"),
    ("9/10 of tests pass.", "Nine of ten tests pass"), ("9/10 of tests pass.", "Nearly nine in ten tests pass"),
    ("Made it x8 faster.", "Speedup: x8"), ("Made it x8 faster.", "A speedup of x8"), ("Made it x8 faster.", "The PCIe work gave x8"),
    ("Made it x20 faster.", "Made it twenty times faster"), ("Cut it twentyfold.", "Cut it twenty times"), ("Cut it twenty-fold.", "Cut it 20x"), ("Cut it twenty-fivefold.", "Cut it 25x"),
    *(("Closed a 7-figure deal.", known) for known in ("Closed a 2.4 million dollar deal", "Closed a 2M USD deal", "Closed a ¥2M deal", "Closed a 7-digit deal",
                                                       "Closed a two million dollar deal", "Closed a 2.4-million-euro deal", "Closed a seven-digit deal")),
]
# A true line whose digits its source gives, for a measure, a numbered thing, a count, a day or a score: nothing in it says a
# change, a share or an amount. By its digits it passes, as it did.
TRUE = [
    ("Moved the mount by 3/4 of an inch.", "0.75 inch"), ("Held gaps to under 1/2 millimeter.", "0.5 mm"), ("Held it to under 1/2 degree.", "0.5 degree"), ("Aligned it to about ½ pixel.", "0.5 pixel"),
    ("Reduced the error by 1/4 LSB.", "0.25 LSB"), ("Cut the drift by 1/2 micron.", "0.5 micron"), ("Raised the rack by 3/4 yard.", "0.75 yard"), ("Cut the gap by 1/8 in on both sides.", "0.125 in"),
    ("Raised the deck by 1/4 to 1/2 inch.", "a half inch"), ("Reduced play by 3/8 and 1/2 inch.", "inches"), ("Cut the runout by 1/2 mil.", "0.5 mil"), ("Lowered the seat by 3/4 of a turn.", "a turn"),
    ("Configured layer 2/3 of the campus network.", "Layer 2 and layer 3"), ("Led wave 2/3 of the migration.", "Waves 2 and 3"), ("Supervised lines 2/3 as shift lead.", "Lines 2 and 3"),
    ("Taught Physics 1/2 as an adjunct.", "Physics 1 and 2"), ("Moved ROS 1/2 as well.", "ROS 1 and 2"), ("Improved lane 2/3 throughput.", "Lanes 2 and 3"), ("Reduced scrap on line 2/3.", "Lines 2 and 3"),
    ("Maintained building 2/3 of the campus.", "Buildings 2 and 3"), ("Improved Python 2/3 faster than planned.", "Python 2 and 3"),
    ("Scaled training to x8 GPUs.", "8 GPUs"), ("Grew the node to x4 CPUs.", "4 CPUs"), ("Raised reliability with x2 redundant pumps.", "2 redundant pumps"), ("Improved bandwidth on x16 DRAM.", "x16 DRAM"),
    ("Raised throughput on a PCIe x8 card.", "a PCIe x8 card"), ("Raised throughput over PCIe x8.", "PCIe x8"), ("Improved cooling on the H100 x8.", "8 H100s"), ("Improved speed on x64.", "64-bit"),
    ("Grew the node to x4.", "4 CPUs"), ("Cut the rack to x2 sleds.", "2 sleds"), ("Raised yield on lots x2 and x3.", "Lots x2 and x3"),
    ("Available by 1/5.", "January 5"), ("Can relocate by 2/3.", "February 3"), ("Cut scrap 10%. Available by 1/5.", "Cut scrap 10%, January 5"), ("Cut scrap 10% by 2/3.", "Cut scrap 10%, February 3"),
    ("Grew the team to 12 by 2/3.", "12 people, February 3"), ("Cut the menu and shipped by 2/3.", "February 3"), ("Starting 3/4 the plant ran two shifts.", "March 4"),
    ("Kept satisfaction of over 9/10.", "9.4 out of 10"), ("Raised satisfaction to 9/10.", "9 out of 10"), ("Raised the rating to over 4/5.", "4 of 5 stars"),
    ("Drew 7 figures in the sales report.", "7 figures"), ("Made 7 figures in Illustrator.", "7 figures"), ("Improved 7 figures in the paper.", "7 figures"), ("Tested it 8 times over.", "8 tests"),
    ("Cut over to the new system by 2/3.", "February 3"), ("Finish the scrap cut by 3/4.", "March 4"), ("The line was down 2/3 and 2/4.", "February 3 and 4"), ("Improve onboarding by 3/4, then hire.", "March 4"),
    ("Cut 14 days of lead time by 5/6.", "14 days, May 6. Ran 14 jigs"), ("Raised funds x2 for the shelter.", "2 drives"),
    ("Cut scrap. Available by 1/5.", "January 5"), ("Cut scrap last year. In town by 1/5.", "January 5"), ("Improved bandwidth on x16.", "x16"), ("Raised yield on lots x8 and x9.", "Lots 8 and 9"), ("Charted 7 figures in revenue.", "7 figures"),
    ("Made layer 2/3 faster.", "Layers 2 and 3"), ("Shipped HTTP 1/2 faster than planned.", "HTTP 1 and 2"), ("Raised ratings for speed 4/5.", "4 of 5"),
    ("The score for efficiency dropped to 4/5.", "4 of 5"), ("Boosted X5 sales in two regions.", "the X5"),
    ("Lifted x3 weekly.", "3 a week"), ("Improved x64 in the compiler.", "64-bit"), ("Improved handling in crypto\\x509.", "509 keys"), ("Lifted X5 in two regions.", "the X5"), ("Raised the bench 3/4 of a foot.", "0.75 foot"), ("Reduced backlash by 1/2 of a tooth.", "0.5 tooth"),
    ("Fitted x2 lifts.", "2 lifts"), ("Ran it x3 the same week.", "3 runs"), ("Fixed the X5 faster than planned.", "the X5"),
]
# Words that give no share, multiple or sum, though they hold the same ones as a source that does.
GIVES_NONE = [
    ("Cut scrap by 1/2.", ("Done in half an hour", "Started in half days", "Left by half past nine", "Worked half the day", "Scored in the first half of the game")),
    ("Cut scrap by 1/4.", ("Done by a quarter past nine", "Rose for a quarter", "Closed a quarter early", "Ran it over a quarter")),
    ("9/10 of tests pass.", ("Ran it nearly nine in ten days",)),
    ("Cut scrap by 3/4.", ("Beat plan by three quarters running", "Grew three quarters in a row")),
    ("Cut scrap by 1/3.", ("Reduced a third vendor's scrap", "Improved it a third time", "One of three founders", "Moved it by a third of an inch")),
    ("Cut scrap by 2/3.", ("Moved it two thirds of a mile", "Won two of three-day events", "8 of 12")),
    ("Made it x8 faster.", ("Fitted a PCIe x8 card", "Bought x8 GPUs", "Bought x8 monitors", "PCIe x8", "Fitted an x8 slot")),
    ("Closed a 7-figure deal.", ("Set a 7-digit code", "Moved 2 million pounds of steel", "Served 2 million users")),
]


def written(line: str) -> list[str]:
    """A line as it's given, as a check reads it, and as an item of a list with another before it."""
    read = assay_text.matchable(line)
    return list(dict.fromkeys((line, read, f"- {read}", f"Built the lab\n- {read}\n- Kept it running", f"He said it. {read}")))


class FormsReadPast(unittest.TestCase):
    """A figure is judged by what it says however it's written: by the digits in it, or not at all, a made-up one passed."""

    @staticmethod
    def found(body: str, known: str, policy: Policy = EXACT) -> list[tuple[str, str]]:
        return [(f.kind, f.value) for f in numbers.number_findings(body, known, policy)]

    def test_one_no_source_gives_is_blocked_though_its_digits_are_somewhere(self):
        for line, kind, value, _given in FORMS:
            for body in written(line):
                with self.subTest(body):
                    self.assertIn((kind, value), self.found(body, ELSEWHERE))
                    self.assertTrue(numbers.number_errors("Draft", body, ELSEWHERE, "there"))

    def test_one_a_source_gives_in_any_form_isnt(self):
        for line, _kind, _value, given in FORMS:
            for known in given:
                for body, held in ((line, known), (assay_text.matchable(line), assay_text.matchable(known))):
                    with self.subTest(body, known=held):
                        # Any other number of the line is held, so only its figure is judged.
                        self.assertEqual(self.found(body, f"{held}. Two regions, twenty steps, 8 ways."), [])

    def test_one_in_ordinary_wording_is_blocked_though_its_digits_are_somewhere(self):
        for line, value in CLAIMED:
            for body in written(line):
                with self.subTest(body):
                    self.assertIn(value, [f.value for f in numbers.number_findings(body, DIGITS)])

    def test_every_line_is_held_by_itself(self):
        lines = [line for table in (FORMS, CLAIMED, HELD, TRUE) for line, *_ in table]
        codes = ("USD", "EUR", "GBP", "JPY", "SEK", "NZD", "CAD", "usd", "EUR ", "$", "€", "¥")
        lines += [f"Paid {code}{amount} there." for code in codes for amount in ("3.000.000", "9.000", "1.250", "900K", "2.4m", "3,000,000", "1O,OOO", "12_500")]
        for line in [*lines, *LOOKALIKES, "Made it 1O-fold.", "Made it 4O.5x.", "Made it ×1OO less.", "Made it x1O faster.", "Raised usd900k by 2/3rds.", "Paid USD 7_000 mm."]:
            for body in written(line):
                with self.subTest(body):
                    self.assertEqual(self.found(body, body), [])

    def test_a_source_that_plainly_gives_it_holds_it(self):
        for line, known in HELD:
            for body, held in ((line, known), (assay_text.matchable(line), assay_text.matchable(known))):
                with self.subTest(body, known=held):
                    self.assertEqual(self.found(body, f"{held}. {DIGITS}"), [])
                    if not re.search(r"\D\d\.\d{3}\.$", body):  # EUR9.000 is a 9 too, which is there.
                        self.assertTrue(self.found(body, DIGITS))

    def test_words_that_say_something_else_hold_none(self):
        for line, sources in GIVES_NONE:
            for known in sources:
                with self.subTest(line, known=known):
                    self.assertTrue(self.found(line, f"{known}. {DIGITS}"))

    def test_a_true_line_that_says_no_change_share_or_amount_is_read_by_its_digits(self):
        plain = dataclasses.replace(EXACT, forms=False)
        for line, known in TRUE:
            for body in written(line):
                with self.subTest(body):
                    self.assertEqual(self.found(body, f"{known}. {DIGITS}"), [])
                    self.assertEqual(numbers.quantities(body), numbers.quantities(body, plain))

    def test_a_policy_with_kinds_set_aside_reads_them_the_same(self):
        policy = Policy(set_aside=("year", "date", "day"))
        for line, kind, value, given in FORMS:
            with self.subTest(line):
                self.assertIn((kind, value), self.found(line, ELSEWHERE, policy))
                self.assertEqual(self.found(line, f"{given[0]}. Two regions, twenty steps, 8 ways.", policy), [])

    def test_each_one_knows_its_place(self):
        for line, _kind, _value, _given in FORMS:
            for q in numbers.quantities(line):
                with self.subTest(line, found=q.text):
                    self.assertEqual(line[q.start:q.end], q.text)
        self.assertEqual([q.text for q in numbers.quantities("Raised USD900K by ⅔ on 4O% and $3.000.000.")],
                         ["USD900K", "⅔", "4O%", "$3.000.000"])

    def test_a_figure_worked_out_from_two_others_is_still_blocked(self):
        for line, known in (("Cut the build time twentyfold.", "Cut the build time from 40 hours to 2 hours"), ("Made the build x2.5 faster.", "From 5 minutes to 2"),
                            ("2/3 of the fleet runs it.", "8 of 12 robots run it"), ("Cut it by ¾.", "From 40 minutes to 10")):
            with self.subTest(line):
                self.assertTrue(self.found(line, known))

    def test_the_same_shapes_saying_something_else_are_read_as_they_were(self):
        plain = dataclasses.replace(EXACT, forms=False)
        for line in LOOKALIKES:
            for body in written(line):
                with self.subTest(body):
                    # But for the other reading of a dot before three digits, which only another number can hold.
                    self.assertEqual([dataclasses.replace(q, also=()) for q in numbers.quantities(body)], numbers.quantities(body, plain))

    def test_a_dot_before_three_digits_is_read_both_ways(self):
        # 7.000 hours is 7,000 to some and 7 to others. It's blocked only when neither is held.
        for body in ("Ran it for 7.000 hours.", "Saved €7.000 a year."):
            with self.subTest(body):
                self.assertEqual(self.found(body, "Ran 8 benches."), [("number", "7")])
                self.assertEqual(self.found(body, "It came to 7,000."), [])
                self.assertEqual(self.found(body, "It came to 7 mm."), [])
        self.assertEqual(self.found("Measured 0.125 mm.", "Shipped 125 units."), [("number", "0.125")])
        # What a source writes with a dot is its decimal, so it holds no 7,000.
        for body in ("Ran it for 7,000 hours.", "Ran it for 7_000 hours."):
            self.assertEqual(self.found(body, "Milled to 7.000 mm."), [("number", "7000")])

    def test_a_share_is_held_by_the_percentage_it_rounds_to_and_no_other(self):
        self.assertEqual(self.found("Cut it by ¾.", "Cut it 75.0%"), [])
        for known in ("Cut it 74%", "Cut it 76%", "Cut it 75.4%", "Cut it 0.75 mm"):
            with self.subTest(known):
                self.assertEqual(self.found("Cut it by ¾.", known), [("multiple", "3/4")])
        self.assertEqual(self.found("Cut it by 1/3.", "Cut it 34%"), [("multiple", "1/3")])
        self.assertEqual(self.found("Raised it by 7/8.", "Raised it 87.5%"), [])

    def test_a_line_with_no_such_figure_gets_the_verdict_it_got(self):
        plain = dataclasses.replace(EXACT, forms=False)
        lines = list(dict.fromkeys([*LOOKALIKES, *EDGES, *(known for *_, given in FORMS for known in given), *(line for line, *_ in FORMS)]))
        before, now = ([numbers.evidence(known, policy=policy) for known in lines] for policy in (plain, EXACT))
        for body in lines:
            if any(q.also for q in numbers.quantities(body)):
                continue
            for known, was, is_now in zip(lines, before, now, strict=True):
                with self.subTest(body, known=known):
                    self.assertEqual(numbers.number_findings(body, is_now), numbers.number_findings(body, was, plain))

    def test_what_blocked_still_does(self):
        # Reading more in the evidence supports nothing but a figure written in one of these ways.
        for body, known in (("Made it 8x faster.", "Ran it 8 times."), ("Doubled sales.", "Raised sales 2x."), ("Closed a seven-figure deal.", "A $2.4M deal."),
                            ("Cut it by a third.", "Cut it 33%."), ("Won 3 awards.", "Raised two thirds of it, x2."), ("Made it 8x faster.", "Made it x8 faster on 8 rigs."),
                            ("Ran 40 benches.", "Used GPT 4O."), ("Ran 6 benches.", "Met EUR6 rules."), ("Raised $3M.", "Raised $3.000.000."), ("Grew sales 75%.", "Grew sales by three quarters.")):
            with self.subTest(body):
                self.assertTrue(self.found(body, known))

    def test_one_to_one_meetings_arent_the_number_one(self):
        for body in ("Ran weekly 1:1s.", "Ran weekly 1:1's.", "Ran weekly 1:1’s."):
            with self.subTest(body):
                self.assertEqual(self.found(body, "Ran meetings."), [])
        self.assertEqual(self.found("Mixed it 1:1 by weight.", "Mixed it."), [("number", "1"), ("number", "1")])
        self.assertEqual(self.found("Ran 11:1s.", "Ran it."), [("number", "11"), ("number", "1")])
        # They hold what they did, so a line that passed for them still does.
        self.assertEqual(self.found("Ran 1:1 meetings.", "Ran weekly 1:1s."), [])

    def test_the_measured_policy_reads_a_page_as_it_did(self):
        for line in ("Sales rose x8.", "2/3 of the fleet.", "A 7-figure sum.", "Sold 9_000."):
            with self.subTest(line):
                self.assertFalse(MEASURED.forms)
                self.assertNotIn("multiple", [q.kind for q in numbers.quantities(line, MEASURED)])

    def test_a_long_line_is_read_in_linear_time(self):
        for piece in ("2/3 of ", "9.000.000", "4O ", "1O", "O1", "x8 ", "1_000", "by about ", "7 figures ", "USD9", "8-times ", "1:1s ", "twenty-", "$1.000", "three quarters "):
            with self.subTest(piece):
                def took(size: int, piece: str = piece) -> float:
                    text = piece * size
                    runs = 1
                    while True:
                        start = time.process_time()
                        for _ in range(runs):
                            numbers.number_findings(text, text)
                        seconds = time.process_time() - start
                        if seconds >= 0.05:
                            return seconds / runs
                        runs *= 4
                # Four times the text takes four times as long, and sixteen if it's read quadratically. A computer others
                # share may slow for a moment, so it's timed again before that's said.
                self.assertTrue(any(took(1600) < 9 * took(400) for _ in range(5)))
