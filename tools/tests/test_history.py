"""Tests for what changed since the last run: each run's findings are kept, and the next says what's new, fixed and
unchanged, listing the new ones first."""
import os
import shutil
import sqlite3
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, run_cli

from drillcore import history, sourcedb, workspace


def found(*names):
    return [history.Finding(history.fingerprint("check", name), f"  {name}") for name in names]


class Compare(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)

    def test_a_first_run_has_nothing_to_compare_with(self):
        changes = history.compare(self.con, "check", found("a", "b"))
        self.assertTrue(changes.first)
        self.assertIn("first run", changes.summary())

    def test_new_fixed_and_unchanged_are_told_apart(self):
        history.compare(self.con, "check", found("a", "b"))
        changes = history.compare(self.con, "check", found("b", "c"))
        self.assertEqual((changes.new, changes.unchanged, changes.fixed), ([1], [0], ["  a"]))
        self.assertTrue(changes.summary().startswith("1 new, 1 unchanged, 1 fixed since the last run"))

    def test_the_same_finding_twice_counts_twice(self):
        history.compare(self.con, "check", found("a"))
        changes = history.compare(self.con, "check", found("a", "a"))
        self.assertEqual((changes.new, changes.unchanged), ([1], [0]))

    def test_fixed_findings_sharing_an_identity_are_each_named(self):
        # #75: two figures of one note, the same number and status on two lines, are one identity twice. Fixed, each
        # is named as the last run listed it, not the first of them twice.
        two = [history.Finding("a", "  note:4 a"), history.Finding("a", "  note:9 a")]
        history.compare(self.con, "figures", two)
        self.assertEqual(history.compare(self.con, "figures", []).fixed, ["  note:4 a", "  note:9 a"])

    def test_the_fixed_one_of_two_is_the_one_this_run_doesnt_list(self):
        two = [history.Finding("a", "  note:4 a"), history.Finding("a", "  note:9 a")]
        history.compare(self.con, "figures", two)
        self.assertEqual(history.compare(self.con, "figures", two[1:]).fixed, ["  note:4 a"])

    def test_each_command_is_compared_with_its_own_last_run(self):
        history.compare(self.con, "check", found("a"))
        self.assertTrue(history.compare(self.con, "figures", found("a")).first)
        self.assertEqual(history.compare(self.con, "check", found("a")).unchanged, [0])

    def test_only_the_last_few_runs_are_kept(self):
        for _ in range(history.KEEP + 5):
            history.compare(self.con, "check", found("a"))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM runs").fetchone()[0], history.KEEP)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM run_findings").fetchone()[0], history.KEEP)

    def test_the_report_lists_new_first_and_counts_the_unchanged_unless_asked(self):
        history.compare(self.con, "check", found("a", "b"))
        findings = found("b", "c")
        changes = history.compare(self.con, "check", findings)
        said: list[str] = []
        history.report(changes, findings, False, said.append)
        self.assertEqual(said, ["New since the last run (1):", "  c", "1 finding, unchanged since the last run, isn't listed; --all lists it.",
                                "Fixed since the last run (1):", "  a"])
        said.clear()
        history.report(changes, findings, True, said.append)
        self.assertEqual(said[2:4], ["Unchanged since the last run (1):", "  b"])


class Example(unittest.TestCase):
    """A copy of the example, its sources fetched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / "ws"
        shutil.copytree(CODE_ROOT / "example", self.root, ignore=shutil.ignore_patterns("data"))
        ws = workspace.Workspace(self.root, "test")
        con = sourcedb.connect(ws)
        self.addCleanup(con.close)
        page = b"<p>Revenue 551.1 against 572.5, margin 41.2% and 44.9%, staff 1,757 and 1,820, research $77.3 million.</p>"
        sourcedb.record_sources(ws, con)
        sourcedb.fetch(ws, con, get=lambda url: (200, "text/html", url, page, None), say=lambda _: None)

    def cli(self, *argv):
        with mock.patch.dict(os.environ, {"DRILLCORE_HOME": str(self.root)}):
            return run_cli(*argv)


class Commands(Example):
    """`figures` and `assay` on a copy of the example, run twice."""

    def test_figures_lists_a_finding_once_then_counts_it_as_unchanged(self):
        out, _, _ = self.cli("figures")
        self.assertIn("not found [S1] 999.9", out)
        self.assertIn("first run recorded", out)
        out, _, _ = self.cli("figures")
        self.assertNotIn("not found [S1] 999.9", out)
        self.assertRegex(out, r"unchanged since the last run (isn't|aren't) listed")
        out, _, _ = self.cli("figures", "--all")
        self.assertIn("not found [S1] 999.9", out)

    def test_rewording_a_line_leaves_its_finding_unchanged(self):
        self.cli("figures")
        note = self.root / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8").replace("A figure no source holds", "A figure that no source holds"),
                        encoding="utf-8")
        out, _, _ = self.cli("figures")
        self.assertRegex(out, r"0 new, \d+ unchanged, 0 fixed")

    def test_a_converted_figure_is_left_to_arithmetic(self):
        note = self.root / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8").replace(
            "- Research spending", "- Revenue in dollars: $76.0M (RMB 551.1M at 7.25) (S1).\n- Research spending"), encoding="utf-8")
        out, _, _ = self.cli("figures", "--all")
        self.assertNotIn(" 76.0 ", out)

    def test_a_fixed_figure_is_named_as_fixed(self):
        self.cli("figures")
        note = self.root / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8").replace("- A figure no source holds: $999.9M (S1).\n", ""), encoding="utf-8")
        out, _, _ = self.cli("figures")
        self.assertIn("Fixed since the last run", out)
        self.assertIn("999.9", out)

    def test_a_finding_waived_since_the_last_run_is_not_called_fixed(self):
        self.cli("figures")
        (self.root / "checks" / "waivers.csv").write_text(
            "check,note_file,line_no,item,reason,accepted_by,accepted_on\n"
            "figures,01_northbridge.md,,999.9,Confirmed by phone,A. Researcher,2026-11-11\n", encoding="utf-8")
        out, _, _ = self.cli("figures")
        self.assertNotIn("Fixed since the last run", out)
        self.assertIn("waived [S1] 999.9", out)
        self.assertRegex(out, r"0 new, \d+ unchanged, 0 fixed")

    def test_assay_compares_each_draft_with_its_own_last_judging(self):
        out, _, code = self.cli("assay")
        self.assertEqual(code, 1)
        self.assertIn("'sixty'", out)
        out, _, code = self.cli("assay")
        self.assertEqual(code, 1)
        self.assertNotIn("'sixty'", out)
        self.assertIn("01_northbridge.md: FAIL", out)
        self.assertIn("0 new,", out)
        out, _, _ = self.cli("assay", "--all")
        self.assertIn("'sixty'", out)


class RerunsSayWhatTheyHide(Example):
    """#23: a rerun that fails says how many failures it isn't listing, and each group it prints has a heading of its own."""

    def test_the_hidden_count_names_its_kinds(self):
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        findings = [history.Finding("a", "  a", "failure"), history.Finding("b", "  b", "failure"),
                    history.Finding("c", "  c", "warning")]
        history.compare(con, "check", findings)
        changes = history.compare(con, "check", findings)
        said: list[str] = []
        history.report(changes, findings, False, said.append)
        self.assertEqual(said, ["2 failures and 1 warning, unchanged since the last run, aren't listed; --all lists them."])

    def test_a_failing_rerun_of_check_says_how_many_failures_it_hides(self):
        self.cli("check")
        out, _, code = self.cli("check")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"\d+ failures?\b[^\n]*unchanged since the last run, (isn't|aren't) listed; --all lists (it|them)")

    def test_warnings_have_a_heading_of_their_own_after_fixed(self):
        note = self.root / "research" / "01_northbridge.md"
        # A Sources entry nothing cites is a warning on every run.
        note.write_text(note.read_text(encoding="utf-8") + "- **S9.** Uncited. https://example.com/uncited.html\n", encoding="utf-8")
        self.cli("check")
        note.write_text(note.read_text(encoding="utf-8").replace("- A figure no source holds: $999.9M (S1).\n", ""), encoding="utf-8")
        out, _, _ = self.cli("check")
        lines = out.splitlines()
        self.assertIn("Fixed since the last run (1):", lines)
        after_fixed = lines[lines.index("Fixed since the last run (1):") + 1:]
        warnings = [at for at, line in enumerate(after_fixed) if line.lstrip().startswith("WARNING")]
        heading = [at for at, line in enumerate(after_fixed) if line.startswith("Warnings (")]
        self.assertTrue(warnings, out)
        self.assertTrue(heading and heading[0] < warnings[0], out)

    def test_waived_figures_have_a_heading_of_their_own(self):
        self.cli("figures")
        (self.root / "checks" / "waivers.csv").write_text(
            "check,note_file,line_no,item,reason,accepted_by,accepted_on\n"
            "figures,01_northbridge.md,,999.9,Confirmed by phone,A. Researcher,2026-11-11\n", encoding="utf-8")
        lines = self.cli("figures")[0].splitlines()
        waived = [at for at, line in enumerate(lines) if " waived [" in line]
        self.assertTrue(waived)
        self.assertEqual(lines[waived[0] - 1], f"Waived ({len(waived)}):")

    def test_a_failing_rerun_of_assay_says_what_it_hides(self):
        self.cli("assay")
        out, _, code = self.cli("assay")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"\d+ failures?\b[^\n]*unchanged since the last run, (isn't|aren't) listed")


if __name__ == "__main__":
    unittest.main()
