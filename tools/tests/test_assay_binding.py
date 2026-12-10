"""Binding each figure to the fact it comes from: a number in the evidence approves it only where the text cites a
fact that holds it, at the same scale."""
import unittest

import support  # noqa: F401

from assay import binding, factbank, numbers
from assay.numbers import Policy

FACTS = """# Facts

## Work
- Hardware-in-the-loop bench with 212 automated tests, run on every merge {#hil-bench}
- Managed a team of 7 firmware and test engineers {#team}
- Budget of $3M for the test lab {#lab}
- Software lead on 3 robot launches
- A fact with no id but an id-like word {#}

## Do not use
- Project 900 {#secret}
"""


class FactIds(unittest.TestCase):
    def test_each_id_names_its_line_without_the_id(self):
        ids = binding.fact_ids(FACTS)
        self.assertEqual(ids["hil-bench"], "- Hardware-in-the-loop bench with 212 automated tests, run on every merge")
        self.assertEqual(set(ids), {"hil-bench", "team", "lab"})

    def test_a_fact_under_do_not_use_has_no_id_to_cite(self):
        self.assertNotIn("secret", binding.fact_ids(FACTS))

    def test_an_id_used_twice_is_named(self):
        self.assertEqual(binding.duplicate_ids("- One {#team}\n- Another {#team}\n"), ["team"])

    def test_ids_are_read_whatever_the_line_endings(self):
        text = "- Led the team {#q3-team}\r\n- Shipped it\r\n"
        self.assertNotIn("3", factbank.claimable(text))
        self.assertEqual(binding.fact_ids(text), {"q3-team": "- Led the team"})

    def test_ids_approve_nothing_as_evidence(self):
        text = "- Shipped it {#launch-12}\n"
        self.assertNotIn("12", factbank.claimable(text))
        self.assertNotIn("launch", factbank.claimable(text))
        self.assertEqual(numbers.number_errors("Draft", "Launched 12 robots", factbank.claimable(text), "missing"),
                         ["Draft has numbers missing: 12"])


class Unbound(unittest.TestCase):
    def facts(self, *names):
        ids = binding.fact_ids(FACTS)
        return [ids[name] for name in names]

    def test_a_figure_its_cited_fact_holds_is_bound(self):
        self.assertEqual(binding.unbound("Built a bench with 212 automated tests.", self.facts("hil-bench")), [])

    def test_a_real_number_cited_for_the_wrong_claim_is_not(self):
        found = binding.unbound("Managed a team of 212 engineers.", self.facts("team"))
        self.assertEqual([(f.check, f.value, f.text) for f in found], [("binding", "212", "212")])

    def test_with_nothing_cited_every_figure_is_unbound(self):
        found = binding.unbound("Led 7 engineers and 3 launches.", [])
        self.assertEqual([f.value for f in found], ["7", "3"])

    def test_scale_is_kept(self):
        self.assertEqual(binding.unbound("Ran a $3M lab.", self.facts("lab")), [])
        self.assertEqual([f.value for f in binding.unbound("Ran a $3 lab.", self.facts("lab"))], ["3"])

    def test_one_of_several_cited_facts_is_enough(self):
        self.assertEqual(binding.unbound("Led 7 engineers who wrote 212 tests.", self.facts("team", "hil-bench")), [])

    def test_a_policy_can_leave_years_uncited(self):
        policy = Policy(set_aside=("year", "date", "day"))
        self.assertEqual(binding.unbound("Joined in 2017 and led 7 engineers.", self.facts("team"), policy), [])
        self.assertEqual([f.value for f in binding.unbound("Joined in 2017.", [])], ["2017"])

    def test_the_text_and_place_of_each_figure_are_given(self):
        passage = "Cut boot time 42%."
        found = binding.unbound(passage, [])[0]
        self.assertEqual(passage[found.start:found.end], found.text)


if __name__ == "__main__":
    unittest.main()
