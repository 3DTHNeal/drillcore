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


def cli_module():
    from drillcore import cli
    return cli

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

    def test_a_name_the_resolver_reads_as_reserved_is_reserved(self):
        for url in ("https://\uff45\uff58\uff41\uff4d\uff50\uff4c\uff45.\uff43\uff4f\uff4d/", "https://example\u3002com/",
                    "https://EXAMPLE.COM./", "https://user@www.example.org:8443/x"):
            with self.subTest(url=url):
                self.assertTrue(sourcedb.reserved(url))

    def test_a_redirect_to_a_reserved_name_is_refused(self):
        fp = mock.Mock()
        with mock.patch.object(sourcedb, "public_host", return_value=True), self.assertRaises(sourcedb.urllib.error.URLError):
            sourcedb.Redirects().redirect_request(mock.Mock(), fp, 302, "Found", {}, "https://example.com/x")
        fp.close.assert_called_once()

    def test_a_second_fetch_doesnt_offer_to_retry_a_made_up_address(self):
        run_cli("sources")
        run_cli("fetch")
        out, err, _ = run_cli("fetch")
        self.assertNotIn("--retry-failed", out + err)
        self.assertNotIn("failed earlier", out)

    def test_a_real_failure_beside_made_up_addresses_is_still_said(self):
        run_cli("sources")
        run_cli("fetch")
        note = self.ws / "research" / "02_more.md"
        note.write_text("# More\n\n- Revenue was $551.1M (R1).\n\n## Sources\n\n- **R1.** A page. https://real.host.invalid.zz/p\n",
                        encoding="utf-8")
        run_cli("sources")
        with mock.patch.object(sourcedb, "http_get", return_value=(None, "", "", b"", "TimeoutError: slow")):
            out, err, _ = run_cli("fetch")
        self.assertIn("failed 1", out)
        self.assertIn("--retry-failed", err)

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
        self.assertIn("import-text URL FILE", err)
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

    def test_a_file_that_isnt_utf8_says_so(self):
        bad = self.dir / "u16.jsonl"
        bad.write_text('{"url": "https://example.com/a", "text": "x"}\n', encoding="utf-16")
        _, err, code = run_cli("import-text", str(bad))
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", err)
        self.assertNotIn("Traceback", err)

    def test_fields_of_the_wrong_kind_are_named(self):
        for line in ('{"url": "https://example.com/a", "text": "x", "method": {"x": 1}}',
                     '{"url": "https://example.com/a", "text": "x", "title": 3}',
                     '{"url": "", "text": "x"}', '{"url": "notaurl", "text": "x"}',
                     '{"url": "https://example.com/a", "text": "  "}', '[1, 2]'):
            with self.subTest(line=line):
                bad = self.dir / "bad.jsonl"
                bad.write_text(line + "\n", encoding="utf-8")
                _, err, code = run_cli("import-text", str(bad))
                self.assertEqual(code, 1, err)
                self.assertIn("bad.jsonl:1", err)

    def test_a_folder_is_said_to_be_one(self):
        _, err, code = run_cli("import-text", str(self.ws / "captures"))
        self.assertEqual(code, 1)
        self.assertIn("folder", err)

    def test_a_missing_relative_name_says_both_places_looked(self):
        with contextlib.chdir(self.dir):
            _, err, code = run_cli("import-text", "missing.jsonl")
        self.assertEqual(code, 1)
        self.assertIn(str(self.dir / "missing.jsonl"), err)
        self.assertIn(str(self.ws / "missing.jsonl"), err)

    def test_an_address_no_note_cites_is_a_warning(self):
        run_cli("sources")
        extra = self.dir / "extra.jsonl"
        extra.write_text('{"url": "https://example.com/uncited", "text": "hello"}\n', encoding="utf-8")
        out, err, code = run_cli("import-text", str(extra))
        self.assertEqual(code, 0)
        self.assertIn("no note cites", err)

    def test_no_file_on_the_example_names_the_file_argument(self):
        _, err, code = run_cli("import-text")
        self.assertEqual(code, 1)
        self.assertIn("import-text FILE", err)
        self.assertIn("doesn't exist", err)

    def test_help_names_the_file_and_its_fields(self):
        out, _, _ = run_cli("import-text", "--help")
        for word in ("browser_capture.jsonl", "url", "text", "title", "captured_at"):
            self.assertIn(word, out)


ANNUAL = "https://example.com/northbridge/annual-2025.html"
ORDERS = "https://example.com/northbridge/orders.html"


class ImportSavedPage(Copy):
    """`import-text URL FILE` loads a page saved from a browser as the text of an address the notes cite."""

    def setUp(self):
        super().setUp()
        run_cli("sources")
        self.page = self.dir / "orders.html"
        self.page.write_text("<html><head><title>Order book update</title></head><body><p>The order book stood at "
                             "$95.4 million, of which $67.5 million falls due within a year.</p></body></html>", encoding="utf-8")

    def text_of(self, url):
        with contextlib.closing(sourcedb.connect(workspace.find())) as con:
            return con.execute("SELECT title, text, extractor FROM documents WHERE url=?", (url,)).fetchone()

    def test_a_saved_html_page_is_read_as_a_fetch_would_read_it(self):
        out, err, code = run_cli("import-text", ORDERS, str(self.page))
        self.assertEqual(code, 0, err)
        title, text, how = self.text_of(ORDERS)
        self.assertEqual(title, "Order book update")
        self.assertIn("$95.4 million", text)
        self.assertNotIn("<p>", text)
        self.assertNotIn(how, sourcedb.EXTRACTORS)  # Gathered by hand, so `fetch --reread` keeps it.

    def test_a_text_file_and_a_title(self):
        page = self.dir / "annual.txt"
        page.write_text("Revenue, $ millions 551.1", encoding="utf-8")
        _, err, code = run_cli("import-text", ANNUAL, str(page), "--title", "Annual Report 2025")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.text_of(ANNUAL)[0], "Annual Report 2025")

    def test_an_address_no_note_cites_is_refused(self):
        _, err, code = run_cli("import-text", "https://example.com/elsewhere", str(self.page))
        self.assertEqual(code, 1)
        self.assertIn("no note cites", err)
        self.assertIsNone(self.text_of("https://example.com/elsewhere"))

    def test_a_refusal_stays_recorded(self):
        with mock.patch.object(sourcedb, "http_get", return_value=(403, "text/html", ORDERS, b"", "HTTP 403")):
            run_cli("fetch")
        run_cli("import-text", ORDERS, str(self.page), "--captured-at", "2026-12-01")
        with contextlib.closing(sourcedb.connect(workspace.find())) as con:
            status, error = con.execute("SELECT http_status, error FROM fetches WHERE url=?", (ORDERS,)).fetchone()
        self.assertEqual(status, 403)
        self.assertIn("2026-12-01", error)

    def test_a_file_it_cant_read_says_so(self):
        page = self.dir / "picture.png"
        page.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(40))
        _, err, code = run_cli("import-text", ORDERS, str(page))
        self.assertEqual(code, 1)
        self.assertIn("picture.png", err)

    def test_a_missing_file_says_so(self):
        _, err, code = run_cli("import-text", ORDERS, str(self.dir / "gone.html"))
        self.assertEqual(code, 1)
        self.assertIn("gone.html", err)

    def test_captured_at_must_be_a_date(self):
        _, err, code = run_cli("import-text", ORDERS, str(self.page), "--captured-at", "yesterday")
        self.assertEqual(code, 2)
        self.assertIn("date", err)
        self.assertIsNone(self.text_of(ORDERS))

    def test_a_page_it_cant_read_leaves_no_copy_behind(self):
        page = self.dir / "picture.png"
        page.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(40))
        raw = self.ws / "data" / "raw"
        before = sorted(raw.iterdir())
        run_cli("import-text", ORDERS, str(page))
        self.assertEqual(sorted(raw.iterdir()), before)

    def test_a_url_with_no_file_asks_for_the_saved_page(self):
        _, err, code = run_cli("import-text", ORDERS)
        self.assertEqual(code, 2)
        self.assertIn("saved page", err)

    def test_a_saved_page_with_no_url_asks_for_the_url(self):
        _, err, code = run_cli("import-text", str(self.page))
        self.assertEqual(code, 1)
        self.assertIn("import-text URL", err)

    def test_title_without_an_address_is_refused(self):
        _, err, code = run_cli("import-text", str(CAPTURES), "--title", "x")
        self.assertEqual(code, 2)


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

    def test_use_on_the_examples_own_folder_goes_back_to_it(self):
        out, err, code = run_cli("use", str(CODE_ROOT / "example"))
        self.assertEqual(code, 0, err)
        self.assertFalse((self.dir / identity.HOME_POINTER).exists())

    def test_use_on_a_file_says_it_isnt_a_folder(self):
        _, err, code = run_cli("use", str(CAPTURES))
        self.assertEqual(code, 1)
        self.assertIn("isn't a folder", err)

    def test_use_with_a_broken_variable_still_succeeds_and_says_so(self):
        other = workspace.create(self.dir / "other").root
        with mock.patch.dict(os.environ, {identity.HOME_VARIABLE: str(self.dir / "nope")}):
            _, err, code = run_cli("use", str(other))
        self.assertEqual(code, 0, err)
        self.assertIn(str(self.dir / "nope"), err)

    def test_use_with_both_says_which_to_drop(self):
        _, err, code = run_cli("use", "--example", str(self.ws))
        self.assertEqual(code, 2)
        self.assertIn("not both", err)

    def test_init_without_use_points_to_use(self):
        out, err, _ = run_cli("init", str(self.dir / "fresh"))
        self.assertIn(f"{identity.SLUG} use {self.dir / 'fresh'}", out + err)

    def test_use_needs_a_folder_or_example(self):
        _, _, code = run_cli("use")
        self.assertNotEqual(code, 0)


class Run(Copy):
    """`run` does the day-to-day pass: each step once, in order, by the commands that exist, with a line for each."""

    def steps(self, out: str) -> list[str]:
        return [line.split()[0] for line in out.split("Summary")[-1].splitlines()[1:] if line.startswith("  ")]

    def test_run_does_the_pass_in_order_and_fails_with_check(self):
        run_cli("sources")
        run_cli("import-text", str(CAPTURES))
        out, err, code = run_cli("run")
        self.assertEqual(code, 1, out + err)
        self.assertEqual(self.steps(out), ["sources", "fetch", "index", "check", "consistency", "assay", "proof"])
        self.assertIn(f"{identity.SLUG} review", out)  # What to do next, when something failed.
        summary = out.split("Summary")[-1]
        self.assertRegex(summary, r"check\s+failed")
        self.assertRegex(summary, r"sources\s+ok")

    def test_offline_says_the_fetch_was_skipped(self):
        out, _, _ = run_cli("run", "--offline")
        self.assertRegex(out.split("Summary")[-1], r"fetch\s+skipped")
        self.assertNotIn(f"== {identity.SLUG} fetch", out)

    def test_notes_only_leaves_out_the_draft_checks(self):
        out, _, _ = run_cli("run", "--notes-only")
        self.assertEqual(self.steps(out)[-1], "consistency")
        self.assertNotIn("assay", out.split("Summary")[-1])

    def test_no_drafts_still_checks_the_notes_consistency(self):
        shutil.rmtree(self.ws / "drafts")
        out, _, _ = run_cli("run")
        self.assertEqual(self.steps(out)[-1], "consistency")

    def test_a_step_that_crashes_is_reported_and_the_run_goes_on(self):
        with mock.patch.object(cli_module().sourcedb, "build_index", side_effect=RuntimeError("boom")):
            out, err, code = run_cli("run", "--offline")
        self.assertEqual(code, 1)
        self.assertRegex(out.split("Summary")[-1], r"index\s+failed")
        self.assertIn("boom", err)
        self.assertIn("check", self.steps(out))

    def test_settings_warnings_are_said_once(self):
        config = self.ws / "workspace.toml"
        config.write_text(config.read_text(encoding="utf-8") + "\nnot_a_setting = 1\n", encoding="utf-8")
        _, err, _ = run_cli("run", "--offline")
        self.assertEqual(err.count("not_a_setting"), 1, err)

    def test_no_notes_stops_after_sources(self):
        shutil.rmtree(self.ws / "research")
        (self.ws / "research").mkdir()
        out, err, code = run_cli("run")
        self.assertEqual(code, 1)
        self.assertEqual(self.steps(out), ["sources"])
        self.assertEqual(err.count("There are no notes"), 1, err)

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
