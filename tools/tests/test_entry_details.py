"""Tests for holding a reference entry to the source at its address: its title, authors and year. Every entry, page and
name here is made up; nothing reaches the network."""
import unittest

from support import CODE_ROOT  # noqa: F401  (sets up the throwaway workspace before drillcore is imported)

from drillcore import citations, entry_details, proof, research, sourcedb
from test_proof import ANNUAL, Proofed

PAGE = """Northbridge Robotics plc
Annual Report 2025
Published 14 March 2026. Revenue was $551.1 million.
"""
ARTICLE = """Journal of Robots, volume 3, issue 1 (2024)
Arms That Learn: Grasping in the Warehouse
Jane Roe, Al Poe and Bo Coe
Abstract. We study arms.
"""


class Judging(unittest.TestCase):
    def judged(self, author: str, year: str, title: str, text: str) -> list[tuple[str, str]]:
        return [(f.verdict, f.part) for f in entry_details.judge(author, year, title, text)]

    def test_an_entry_that_matches_its_source_finds_nothing(self):
        self.assertEqual(self.judged("Roe, Jane, Al Poe, and Bo Coe", "2024", "Arms That Learn", ARTICLE), [])
        self.assertEqual(self.judged("Northbridge Robotics", "2025a", "Annual Report 2025.", PAGE), [])

    def test_a_title_read_across_case_punctuation_accents_and_line_breaks_matches(self):
        self.assertEqual(self.judged("", "", "Arms that learn — grasping in the warehouse", ARTICLE.replace("Warehouse", "Ware-\nhouse")), [])
        self.assertEqual(self.judged("", "", "Café robots", "the CAFE\nROBOTS report"), [])

    def test_a_title_nowhere_in_the_source_fails(self):
        found = entry_details.judge("Roe, Jane", "2024", "Deep Grasping for Mobile Manipulators", ARTICLE)
        self.assertEqual([(f.verdict, f.part) for f in found], [("fail", "title")])
        self.assertIn("may name another work, or one that doesn't exist", found[0].detail)

    def test_a_title_whose_words_are_there_but_not_as_written_warns(self):
        found = entry_details.judge("", "", "Warehouse Arms That Grasp", ARTICLE)
        self.assertEqual([(f.verdict, f.part) for f in found], [("warn", "title")])

    def test_a_surname_or_year_the_source_lacks_warns_and_given_names_arent_judged(self):
        found = entry_details.judge("Roe, Jane, Al Poe, and Ed Doe", "2019", "Arms That Learn", ARTICLE)
        self.assertEqual([(f.verdict, f.part, f.item) for f in found], [("warn", "author", "Doe"), ("warn", "year", "2019")])
        # "Roe, Jonas": Jonas isn't in the source, but only the surname is held.
        self.assertEqual(self.judged("Roe, Jonas", "2024", "Arms That Learn", ARTICLE), [])

    def test_an_organisation_is_held_whole_and_a_short_surname_whole_word(self):
        self.assertEqual(self.judged("Harbor Arms Ltd.", "", "", PAGE), [("warn", "author")])
        self.assertEqual(self.judged("Coe, Bo", "", "", "Coefficients of robots"), [("warn", "author")])

    def test_no_date_and_an_unread_title_arent_judged(self):
        self.assertEqual(self.judged("", "n.d.-a", "", ARTICLE), [])
        self.assertEqual(self.judged("", "2024b", "", ARTICLE), [])

    def test_surnames_of_the_usual_shapes(self):
        self.assertEqual(entry_details.surnames("Thomas, Douglas S., and Stanley W. Gilbert"), ["Thomas", "Gilbert"])
        self.assertEqual(entry_details.surnames("Roe, Jane, Al Poe, and Bo Coe"), ["Roe", "Poe", "Coe"])
        self.assertEqual(entry_details.surnames("Roe, J., & Poe, A."), ["Roe", "Poe"])
        self.assertEqual(entry_details.surnames("Northbridge Robotics"), [])
        self.assertEqual(entry_details.surnames("Acme, Inc."), [])


class InProof(Proofed):
    def keep(self, url: str, text: str) -> None:
        sourcedb.keep_text(self.con, url, sourcedb.Extracted(None, text, "html"))
        self.con.commit()

    def test_a_reference_whose_title_isnt_at_its_address_fails_and_one_that_is_passes(self):
        self.keep(ANNUAL, PAGE)
        self.keep("https://example.com/northbridge/orders.html", "Northbridge Robotics. Press release, 2025. New orders.")
        self.draft("Revenue fell (Northbridge Robotics 2025a). Orders rose (Northbridge Robotics 2025b).\n")
        self.assertEqual(self.found("entry details"), [])
        self.keep(ANNUAL, "Harbor Arms Ltd. Annual Report 2024. Revenue was $551.1 million.")
        found = [(r.file, r.line, r.verdict, r.item) for r in self.results() if r.check == "entry details" and r.verdict != proof.PASS]
        self.assertEqual(found, [("references.md", 4, "warn", "Northbridge Robotics 2025a: Northbridge Robotics"),
                                 ("references.md", 4, "warn", "Northbridge Robotics 2025a: 2025")])
        self.keep(ANNUAL, "Harbor Arms Ltd. Quarterly update. Revenue was $551.1 million in 2025 at Northbridge Robotics.")
        found = [(r.verdict, r.item, r.detail) for r in self.results() if r.check == "entry details" and r.verdict != proof.PASS]
        self.assertEqual([(verdict, item) for verdict, item, _ in found], [("fail", "Northbridge Robotics 2025a: Annual Report")])
        self.assertIn(ANNUAL, found[0][2])

    def test_an_address_that_answered_not_found_warns(self):
        self.con.execute("INSERT INTO fetches(url, http_status, error) VALUES (?, 404, 'HTTP 404')",
                         ("https://example.com/northbridge/orders.html",))
        self.con.commit()
        self.draft("Orders rose (Northbridge Robotics 2025b).\n")
        found = [(r.verdict, r.item, r.detail) for r in self.results() if r.check == "entry details" and r.verdict != proof.PASS]
        self.assertEqual([(verdict, item) for verdict, item, _ in found], [("warn", "Northbridge Robotics 2025b")])
        self.assertIn("404", found[0][2])

    def test_an_entry_with_no_stored_source_isnt_judged(self):
        self.draft("Arms learn (Roe et al. 2024).\n")
        self.assertEqual(self.found("entry details"), [])

    def results(self):
        return proof.proof(self.ws, self.con)


class InTheNotes(Proofed):
    def test_a_sources_entry_whose_title_isnt_in_its_page_is_a_warning(self):
        sourcedb.keep_text(self.con, ANNUAL, sourcedb.Extracted(None, "Harbor Arms. Quarterly update for 2026.", "html"))
        self.con.commit()
        found = [f for f in citations.check(self.ws, self.con) if f.kind == "entry_mismatch"]
        self.assertEqual([(f.note, f.severity, f.key) for f in found][:1], [("01_northbridge.md", "warning", "S1")])
        self.assertTrue(any("Annual Report 2025" in f.message for f in found))
        self.assertEqual(research.VERDICT["entry_mismatch"], research.WARN)

    def test_a_sources_entry_that_matches_its_page_finds_nothing(self):
        sourcedb.keep_text(self.con, ANNUAL, sourcedb.Extracted(None, PAGE, "html"))
        self.con.commit()
        found = [f for f in citations.check(self.ws, self.con) if f.kind == "entry_mismatch" and f.key == "S1"]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
