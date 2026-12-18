"""Tests for the first hour with a fresh clone: the example shows a check working without the network, `import-text`
takes the file to load, `use` points a clone at a workspace that's already there, and `run` does the day-to-day pass
in one command. Each test works on a throwaway copy of the example."""
import contextlib
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, run_cli

from drillcore import identity, sourcedb, workspace

CAPTURES = CODE_ROOT / "example" / "captures" / "northbridge.jsonl"


class Copy(unittest.TestCase):
    """A copy of the example of this test's own, named by the environment variable for the test's length."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.ws = self.dir / "ws"
        shutil.copytree(CODE_ROOT / "example", self.ws, ignore=shutil.ignore_patterns("data"))
        patched = mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.ws)})
        patched.start()
        self.addCleanup(patched.stop)
        pointer = mock.patch.object(workspace, "HOME_POINTER", self.dir / identity.HOME_POINTER)
        pointer.start()
        self.addCleanup(pointer.stop)
        # No test here reaches the network: a real request fails the test.
        opened = mock.patch.object(sourcedb.OPENER, "open", side_effect=AssertionError("went to the network"))
        opened.start()
        self.addCleanup(opened.stop)
        waited = mock.patch.object(sourcedb, "polite_wait")
        waited.start()
        self.addCleanup(waited.stop)


class ReservedAddresses(Copy):
    """Addresses kept for examples and documentation (RFC 2606, RFC 6761) have nothing at them, so they're never
    fetched: saying so beats a network error, and a made-up address isn't sent anywhere."""

    def test_a_reserved_address_is_never_fetched(self):
        for url in ("https://example.com/a.html", "http://data.example.org/x.json", "https://www.example.net/",
                    "https://northbridge.example/r", "https://site.test/", "https://x.invalid/", "http://a.localhost/"):
            with self.subTest(url=url):
                status, _, _, body, error = sourcedb.http_get(url)
                self.assertIsNone(status)
                self.assertEqual(body, b"")
                self.assertIn("reserved", error)
                self.assertIn("import-text", error)

    def test_an_address_merely_like_one_is_fetched(self):
        for url in ("https://example.company/", "https://notexample.com/", "https://example.com.evil.io/"):
            with self.subTest(url=url), self.assertRaises(AssertionError):
                sourcedb.http_get(url)

    def test_fetch_on_the_example_goes_nowhere_and_says_why(self):
        run_cli("sources")
        out, err, code = run_cli("fetch")
        self.assertEqual(code, 0)
        self.assertIn("reserved", out + err)
        self.assertIn(f"{identity.SLUG} import-text", err)
        self.assertIn("2 addresses are on a name kept for examples", err)
        self.assertNotIn("--retry-failed", err)  # Trying again can't help a made-up address.

    def test_check_says_what_to_do_for_a_made_up_address(self):
        run_cli("sources")
        run_cli("fetch")
        out, err, _ = run_cli("check")
        self.assertIn("kept for examples", out + err)
        self.assertNotIn("--retry-failed", out + err)


class ImportTextFile(Copy):
    def test_the_example_ships_text_for_each_source_it_cites(self):
        urls = {json.loads(line)["url"] for line in CAPTURES.read_text(encoding="utf-8").splitlines() if line.strip()}
        self.assertEqual(urls, {"https://example.com/northbridge/annual-2025.html", "https://example.com/northbridge/orders.html"})

    def test_a_file_named_is_loaded(self):
        run_cli("sources")
        out, err, code = run_cli("import-text", str(CAPTURES))
        self.assertEqual(code, 0, err)
        self.assertIn("loaded 2", out)

    def test_a_relative_name_is_found_in_the_workspace_too(self):
        run_cli("sources")
        with contextlib.chdir(self.dir):
            out, err, code = run_cli("import-text", "captures/northbridge.jsonl")
        self.assertEqual(code, 0, err)
        self.assertIn("loaded 2", out)

    def test_a_missing_file_says_so(self):
        _, err, code = run_cli("import-text", str(self.dir / "nope.jsonl"))
        self.assertEqual(code, 1)
        self.assertIn("nope.jsonl", err)

    def test_the_default_file_still_works(self):
        raw = self.ws / "data" / "raw"
        raw.mkdir(parents=True)
        shutil.copy(CAPTURES, raw / "browser_capture.jsonl")
        out, err, code = run_cli("import-text")
        self.assertEqual(code, 0, err)
        self.assertIn("loaded 2", out)

    def test_a_line_that_isnt_a_page_says_which_line(self):
        bad = self.dir / "bad.jsonl"
        bad.write_text('{"url": "https://example.com/a", "text": "x"}\n{"text": "no address"}\n', encoding="utf-8")
        _, err, code = run_cli("import-text", str(bad))
        self.assertEqual(code, 1)
        self.assertIn("bad.jsonl:2", err)

    def test_help_names_the_file_and_its_fields(self):
        out, _, _ = run_cli("import-text", "--help")
        for word in ("browser_capture.jsonl", "url", "text", "title", "captured_at"):
            self.assertIn(word, out)


class ExampleShowsACheck(Copy):
    """The setup guide's screenshot of `check`, made on the example with no network at all."""

    def test_check_on_the_example_finds_the_one_figure_no_source_holds(self):
        run_cli("sources")
        run_cli("fetch")
        run_cli("import-text", str(CAPTURES))
        out, err, code = run_cli("check")
        self.assertEqual(code, 1, out + err)
        failures = [line for line in out.splitlines() if line.strip().startswith("FAIL")]
        self.assertEqual(len(failures), 1, out)
        self.assertIn("$999.9M", failures[0])
        self.assertIn("4 resolves", out)
        self.assertIn("1 recomputes", out)
        self.assertNotIn("not judged", out.split("held to a source")[-1].splitlines()[0])


class Use(Copy):
    def test_use_points_the_clone_at_a_workspace(self):
        other = workspace.create(self.dir / "other").root
        out, err, code = run_cli("use", str(other))
        self.assertEqual(code, 0, err)
        self.assertEqual((self.dir / identity.HOME_POINTER).read_text(encoding="utf-8").strip(), str(other))
        self.assertIn(str(other), out)
        self.assertEqual(workspace.find({}).root, other)

    def test_use_refuses_a_folder_that_isnt_a_workspace(self):
        empty = self.dir / "empty"
        empty.mkdir()
        _, err, code = run_cli("use", str(empty))
        self.assertEqual(code, 1)
        self.assertIn("init", err)
        self.assertFalse((self.dir / identity.HOME_POINTER).exists())

    def test_use_refuses_a_folder_inside_the_code(self):
        _, err, code = run_cli("use", str(CODE_ROOT / "tools"))
        self.assertEqual(code, 1)
        self.assertFalse((self.dir / identity.HOME_POINTER).exists())

    def test_use_example_goes_back_to_the_example(self):
        other = workspace.create(self.dir / "other").root
        run_cli("use", str(other))
        out, err, code = run_cli("use", "--example")
        self.assertEqual(code, 0, err)
        self.assertFalse((self.dir / identity.HOME_POINTER).exists())
        self.assertTrue(workspace.find({}).is_example)

    def test_use_warns_when_the_variable_still_wins(self):
        other = workspace.create(self.dir / "other").root
        _, err, code = run_cli("use", str(other))
        self.assertEqual(code, 0)
        self.assertIn(identity.HOME_VARIABLE, err)

    def test_use_needs_a_folder_or_example(self):
        _, _, code = run_cli("use")
        self.assertNotEqual(code, 0)


class Run(Copy):
    """`run` does the day-to-day pass: each step once, in order, by the commands that exist, with a line for each."""

    def steps(self, out: str) -> list[str]:
        return [line.split()[0] for line in out.split("Summary")[-1].splitlines()[1:] if line.strip()]

    def test_run_does_the_pass_in_order_and_fails_with_check(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        out, err, code = run_cli("run")
        self.assertEqual(code, 1, out + err)
        self.assertEqual(self.steps(out), ["sources", "fetch", "index", "check", "consistency", "assay", "proof"])
        summary = out.split("Summary")[-1]
        self.assertRegex(summary, r"check\s+failed")
        self.assertRegex(summary, r"sources\s+ok")

    def test_offline_skips_the_fetch(self):
        out, _, _ = run_cli("run", "--offline")
        self.assertNotIn("fetch", self.steps(out))

    def test_notes_only_stops_after_check(self):
        out, _, _ = run_cli("run", "--notes-only")
        self.assertEqual(self.steps(out)[-1], "check")

    def test_no_drafts_means_no_draft_checks(self):
        shutil.rmtree(self.ws / "drafts")
        out, _, _ = run_cli("run")
        self.assertEqual(self.steps(out)[-1], "check")

    def test_run_passes_when_every_step_does(self):
        waivers = self.ws / "checks" / "waivers.csv"
        waivers.write_text(waivers.read_text(encoding="utf-8").replace("#numbers,", "numbers,"), encoding="utf-8")
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        out, err, code = run_cli("run", "--notes-only")
        self.assertEqual(code, 0, out + err)

    def test_a_workspace_problem_stops_the_run(self):
        with mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.dir / "missing")}):
            _, err, code = run_cli("run")
        self.assertEqual(code, 1)
        self.assertIn("doesn't exist", err)


if __name__ == "__main__":
    unittest.main()
