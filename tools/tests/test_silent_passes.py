"""Runs that used to pass, or say nothing, when there was nothing behind them: `check` with no notes or nothing to judge,
a `search` of an index older than the text, and commands with nothing to work on. Every workspace here is a throwaway."""
import os
import re
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from support import CODE_ROOT, WORKSPACE, run_cli

from drillcore import identity, settings


class Workspaces(unittest.TestCase):
    """Each test gets a copy of the example workspace of its own, named by the environment variable."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        # Resolved, as the workspace resolves it: on Windows the temporary folder can be given in its short form.
        self.root = Path(folder.name).resolve() / "workspace"
        shutil.copytree(WORKSPACE, self.root, ignore=shutil.ignore_patterns("data"))
        (self.root / "data").mkdir()
        patch = mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)

    def note(self, name: str, text: str) -> None:
        (self.root / "research" / name).write_text(text, encoding="utf-8")


class CheckWithNothingToJudge(Workspaces):
    def test_no_notes_at_all_fails_and_says_where_it_looked(self):
        for note in (self.root / "research").glob("*.md"):
            note.unlink()
        out, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("There are no notes in", err)
        self.assertIn(str(self.root / "research"), err)

    def test_a_notes_folder_that_isnt_there_fails(self):
        config = self.root / identity.CONFIG
        config.write_text(config.read_text(encoding="utf-8").replace('folder = "research"', 'folder = "reserch"'), encoding="utf-8")
        _, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("There are no notes in", err)

    def test_notes_with_no_claim_to_judge_fail(self):
        for note in (self.root / "research").glob("*.md"):
            note.unlink()
        self.note("01_plain.md", "# Plain\n\nA note with prose and nothing to hold to a source.\n")
        _, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("Nothing in the notes was judged against a source", err)


class SearchOfAStaleIndex(Workspaces):
    """A search reads text loaded since the last `index`, and says it built the index again to do so."""

    def load(self, url: str, text: str) -> None:
        import contextlib

        from drillcore import sourcedb, workspace
        with contextlib.closing(sourcedb.connect(workspace.find())) as con:
            sourcedb.keep_text(con, url, sourcedb.Extracted(None, text, "html"))
            con.commit()

    def test_search_before_the_first_index_finds_what_was_loaded(self):
        self.load("https://example.com/a.html", "Orders were 386,154 units.")
        out, err, code = run_cli("search", "386,154")
        self.assertEqual(code, 0)
        self.assertIn("1 document(s) matched", out)
        self.assertIn("was built first", err)

    def test_search_after_new_text_finds_it(self):
        self.load("https://example.com/a.html", "Orders were 386,154 units.")
        run_cli("index")
        self.load("https://example.com/b.html", "Staff were 1,757 at year end.")
        out, err, _ = run_cli("search", "1,757")
        self.assertIn("1 document(s) matched", out)
        self.assertIn("was built first", err)

    def test_text_replaced_in_place_is_searched_as_it_is_now(self):
        self.load("https://example.com/a.html", "Orders were 386,154 units.")
        run_cli("index")
        self.load("https://example.com/a.html", "Orders were 999,999 units.")
        out, _, _ = run_cli("search", "386,154")
        self.assertIn("0 document(s) matched", out)
        out, _, _ = run_cli("search", "999,999")
        self.assertIn("1 document(s) matched", out)

    def test_search_of_an_empty_index_fails(self):
        run_cli("index")
        _, err, code = run_cli("search", "anything")
        self.assertEqual(code, 1)
        self.assertIn("no text to search yet", err)

    def test_a_current_index_isnt_built_again(self):
        self.load("https://example.com/a.html", "Orders were 386,154 units.")
        run_cli("index")
        out, err, _ = run_cli("search", "386,154")
        self.assertIn("1 document(s) matched", out)
        self.assertNotIn("was built first", err)


class NothingToDo(Workspaces):
    """One rule for a command with nothing to work on: it exits 0 and says so on stderr. `check`, which a run that judged
    nothing can't pass, `search`, which can't look in text that isn't there, and `import-text` with no file to load exit 1."""

    def setUp(self):
        super().setUp()
        for note in (self.root / "research").glob("*.md"):
            note.unlink()
        shutil.rmtree(self.root / "drafts")
        (self.root / "checks" / "xbrl_claims.csv").unlink()
        config = self.root / identity.CONFIG
        text = config.read_text(encoding="utf-8")
        config.write_text(text[:text.index("[[sec.company]]")], encoding="utf-8")

    def test_each_command_with_nothing_to_do_exits_0_and_says_so(self):
        for command in ("sources", "fetch", "sec", "claims", "figures", "citations", "quotes", "arithmetic", "conflicts",
                        "consistency", "names", "inventory", "overlap", "assay", "proof", "evidence", "recheck", "newer"):
            with self.subTest(command=command):
                _, err, code = run_cli(command)
                self.assertEqual(code, 0)
                self.assertTrue(err.strip(), f"{command} said nothing on stderr")

    def test_check_and_search_with_nothing_exit_1(self):
        for command in (("check",), ("search", "anything")):
            with self.subTest(command=command[0]):
                _, err, code = run_cli(*command)
                self.assertEqual(code, 1)
                self.assertTrue(err.strip())

    def test_the_setup_guide_states_the_rule(self):
        guide = (CODE_ROOT / "docs" / "setup.md").read_text(encoding="utf-8")
        self.assertIn("With nothing to work on", guide)


class MisspelledSettings(Workspaces):
    """Every key and type workspace.toml may hold is known, so a slip in one is reported, never read as nothing."""

    def settings(self, text: str) -> None:
        config = self.root / identity.CONFIG
        config.write_text(config.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8")

    def test_a_misspelled_key_warns_and_names_the_nearest(self):
        self.settings('[names]\nprefered = ["Northbridge Robotics"]\n')
        _, err, code = run_cli("names")
        self.assertEqual(code, 0)
        self.assertIn("[names] prefered isn't a setting", err)
        self.assertIn("did you mean preferred?", err)

    def test_a_misspelled_table_warns_on_any_command(self):
        self.settings("[chek]\nstrict = true\n")
        _, err, _ = run_cli("sources")
        self.assertIn("[chek] isn't a setting", err)
        self.assertIn("did you mean check?", err)

    def test_a_key_in_a_list_of_tables_is_checked(self):
        self.settings('[[sec.company]]\ncik = 9999998\nnmae = "Harbor Arms"\n')
        _, err, _ = run_cli("sources")
        self.assertIn("[[sec.company]] nmae isn't a setting", err)

    def test_an_unknown_key_in_the_assay_is_an_error(self):
        # [assay] is the gate that keeps confidential names out of a draft: a slip there can't be let run.
        self.settings('[assay]\nforbiden = ["Harbor Arms"]\n')
        _, err, code = run_cli("sources")
        self.assertEqual(code, 1)
        self.assertIn("[assay] forbiden isn't a setting", err)
        self.assertIn("did you mean forbidden?", err)

    def test_a_value_of_the_wrong_type_is_an_error(self):
        self.settings('[check]\nstrict = "no"\n')
        _, err, code = run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("[check] strict", err)
        self.assertIn("must be true or false", err)
        self.assertNotIn("held to a source", err)

    def test_a_list_holding_the_wrong_thing_is_an_error(self):
        self.settings("[names]\npreferred = [1, 2]\n")
        _, err, code = run_cli("names")
        self.assertEqual(code, 1)
        self.assertIn("[names] preferred", err)

    def test_a_number_where_a_table_goes_is_an_error(self):
        config = self.root / identity.CONFIG
        config.write_text("assay = 3\n" + config.read_text(encoding="utf-8"), encoding="utf-8")
        _, err, code = run_cli("sources")
        self.assertEqual(code, 1)
        self.assertIn("assay", err)

    def test_the_example_settings_are_all_known(self):
        _, err, code = run_cli("sources")
        self.assertEqual(code, 0)
        self.assertNotIn("isn't a setting", err)


class SettingsReference(unittest.TestCase):
    """The commented settings in the example's workspace.toml are the reference until there's one of its own (#11). It
    and the list the code checks against can't drift apart."""

    def documented(self) -> dict:
        text = (WORKSPACE / identity.CONFIG).read_text(encoding="utf-8")
        live = [line for line in text.splitlines() if not line.startswith("#")]
        commented = [line[4:] for line in text.splitlines() if line.startswith("#   ")]
        return tomllib.loads("\n".join(live + commented))

    def test_every_documented_setting_is_known_and_well_typed(self):
        warnings, errors = settings.review(self.documented())
        self.assertEqual((warnings, errors), ([], []))

    def test_every_known_setting_is_documented(self):
        documented = set(settings.paths(self.documented()))
        self.assertEqual(sorted(set(settings.paths(settings.SCHEMA)) - documented), [])

    def test_every_setting_the_code_reads_is_known(self):
        known = set(settings.paths(settings.SCHEMA))
        read = set()
        for path in (Path(__file__).resolve().parents[1] / "drillcore").glob("*.py"):
            for chain in re.findall(r"config\(\)((?:\.get\(\"[a-z_]+\"[^)]*\))+)", path.read_text(encoding="utf-8")):
                read.add(".".join(re.findall(r'\.get\("([a-z_]+)"', chain)))
        # Keys read through a module's own helper, each from the table it reads: [assay] in judge, [proof] in proof,
        # [drafts] in overlap.
        helpers = {"judge.py": ("assay", r'(?:strings|found\.get)\("([a-z_]+)"'),
                   "proof.py": ("proof", r'(?:strings|files|found\.get)\("([a-z_]+)"'),
                   "overlap.py": ("drafts", r'settings\(ws\)\.get\("([a-z_]+)"')}
        folder = Path(__file__).resolve().parents[1] / "drillcore"
        for name, (table, pattern) in helpers.items():
            found = re.findall(pattern, (folder / name).read_text(encoding="utf-8"))
            self.assertTrue(found, name)
            read |= {f"{table}.{key}" for key in found}
        self.assertTrue(read)
        self.assertEqual(sorted(read - known), [])


if __name__ == "__main__":
    unittest.main()
