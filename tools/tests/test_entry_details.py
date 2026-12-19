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
        found = entry_details.judge("", "", "Arms That Learn to Grasp in the Warehouse", ARTICLE)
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


ABSTRACT = """Gratitude in adolescents: a cohort study
Jane Roe and Al Poe
Abstract. We followed 400 adolescents for two years and measured gratitude, well-being and social support in the
classroom. Older adults were not studied. A randomized trial of interventions is left for later work. """ + "Filler text. " * 400 + """
References
Long, A., and B. White. 2020. Deep grasping for mobile manipulators. Robotics Letters 4: 1-9.
"""


class TitlesAsFilingsGiveThem(unittest.TestCase):
    """Shapes a real reference list gives that the source does hold (everything here is made up): a Chinese title, which
    a PDF's text spaces differently and writes with no spaces between words; a translation in brackets after it; and a
    filing described by its form, whose cover gives the same words in another order. A title the source doesn't hold
    still fails."""

    def verdicts(self, title, text):
        return [(f.verdict, f.part) for f in entry_details.judge("", "", title, text) if f.part == "title"]

    def test_a_chinese_title_is_found_whatever_the_spacing(self):
        text = "示例科技股份有限公司2025 年年度报告\n公司代码：600000 公司简称：示例科技\n 2025 年年度报告\n" + "正文。" * 50
        self.assertEqual(self.verdicts("2025年年度报告", text), [])
        self.assertEqual(self.verdicts("2025年年度报告摘要 [2025 Annual Report Summary]", text.replace("年度报告", "年度报告摘要")), [])

    def test_a_translation_in_brackets_after_the_title_is_set_aside(self):
        text = "首页 > 新闻\n成立5年营收破百亿，示例厂商捐1亿元\n第一财经 2026-01-29\n" + "正文。" * 50
        self.assertEqual(self.verdicts("成立5年营收破百亿，示例厂商捐1亿元 [Revenue Tops 10 Billion Yuan Five Years after Founding]",
                                       text), [])

    def test_a_filing_described_by_its_form_is_a_warning(self):
        text = ("UNITED STATES SECURITIES AND EXCHANGE COMMISSION\nFORM 10-K\nANNUAL REPORT PURSUANT TO SECTION 13 OR 15(d) "
                "OF THE SECURITIES EXCHANGE ACT OF 1934\nFor the fiscal year ended December 31, 2025\nNorthbridge Robotics, Inc.\n"
                + "Body text. " * 300)
        found = entry_details.judge("Northbridge Robotics, Inc.", "",
                                    "Annual Report on Form 10-K for the Fiscal Year Ended December 31, 2025", text)
        self.assertEqual([(f.verdict, f.part) for f in found if f.part == "title"],
                         [(entry_details.WARN, "title")])

    def test_a_title_the_source_doesnt_hold_still_fails(self):
        text = "Example Report 2024 - Just Released! Latest Trends\nAM Exceeds $20 Billion\n" + "Body text. " * 300
        self.assertEqual(self.verdicts("Example Report Shows Metal Growth in New Report", text),
                         [(entry_details.FAIL, "title")])
        self.assertEqual(self.verdicts("另一份完全不同的报告", "示例科技股份有限公司2025 年年度报告" + "正文。" * 50),
                         [(entry_details.FAIL, "title")])


class TitlesHeldToTheirBounds(unittest.TestCase):
    """Round 4 review: a title in Chinese is found with no spaces, but not inside a longer one, not as a Latin word's
    tail, and not from a translation alone; a filing described by its form warns only on its own company's cover."""

    def verdicts(self, title, text, author=""):
        return [(f.verdict, f.part, f.item) for f in entry_details.judge(author, "", title, text) if f.part == "title"]

    def test_a_chinese_title_inside_a_longer_one_isnt_a_pass(self):
        text = "示例科技股份有限公司\n2025 年半年度报告摘要\n" + "正文。" * 50
        self.assertNotEqual(self.verdicts("2025年年度报告摘要", text.replace("2025 年", "")), [])
        self.assertNotEqual(self.verdicts("年度报告摘要", text), [])

    def test_a_short_or_mixed_title_isnt_found_inside_other_words(self):
        self.assertEqual([v for v, _, _ in self.verdicts("AI 报告 [AI report]", "Thai报告 " + "正文。" * 50)], ["fail"])
        self.assertEqual([v for v, _, _ in self.verdicts("报告", "会议通知\n关于报告的说明 " + "正文。" * 50)], ["fail"])

    def test_a_translation_alone_doesnt_make_a_title_chinese(self):
        self.assertEqual([v for v, _, _ in self.verdicts("Port Authority [港务局]",
                                                           "The airport authority annual review. " + "Body. " * 50)], ["fail"])

    def test_a_warning_names_the_title_as_the_entry_gives_it(self):
        title = "拓竹营收破百亿捐款 [Revenue tops]"
        found = self.verdicts(title, "正文。" * 2000 + "拓竹营收破百亿捐款\n")
        self.assertEqual(found, [(entry_details.WARN, "title", title)])

    COVER = ("UNITED STATES SECURITIES AND EXCHANGE COMMISSION\nFORM 10-K\nANNUAL REPORT PURSUANT TO SECTION 13 OR 15(d) "
             "OF THE SECURITIES EXCHANGE ACT OF 1934\nFor the fiscal year ended December 31, 2025\nCommission File Number "
             "001-00000\nOther Example Corp.\n(Exact name of registrant as specified in its charter)\n" + "Body text. " * 300)
    TITLE = "Annual Report on Form 10-K for the Fiscal Year Ended December 31, 2025"

    def test_a_filing_on_another_companys_cover_fails(self):
        self.assertEqual([v for v, _, _ in self.verdicts(self.TITLE, self.COVER, "Acme Robotics, Inc.")], ["fail"])
        self.assertEqual([v for v, _, _ in self.verdicts(self.TITLE, self.COVER, "Other Example Corp.")], ["warn"])

    def test_a_filing_for_another_year_fails(self):
        cover = self.COVER.replace("December 31, 2025", "June 30, 2025") + " aggregate market value as of December 31, 2025"
        self.assertEqual([v for v, _, _ in self.verdicts(self.TITLE, cover, "Other Example Corp.")], ["fail"])


class CoversAsFilingsWriteThem(unittest.TestCase):
    """Round 5 review: the cover rule binds to the company and the period without failing the ways an entry writes them."""

    COVER = ("UNITED STATES SECURITIES AND EXCHANGE COMMISSION\nFORM 10-K\n(Mark One)\nANNUAL REPORT PURSUANT TO SECTION 13 "
             "OR 15(d) OF THE SECURITIES EXCHANGE ACT OF 1934\nFor the fiscal year ended December 31, 2025\nOR\nTRANSITION "
             "REPORT PURSUANT TO SECTION 13 OR 15(d)\nCommission File Number 001-00000\nNORTHBRIDGE ROBOTICS, INC.\n"
             "(Exact name of registrant as specified in its charter)\n" + "Body text. " * 300)

    def verdict(self, author, title, cover=COVER):
        return [f.verdict for f in entry_details.judge(author, "", title, cover) if f.part == "title"]

    def test_the_ways_an_entry_writes_the_company_and_period_warn(self):
        for author, title in (("Northbridge Robotics Incorporated", "Annual Report on Form 10-K for the Fiscal Year Ended December 31, 2025"),
                              ("Northbridge Robotics, Inc.", "Annual Report on Form 10-K for the Fiscal Year Ended 31 December 2025"),
                              ("Northbridge Robotics, Inc.", "Annual Report on Form 10-K for the Fiscal Year Ended December 2025"),
                              ("Northbridge Robotics, Inc.", "Annual Report on Form 10-K for the Fiscal Year Ended 2025"),
                              ("Northbridge Robotics, Inc.", "Form 10-K for the Fiscal Year Ended December 31, 2025: Northbridge Robotics"),
                              ("U.S. Securities and Exchange Commission",
                               "Northbridge Robotics Annual Report on Form 10-K for the Fiscal Year Ended December 31, 2025")):
            with self.subTest(author=author, title=title):
                self.assertEqual(self.verdict(author, title), [entry_details.WARN])

    def test_another_period_on_the_cover_fails(self):
        for title in ("Annual Report on Form 10-K for the Fiscal Year Ended December 31, 2024",
                      "Annual Report on Form 10-K for the Fiscal Year Ended June 30, 2025"):
            with self.subTest(title=title):
                self.assertEqual(self.verdict("Northbridge Robotics, Inc.", title), [entry_details.FAIL])
        # A date the cover gives elsewhere than as the period it ends isn't that period.
        cover = self.COVER.replace("For the fiscal year ended December 31, 2025",
                                   "For the quarterly period ended June 30, 2025\nas of September 30, 2025")
        self.assertEqual(self.verdict("Northbridge Robotics, Inc.",
                                      "Quarterly Report on Form 10-Q for the Quarterly Period Ended September 30, 2025",
                                      cover.replace("FORM 10-K", "FORM 10-Q")), [entry_details.FAIL])

    def test_an_aggregator_author_and_a_title_naming_no_company_fails(self):
        self.assertEqual(self.verdict("U.S. Securities and Exchange Commission",
                                      "Annual Report on Form 10-K for the Fiscal Year Ended December 31, 2025"), [entry_details.FAIL])

    def test_a_chinese_title_inside_a_longer_one_spaced_a_character_apart_isnt_a_pass(self):
        text = "示 例 科 技 2025 年 半 年 度 报 告 摘 要\n" + "正文。" * 50
        self.assertEqual(self.verdict("", "年度报告摘要", text), [entry_details.WARN])
        self.assertEqual(self.verdict("", "2025年半年度报告摘要", text), [])


class FoundInReview(unittest.TestCase):
    """What adversarial review and QA found."""

    def test_the_article_title_is_read_before_the_journal_in_italics(self):
        self.assertEqual(entry_details.title_of("Kim, S. 2019. Gratitude at work. *Fictional Journal of Psychology* 4 (1): 1–9.", "2019"),
                         "Gratitude at work")
        self.assertEqual(entry_details.title_of("Northbridge Robotics. 2026. *Annual Report 2025.*", "2026"), "Annual Report 2025")
        self.assertEqual(entry_details.title_of('Roe, Jane. 2024. "Arms That Learn." *Journal of Robots* 3 (1).', "2024"), "Arms That Learn")
        self.assertEqual(entry_details.title_of("Data Office. n.d. Prices.", "n.d"), "")

    def test_a_same_topic_title_whose_words_are_scattered_fails(self):
        for title in ["Gratitude and well-being in older adults: a randomized trial",
                      "A meta-analysis of gratitude interventions in older adults"]:
            with self.subTest(title=title):
                self.assertEqual([(f.verdict, f.part) for f in entry_details.judge("", "", title, ABSTRACT)], [("fail", "title")])

    def test_a_title_found_only_far_from_the_start_warns(self):
        found = entry_details.judge("", "", "Deep grasping for mobile manipulators", ABSTRACT)
        self.assertEqual([(f.verdict, f.part) for f in found], [("warn", "title")])
        self.assertIn("far from its start", found[0].detail)
        self.assertEqual(entry_details.judge("", "", "Gratitude in adolescents", ABSTRACT), [])

    def test_a_placeholder_page_isnt_judged_as_the_work(self):
        found = entry_details.judge("Roe, J.", "2024", "Arms That Learn", "Just a moment... Enable JavaScript and cookies to continue")
        self.assertEqual([(f.verdict, f.part) for f in found], [("warn", "source")])

    def test_a_compound_broken_at_a_line_end_is_read_either_way(self):
        text = "Self-\nreport measures of machine-\nlearning use, and the ware-\nhouse."
        self.assertEqual(entry_details.judge("", "", "Self-report measures of machine-learning use", text), [])
        self.assertEqual(entry_details.judge("", "", "The warehouse", text), [])

    def test_et_al_and_full_given_names_after_an_ampersand(self):
        self.assertEqual(entry_details.surnames("Lin, F., et al."), ["Lin"])
        self.assertEqual(entry_details.surnames("Roe, Jane, et al."), ["Roe"])
        self.assertEqual(entry_details.surnames("Roe, Jane, & Poe, Al"), ["Roe", "Poe"])
        self.assertEqual(entry_details.surnames("King, Martin L., Jr."), ["King"])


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

    def test_a_doi_is_matched_in_any_case(self):
        self.keep("https://doi.org/10.5555/SAV.2020", "Unrelated page about ships, 2019.")
        (self.ws.root / "report" / "references.md").write_text(
            "# References\n\n- Sav, A. 2020. *Gratitude at Sea.* https://doi.org/10.5555/sav.2020.\n", encoding="utf-8")
        self.draft("Sailors were grateful (Sav 2020).\n")
        found = [(r.verdict, r.item) for r in self.results() if r.check == "entry details" and r.verdict != proof.PASS]
        self.assertIn(("fail", "Sav, A 2020: Gratitude at Sea"), found)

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
