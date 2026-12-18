"""A cited address that isn't there: what `fetch` records of a failure, and how `check` holds a citation to it.

A page that answers 404 or 410, or a host that doesn't exist, fails its citation only once a later fetch, an hour or
more after the first, answers the same: a page can be missing for a moment while a site is rebuilt. A timeout or a
server error is never more than not judged, and a refusal (401, 403, 429, 451) is recorded and not judged, with what to
do instead of asking again. Nothing here reaches the network: each fetch is answered by a stand-in."""
import contextlib
import json
import shutil
import socket
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from support import CODE_ROOT, run_cli

from drillcore import citations, identity, inventory, research, sourcedb, workspace

ANNUAL = "https://example.com/northbridge/annual-2025.html"
ORDERS = "https://example.com/northbridge/orders.html"
ANNUAL_PAGE = (200, "text/html", b"<title>Annual Report 2025</title><table><tr><th>Revenue, $M</th><td>551.1</td><td>572.5</td></tr>"
                                  b"<tr><th>Gross margin</th><td>41.2%</td><td>44.9%</td></tr>"
                                  b"<tr><th>Staff at year end</th><td>1,757</td><td>1,820</td></tr></table>"
                                  b"<p>Research spending fell to $77.3M.</p>")
NO_SUCH_HOST = f"{sourcedb.NO_SUCH_HOST}URLError: <urlopen error [Errno -2] Name or service not known>"
FIRST, SOON, LATER = "2026-12-01T09:00:00Z", "2026-12-01T09:20:00Z", "2026-12-01T11:00:00Z"
ARCHIVED = f"https://web.archive.org/web/20260101000000/{ORDERS}"


class Dead(unittest.TestCase):
    """A copy of the example workspace for each test, whose sources answer as each test says."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / "ws"
        shutil.copytree(CODE_ROOT / "example", self.root, ignore=shutil.ignore_patterns("data"))
        self.ws = workspace.Workspace(self.root, "test")
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)
        # A host that doesn't resolve is held to be missing only while other hosts do: offline, every name fails so.
        self.dns_patch = mock.patch.object(sourcedb, "dns_works", return_value=True)
        self.dns = self.dns_patch.start()
        self.addCleanup(self.dns_patch.stop)

    def fetch(self, at, orders, annual=ANNUAL_PAGE, retry=True, pages=None):
        """Fetch the example's sources at the time `at`, ORDERS answering (status, error), and any address `pages`
        gives answering its (status, error, body). Returns what the fetch counted."""
        self.asked = []

        def get(url):
            self.asked.append(url)
            if url in (pages or {}):
                status, error, body = pages[url]
                return status, "text/plain", url, body, error
            if url == ANNUAL:
                status, kind, body = annual
                return status, kind, url, body, None if status == 200 else f"HTTP {status}"
            status, error = orders
            return status, "text/plain", url, b"Order book $95.4M" if status == 200 and error is None else b"", error
        sourcedb.record_sources(self.ws, self.con)
        self.said = []
        with mock.patch.object(sourcedb, "now", return_value=at):
            return sourcedb.fetch(self.ws, self.con, retry_failed=retry, get=get, say=self.said.append)

    def write_entry(self, entry):
        """Put `entry` in the place of ORDERS's Sources entry, the note's last, on the same line and any after it."""
        note = self.root / "research" / "01_northbridge.md"
        lines = note.read_text(encoding="utf-8").splitlines(keepends=True)
        self.assertTrue(lines[26].startswith("- **S2.**"), lines[26])
        lines[26:] = [entry + "\n"]
        note.write_text("".join(lines), encoding="utf-8")

    def orders(self):
        """The citations check's result for the ORDERS entry, as `check` gives it."""
        found = [r for r in research.run(self.ws, self.con) if r.check == "citations" and r.note == "01_northbridge.md"
                 and r.line_no == 27 and r.status not in ("resolves", "unresolved")]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def run_here(self, *argv):
        with mock.patch.dict("os.environ", {identity.HOME_VARIABLE: str(self.root)}):
            return run_cli(*argv)


class FailureKinds(unittest.TestCase):
    def test_each_failure_is_told_apart(self):
        for status, error, kind in ((404, "HTTP 404", "gone"), (410, "HTTP 410", "gone"), (403, "HTTP 403", "refused"),
                                    (401, "HTTP 401", "refused"), (429, "HTTP 429", "refused"), (451, "HTTP 451", "refused"),
                                    (None, NO_SUCH_HOST, "no_such_host"), (None, "TimeoutError: timed out", "failed"),
                                    (503, "HTTP 503", "failed"), (200, None, "failed"),
                                    (None, "URLError: <urlopen error [Errno -3] Temporary failure in name resolution>", "failed")):
            with self.subTest(status=status, error=error):
                self.assertEqual(sourcedb.failure_kind(status, error), kind)

    def system(self, proxy=""):
        """The system's proxies as `proxy` for https, if any, and none other, whatever this machine's are."""
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(sourcedb, "opener_proxies", return_value={}))
        stack.enter_context(mock.patch.object(sourcedb.urllib.request, "getproxies", return_value={"https": proxy} if proxy else {}))
        stack.enter_context(mock.patch.object(sourcedb.urllib.request, "proxy_bypass", return_value=False))
        return stack

    def fail_with(self, reason, proxy="", found=False):
        """What `http_get` makes of a fetch that failed for `reason`, with `proxy` as the system's proxy for https, if
        any, and a lookup of the host by itself answering `found` (True, False for no such host, None for no answer)."""
        with self.system(proxy), mock.patch.object(sourcedb.OPENER, "open", side_effect=urllib.error.URLError(reason)), \
                mock.patch.object(sourcedb, "polite_wait"), mock.patch.object(sourcedb, "reserved", return_value=False), \
                mock.patch.object(sourcedb, "lookup", return_value=found) as looked:
            # The address is a made-up one, which is never fetched; here it stands for a real one, to a stand-in network.
            self.looked = looked
            return sourcedb.http_get("https://no-such-host.example/page")

    def test_a_host_that_doesnt_exist_is_said_so(self):
        status, _, _, _, error = self.fail_with(socket.gaierror(socket.EAI_NONAME, "Name or service not known"))
        self.assertIsNone(status)
        self.assertEqual(sourcedb.failure_kind(status, error), "no_such_host")
        self.looked.assert_called_once_with("no-such-host.example")

    def test_a_lookup_that_failed_for_now_is_only_a_failure(self):
        status, _, _, _, error = self.fail_with(socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution"))
        self.assertEqual(sourcedb.failure_kind(status, error), "failed")
        status, _, _, _, error = self.fail_with(TimeoutError("timed out"))
        self.assertEqual(sourcedb.failure_kind(status, error), "failed")

    def test_through_a_proxy_no_host_is_ever_said_not_to_exist(self):
        # Off the network a proxy is on, its own name doesn't resolve, and every fetch fails as if the host didn't.
        missing = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        status, _, _, _, error = self.fail_with(missing, proxy="http://proxy.corp.invalid:8080")
        self.assertEqual(sourcedb.failure_kind(status, error), "failed")
        self.looked.assert_not_called()
        with self.system("http://proxy.corp.invalid:8080"):
            self.assertTrue(sourcedb.proxied("https://example.com/a"))
            self.assertFalse(sourcedb.proxied("http://example.com/a"))

    def test_a_host_said_not_to_exist_is_looked_up_by_itself_to_be_sure(self):
        # The name that failed may be a redirect's, or the lookup may have failed for now: only the host's own lookup
        # saying it doesn't exist will do.
        missing = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        for found in (True, None):
            with self.subTest(found=found):
                status, _, _, _, error = self.fail_with(missing, found=found)
                self.assertEqual(sourcedb.failure_kind(status, error), "failed")


class Lookups(unittest.TestCase):
    def test_a_lookup_that_hangs_is_given_up_on(self):
        release = threading.Event()
        self.addCleanup(release.set)
        with mock.patch.object(sourcedb.socket, "getaddrinfo", side_effect=lambda *_: release.wait(10)):
            self.assertIsNone(sourcedb.lookup("slow.example", timeout=0.05))

    def test_a_lookup_tells_a_missing_host_from_one_it_couldnt_ask_about(self):
        def answer(host, *_):
            if host == "gone.example":
                raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
            if host == "flaky.example":
                raise socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        with mock.patch.object(sourcedb.socket, "getaddrinfo", side_effect=answer):
            self.assertEqual([sourcedb.lookup(host) for host in ("gone.example", "flaky.example", "example.com")],
                             [False, None, True])


class Confirmed(Dead):
    def test_a_404_alone_is_not_judged_and_says_how_to_confirm_it(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        found = self.orders()
        self.assertEqual((found.status, found.verdict), ("fetch_failed", research.NOT_JUDGED))
        self.assertIn("HTTP 404", found.detail)
        self.assertIn("--retry-failed", found.detail)
        self.assertIn("2026-12-01T10:00:00Z", found.detail)   # an hour after the first

    def test_a_404_answered_again_an_hour_later_fails(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(LATER, (410, "HTTP 410"))
        found = self.orders()
        self.assertEqual((found.status, found.verdict), ("source_gone", research.FAIL))
        self.assertIn(FIRST, found.detail)
        self.assertIn(LATER, found.detail)
        self.assertIn("import-text", found.detail)
        out, _, code = self.run_here("check")
        self.assertEqual(code, 1)
        self.assertIn("FAIL citations 01_northbridge.md:27 [S2]", out)
        self.assertIn("1 source gone", out)

    def test_when_every_source_is_gone_check_says_so_rather_than_to_fetch(self):
        self.fetch(FIRST, (404, "HTTP 404"), annual=(404, "text/html", b""))
        self.fetch(LATER, (404, "HTTP 404"), annual=(404, "text/html", b""))
        out, err, code = self.run_here("check")
        self.assertEqual(code, 1)
        self.assertIn("2 source gone", out)
        self.assertIn("nothing is at the addresses its sources give", err)
        self.assertNotIn("No text is held", out)

    def test_a_404_answered_again_within_the_hour_is_not_yet_confirmed(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(SOON, (404, "HTTP 404"))
        self.assertEqual(self.orders().status, "fetch_failed")
        # The hour is counted from the first failure, and that's the time said.
        self.assertIn(f"answered HTTP 404 when fetched at {FIRST}, and again at {SOON}. If a fetch at or after "
                      "2026-12-01T10:00:00Z finds the same", self.orders().detail)

    def test_a_failure_of_another_kind_between_starts_the_count_again(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(SOON, (503, "HTTP 503"))
        self.fetch(LATER, (404, "HTTP 404"))
        self.assertEqual(self.orders().status, "fetch_failed")
        self.fetch("2026-12-01T12:30:00Z", (404, "HTTP 404"))
        self.assertEqual(self.orders().status, "source_gone")

    def test_a_fetch_that_works_clears_the_record(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(SOON, (200, None))
        self.assertIsNone(self.con.execute("SELECT 1 FROM fetch_failures WHERE url=?", (ORDERS,)).fetchone())
        self.assertIsNone(citations.url_problem(self.ws, self.con, ORDERS))

    def test_a_plain_fetch_doesnt_ask_again_so_confirms_nothing(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(LATER, (404, "HTTP 404"), retry=False)
        self.assertEqual(self.orders().status, "fetch_failed")

    def test_a_host_that_doesnt_exist_twice_fails(self):
        self.fetch(FIRST, (None, NO_SUCH_HOST))
        self.assertEqual(self.orders().status, "fetch_failed")
        self.fetch(LATER, (None, NO_SUCH_HOST))
        found = self.orders()
        self.assertEqual(found.status, "source_gone")
        self.assertIn("named a host that didn't exist", found.detail)

    def test_a_missing_host_while_no_other_host_resolves_is_only_a_failure(self):
        # Offline, some systems answer every lookup as if the name didn't exist.
        self.dns.return_value = False
        self.fetch(FIRST, (None, NO_SUCH_HOST))
        self.fetch(LATER, (None, NO_SUCH_HOST))
        self.assertEqual(self.orders().status, "fetch_failed")

    def test_timeouts_and_server_errors_are_never_more_than_not_judged(self):
        for error in ((None, "TimeoutError: timed out"), (503, "HTTP 503"),
                      (None, "URLError: <urlopen error [Errno -3] Temporary failure in name resolution>")):
            with self.subTest(error=error):
                self.fetch(FIRST, error)
                self.fetch(LATER, error)
                self.fetch("2026-12-03T09:00:00Z", error)
                self.assertEqual((self.orders().status, self.orders().verdict), ("fetch_failed", research.NOT_JUDGED))

    def test_text_gathered_by_hand_clears_the_failure(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(LATER, (404, "HTTP 404"))
        (self.ws.data / "raw" / "browser_capture.jsonl").write_text(
            json.dumps({"url": ORDERS, "text": "Order book $95.4M, $67.5M due within a year", "method": "by hand"}) + "\n",
            encoding="utf-8")
        sourcedb.import_text(self.ws, self.con)
        self.assertEqual(citations.url_problem(self.ws, self.con, ORDERS), None)

    def test_a_note_page_worked_out_from_a_filings_address_never_fails_as_gone(self):
        # "R18" after a filing's folder is read as that filing's note page. Which page it means is read, not written,
        # so a page that isn't there is the reading's doubt as much as the note's.
        folder = "https://www.sec.gov/Archives/edgar/data/9999999/000000000026000001/"
        note = self.root / "research" / "01_northbridge.md"
        note.write_text(note.read_text(encoding="utf-8") + f"- **S3.** The filing, note R18. {folder}\n", encoding="utf-8")
        page = f"{folder}R18.htm"
        for at in (FIRST, LATER):
            sourcedb.record_sources(self.ws, self.con)
            with mock.patch.object(sourcedb, "now", return_value=at):
                sourcedb.fetch(self.ws, self.con, retry_failed=True, say=lambda _: None,
                               get=lambda url: (404, "", url, b"", "HTTP 404"))
        self.assertEqual(citations.url_problem(self.ws, self.con, page)[1], "fetch_failed")
        self.assertEqual(citations.url_problem(self.ws, self.con, folder)[1], "source_gone")


class Refused(Dead):
    def test_a_refusal_is_recorded_and_not_judged_however_often_it_comes(self):
        self.fetch(FIRST, (403, "HTTP 403"))
        self.fetch(LATER, (403, "HTTP 403"))
        found = self.orders()
        self.assertEqual((found.status, found.verdict), ("fetch_refused", research.NOT_JUDGED))
        self.assertIn("HTTP 403", found.detail)
        self.assertIn("import-text", found.detail)

    def test_check_says_to_open_a_refused_source_or_gather_its_text_by_hand(self):
        self.fetch(FIRST, (451, "HTTP 451"))
        out, err, _ = self.run_here("check")
        said = out + err
        self.assertIn(ORDERS, said)
        self.assertIn("refused", said)
        self.assertIn("open it yourself", said)
        self.assertIn(f"{identity.SLUG} import-text", said)


class Archived(Dead):
    """A Sources entry that gives an archived copy beside its address: the key stands while either has something."""

    def setUp(self):
        super().setUp()
        self.write_entry(f'- **S2.** Northbridge Robotics. 2026. "Order book update." {ORDERS} (archived copy: {ARCHIVED})')

    def test_a_gone_address_with_an_archived_copy_that_has_text_doesnt_fail(self):
        held = (200, None, b"Order book $95.4M, of which $67.5M falls due within a year")
        self.fetch(FIRST, (404, "HTTP 404"), pages={ARCHIVED: held})
        self.fetch(LATER, (404, "HTTP 404"), pages={ARCHIVED: held})
        found = self.orders()
        self.assertNotEqual(found.verdict, research.FAIL)
        self.assertIn(ARCHIVED, found.detail)
        out, _, _ = self.run_here("check")
        self.assertNotIn("FAIL citations", out)
        self.assertNotIn("source gone", out)

    def test_nor_while_the_archived_copy_hasnt_been_read(self):
        for answer in ((403, "HTTP 403", b""), (None, "TimeoutError: timed out", b"")):
            with self.subTest(answer=answer):
                self.fetch(FIRST, (404, "HTTP 404"), pages={ARCHIVED: answer})
                self.fetch(LATER, (404, "HTTP 404"), pages={ARCHIVED: answer})
                gone = [r for r in research.run(self.ws, self.con) if r.check == "citations" and r.verdict == research.FAIL]
                self.assertEqual(gone, [])

    def test_an_archived_copy_on_the_entrys_next_line_or_a_line_of_its_own_counts(self):
        held = (200, None, b"Order book $95.4M, of which $67.5M falls due within a year")
        plain = '- **S2.** Northbridge Robotics. 2026. "Order book update." ' + ORDERS
        for written in (f"{plain}\n  Archived copy: {ARCHIVED}", f"{plain}\n    - archived: {ARCHIVED}",
                        f"{plain}\n- **S2.** archived: {ARCHIVED}"):
            with self.subTest(written=written):
                self.write_entry(written)
                self.fetch(FIRST, (404, "HTTP 404"), pages={ARCHIVED: held})
                self.fetch(LATER, (404, "HTTP 404"), pages={ARCHIVED: held})
                found = [r for r in research.run(self.ws, self.con) if r.check == "citations" and r.item == "S2"
                         and r.status not in ("resolves", "unresolved")]
                self.assertEqual([(r.line_no, r.status) for r in found], [(27, "fetch_failed")])
                self.assertIn(ARCHIVED, found[0].detail)
                # The entry gives an address, on its next line.
                self.assertFalse([f for f in citations.check(self.ws, self.con) if f.kind == "no_url"])

    def test_a_line_after_the_entry_that_isnt_part_of_it_gives_it_no_address(self):
        held = (200, None, b"Order book $95.4M")
        self.write_entry('- **S2.** Northbridge Robotics. 2026. "Order book update." ' + ORDERS + "\n\nSee also " + ARCHIVED)
        self.fetch(FIRST, (404, "HTTP 404"), pages={ARCHIVED: held})
        self.fetch(LATER, (404, "HTTP 404"), pages={ARCHIVED: held})
        self.assertEqual(self.orders().status, "source_gone")

    def test_a_key_every_address_of_which_is_gone_fails(self):
        self.fetch(FIRST, (404, "HTTP 404"), pages={ARCHIVED: (404, "HTTP 404", b"")})
        self.fetch(LATER, (404, "HTTP 404"), pages={ARCHIVED: (404, "HTTP 404", b"")})
        gone = [r for r in research.run(self.ws, self.con) if r.check == "citations" and r.line_no == 27
                and r.status == "source_gone"]
        self.assertEqual(len(gone), 2)


class AsWritten(Dead):
    """Only an address read exactly as the note writes it is held to being there."""

    def test_an_address_keeps_the_parentheses_it_balances(self):
        page = "https://en.wikipedia.org/wiki/Northbridge_(company)"
        for written, read in ((page, page), (f"(see {page})", page), (f"[the article]({page})", page),
                              ("[report](https://example.com/a.html)", "https://example.com/a.html"),
                              ("(https://example.com/a.html)", "https://example.com/a.html"),
                              ("https://example.com/a_(b)_c.html.", "https://example.com/a_(b)_c.html")):
            with self.subTest(written=written):
                self.assertEqual([sourcedb.clean_url(m.group(0)) for m in sourcedb.URL.finditer(written)], [read])

    def test_a_page_whose_name_has_parentheses_is_held_to_the_whole_name(self):
        page = "https://en.wikipedia.org/wiki/Northbridge_(company)"
        self.write_entry(f"- **S2.** Northbridge Robotics. Encyclopedia article. {page}")
        self.fetch(FIRST, (404, "HTTP 404"))
        self.assertIn(page, [url for (url,) in self.con.execute("SELECT url FROM fetches")])

    def test_an_address_not_read_as_written_never_fails_as_gone(self):
        # Parentheses this can't pair, a viewer's address read as the file's, an address nested in another: what was
        # fetched isn't what the note wrote, so a 404 there may be the reading's, not the note's.
        for written in ("https://example.com/northbridge/orders_(2025.html",
                        "https://example.com/northbridge/a_(b_(c)).html",
                        "https://www.sec.gov/ix?doc=/Archives/edgar/data/9999999/000000000026000001/nb-20251231.htm"):
            with self.subTest(written=written):
                self.write_entry(f"- **S2.** Northbridge Robotics. The page. {written}")
                self.fetch(FIRST, (404, "HTTP 404"))
                self.fetch(LATER, (404, "HTTP 404"))
                found = self.orders()
                self.assertEqual((found.status, found.verdict), ("fetch_failed", research.NOT_JUDGED))


class Retrying(Dead):
    def test_retrying_doesnt_ask_a_site_that_refused_again(self):
        self.fetch(FIRST, (403, "HTTP 403"))
        counts = self.fetch(LATER, (403, "HTTP 403"))
        self.assertNotIn(ORDERS, self.asked)
        self.assertEqual((counts["failed"], counts.get("refused_earlier")), (0, 1))
        self.assertEqual(self.con.execute("SELECT fetched_at FROM fetches WHERE url=?", (ORDERS,)).fetchone()[0], FIRST)

    def test_retrying_leaves_text_gathered_by_hand_and_its_note_alone(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        (self.ws.data / "raw" / "browser_capture.jsonl").write_text(
            json.dumps({"url": ORDERS, "text": "Order book $95.4M", "method": "by hand", "captured_at": SOON}) + "\n",
            encoding="utf-8")
        sourcedb.import_text(self.ws, self.con)
        noted = self.con.execute("SELECT error FROM fetches WHERE url=?", (ORDERS,)).fetchone()[0]
        counts = self.fetch(LATER, (404, "HTTP 404"))
        self.assertEqual(self.asked, [])
        self.assertEqual((counts["failed"], counts["skipped"]), (0, 2))
        self.assertEqual(self.con.execute("SELECT error FROM fetches WHERE url=?", (ORDERS,)).fetchone()[0], noted)
        self.assertIn("text gathered by hand", noted)

    def test_the_command_says_had_for_text_gathered_by_hand_and_refused_for_a_refusal(self):
        self.fetch(FIRST, (403, "HTTP 403"))
        (self.ws.data / "raw" / "browser_capture.jsonl").write_text(
            json.dumps({"url": ANNUAL, "text": "Revenue 551.1", "method": "by hand"}) + "\n", encoding="utf-8")
        self.con.execute("DELETE FROM documents WHERE url=?", (ANNUAL,))
        self.con.execute("UPDATE fetches SET http_status=404, error='HTTP 404', bytes=0 WHERE url=?", (ANNUAL,))
        sourcedb.import_text(self.ws, self.con)
        self.con.commit()
        with mock.patch.object(sourcedb, "http_get", side_effect=AssertionError("nothing is asked again")):
            out, err, code = self.run_here("fetch", "--retry-failed")
        self.assertEqual(code, 0)
        self.assertIn("already had 1", out)
        self.assertIn("1 refused earlier", out)
        self.assertNotIn("Nothing has been fetched yet", err)


class FetchSaysRefused(Dead):
    def test_a_refusal_is_said_and_counted_as_one(self):
        counts = self.fetch(FIRST, (403, "HTTP 403"))
        self.assertEqual((counts["failed"], counts.get("refused")), (0, 1))
        line = next(said for said in self.said if ORDERS in said)
        self.assertTrue(line.startswith("refused"), line)
        self.assertIn(f"{identity.SLUG} import-text", line)

    def test_the_command_counts_refusals_apart(self):
        self.con.commit()
        refusing = lambda url: (403, "text/html", url, b"", "HTTP 403")
        self.run_here("sources")
        with mock.patch.object(sourcedb, "http_get", side_effect=refusing):
            out, err, _ = self.run_here("fetch")
        self.assertIn("fetched 0, failed 0, refused 2, already had 0", out)
        self.assertIn(f"{identity.SLUG} import-text", err)


class HostLookups(Dead):
    """Whether a missing host is taken for one rests on other hosts resolving. That's asked of the hosts the notes cite,
    not only of those fetched before, so the first address of a run can be told missing too."""

    GONE_HOST = "https://gone.example/orders.html"

    def setUp(self):
        super().setUp()
        self.dns_patch.stop()

    def answer(self, host, *_):
        if host == "gone.example":
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    def test_a_missing_host_fetched_before_any_other_is_told_missing(self):
        # A note read before the example's cites the missing host, so it's the run's first address, and nothing has
        # answered yet when it's found missing.
        (self.root / "research" / "00_first.md").write_text(
            f"# First\n\nOrders rose (S1).\n\n## Sources\n\n- **S1.** A page. {self.GONE_HOST}\n", encoding="utf-8")
        get = lambda url: ((None, "", url, b"", NO_SUCH_HOST) if url == self.GONE_HOST
                           else (200, "text/html", url, ANNUAL_PAGE[2], None))
        sourcedb.record_sources(self.ws, self.con)
        self.assertEqual(self.con.execute("SELECT url FROM sources ORDER BY id").fetchone()[0], self.GONE_HOST)
        with mock.patch.object(sourcedb.socket, "getaddrinfo", side_effect=self.answer), \
                mock.patch.object(sourcedb, "now", return_value=FIRST):
            sourcedb.fetch(self.ws, self.con, get=get, say=lambda _: None)
        self.assertEqual(self.con.execute("SELECT kind FROM fetch_failures WHERE url=?", (self.GONE_HOST,)).fetchone(),
                         ("no_such_host",))

    def test_while_no_host_resolves_none_is_told_missing(self):
        offline = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        with mock.patch.object(sourcedb.socket, "getaddrinfo", side_effect=offline):
            sourcedb.record_sources(self.ws, self.con)
            self.assertFalse(sourcedb.dns_works(self.con, "gone.example"))

    def test_a_host_that_answered_this_run_shows_names_resolve(self):
        with mock.patch.object(sourcedb.socket, "getaddrinfo", side_effect=AssertionError("no lookup is needed")):
            self.assertTrue(sourcedb.dns_works(self.con, "gone.example", answered={"example.com"}))

    def test_lookups_that_hang_dont_hold_the_fetch_up(self):
        release = threading.Event()
        self.addCleanup(release.set)
        sourcedb.record_sources(self.ws, self.con)
        with mock.patch.object(sourcedb.socket, "getaddrinfo", side_effect=lambda *_: release.wait(10)), \
                mock.patch.object(sourcedb, "LOOKUP_TIMEOUT", 0.05):
            self.assertFalse(sourcedb.dns_works(self.con, "gone.example"))


class Wording(Dead):
    def test_what_a_dead_address_says_reads_plainly(self):
        self.fetch(FIRST, (None, NO_SUCH_HOST))
        self.fetch(LATER, (None, NO_SUCH_HOST))
        found = self.orders()
        self.assertNotIn("gave no such host", found.detail)
        self.assertNotIn("answers this client so", found.detail)
        self.assertIn("host", found.detail)
        self.fetch("2026-12-01T12:00:00Z", (404, "HTTP 404"))
        self.fetch("2026-12-01T13:30:00Z", (404, "HTTP 404"))
        found = self.orders()
        self.assertEqual(found.status, "source_gone")
        self.assertIn("answered HTTP 404", found.detail)
        self.assertNotIn("answers this client so", found.detail)


class InventoryOfFailures(Dead):
    def test_a_confirmed_gone_source_is_gone_and_one_never_had_wasnt_fetched(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.fetch(LATER, (404, "HTTP 404"))
        entries = {entry.key: entry for entry in inventory.inventory(self.ws, self.con)}
        self.assertEqual(entries["S2"].status, "gone")
        self.assertEqual(entries["S2"].fetched_at, "")
        self.assertEqual(entries["S2"].tried_at, LATER)
        self.assertEqual((entries["S1"].fetched_at, entries["S1"].tried_at), (FIRST, ""))
        out, _, _ = self.run_here("inventory")
        orders_line = out.splitlines()[[i for i, line in enumerate(out.splitlines()) if ORDERS in line][0] + 1]
        self.assertNotIn("fetched 2026", orders_line)
        self.assertIn("tried 2026-12-01", orders_line)

    def test_a_source_gathered_by_hand_is_given_the_day_it_was_gathered(self):
        self.fetch(FIRST, (403, "HTTP 403"))
        gathered = "2026-12-02T08:00:00Z"
        (self.ws.data / "raw" / "browser_capture.jsonl").write_text(
            json.dumps({"url": ORDERS, "text": "Order book $95.4M, of which $67.5M falls due within a year", "method": "by hand",
                        "captured_at": gathered}) + "\n", encoding="utf-8")
        sourcedb.import_text(self.ws, self.con)
        entry = {e.key: e for e in inventory.inventory(self.ws, self.con)}["S2"]
        self.assertEqual((entry.status, entry.gathered_at, entry.tried_at), ("gathered by hand", gathered, FIRST))
        out, _, _ = self.run_here("inventory")
        orders_line = out.splitlines()[[i for i, line in enumerate(out.splitlines()) if ORDERS in line][0] + 1]
        self.assertIn("gathered by hand 2026-12-02", orders_line)
        self.assertNotIn("tried", orders_line)
        self.assertIn("gathered_at", (self.ws.data / "inventory.csv").read_text(encoding="utf-8").splitlines()[0])
        out, _, _ = self.run_here("trace", "95.4")
        self.assertIn(f"text gathered by hand at {gathered}", out)
        self.assertNotIn(f"fetched {FIRST}", out)
        # A page fetched whole, whose text was gathered by hand all the same, keeps its fetch beside it.
        (self.ws.data / "raw" / "browser_capture.jsonl").write_text(
            json.dumps({"url": ANNUAL, "text": "Revenue 551.1", "method": "by hand", "captured_at": gathered}) + "\n",
            encoding="utf-8")
        sourcedb.import_text(self.ws, self.con)
        out, _, _ = self.run_here("trace", "551.1")
        self.assertIn(f"fetched {FIRST}, sha256 ", out)
        self.assertIn(f"; text gathered by hand at {gathered}", out)

    def test_an_empty_page_is_failed_as_fetch_says(self):
        self.fetch(FIRST, (200, None), annual=(200, "text/html", b""))
        entry = {e.key: e for e in inventory.inventory(self.ws, self.con)}["S1"]
        self.assertEqual((entry.status, entry.fetched_at, entry.tried_at), ("failed", "", FIRST))

    def test_one_failure_alone_is_failed(self):
        self.fetch(FIRST, (404, "HTTP 404"))
        self.assertEqual({e.key: e.status for e in inventory.inventory(self.ws, self.con)}["S2"], "failed")


class OldDatabases(Dead):
    def make_old(self):
        """A database as a version from before failures were told apart made it, with a 404 for ORDERS at FIRST."""
        self.con.close()
        self.ws.database_path.unlink()
        with sqlite3.connect(self.ws.database_path) as old:
            old.execute("CREATE TABLE fetches (url TEXT PRIMARY KEY, final_url TEXT, http_status INTEGER, content_type TEXT,"
                        " bytes INTEGER, sha256 TEXT, raw_path TEXT, fetched_at TEXT, error TEXT)")
            old.execute("INSERT INTO fetches VALUES (?,?,?,?,?,?,?,?,?)", (ORDERS, ORDERS, 404, "", 0, None, None, FIRST, "HTTP 404"))
        old.close()
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)

    def test_a_404_recorded_by_an_older_version_is_one_sighting(self):
        self.make_old()
        # A 404 recorded before is one sighting: it isn't confirmed by itself, but a later one confirms it.
        sourcedb.record_sources(self.ws, self.con)
        self.assertEqual(citations.url_problem(self.ws, self.con, ORDERS)[1], "fetch_failed")
        self.fetch(LATER, (404, "HTTP 404"))
        self.assertEqual(self.orders().status, "source_gone")

    def test_an_older_version_can_still_record_a_fetch(self):
        # Pyrite's mirror, or an older clone, writes a fetch as the nine values its table had. A database this version
        # has opened still takes them.
        self.make_old()
        self.fetch(LATER, (404, "HTTP 404"))
        self.assertEqual(len(list(self.con.execute("PRAGMA table_info(fetches)"))), 9)
        self.con.execute("INSERT OR REPLACE INTO fetches VALUES (?,?,?,?,?,?,?,?,?)",
                         (ORDERS, ORDERS, 404, "", 0, None, None, "2026-12-01T13:00:00Z", "HTTP 404"))
        # What it recorded is a sighting this version didn't make, so its own record of the failure no longer stands:
        # the 404 counts once, from when it was seen.
        self.assertEqual(self.orders().status, "fetch_failed")
        self.assertIn("2026-12-01T13:00:00Z", self.orders().detail)

    def test_a_fetches_table_with_two_more_columns_is_brought_back_to_nine(self):
        # A build between two releases kept a failure's kind and since when on `fetches` itself, as two more columns,
        # where a nine-value insert, as an older version or Pyrite's mirror writes, fails.
        self.con.close()
        self.ws.database_path.unlink()
        with sqlite3.connect(self.ws.database_path) as wide:
            wide.execute("CREATE TABLE fetches (url TEXT PRIMARY KEY, final_url TEXT, http_status INTEGER, content_type TEXT,"
                         " bytes INTEGER, sha256 TEXT, raw_path TEXT, fetched_at TEXT, error TEXT, error_kind TEXT, failed_since TEXT)")
            wide.execute("INSERT INTO fetches VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (ORDERS, ORDERS, 404, "", 0, None, None, SOON, "HTTP 404", "gone", FIRST))
            wide.execute("INSERT INTO fetches VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (ANNUAL, ANNUAL, 200, "text/html", 10, "abc", "data/raw/a.html", FIRST, None, None, None))
        wide.close()
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)
        self.assertEqual([row[1] for row in self.con.execute("PRAGMA table_info(fetches)")],
                         ["url", "final_url", "http_status", "content_type", "bytes", "sha256", "raw_path", "fetched_at", "error"])
        self.assertEqual(self.con.execute("SELECT url, http_status, fetched_at FROM fetches ORDER BY url").fetchall(),
                         [(ANNUAL, 200, FIRST), (ORDERS, 404, SOON)])
        # The kind and the time it was recorded with are kept, so the first 404 still counts from FIRST.
        self.assertEqual(sourcedb.failure(self.con, ORDERS), ("gone", FIRST, SOON))
        self.con.execute("INSERT OR REPLACE INTO fetches VALUES (?,?,?,?,?,?,?,?,?)",
                         (ORDERS, ORDERS, 404, "", 0, None, None, SOON, "HTTP 404"))
        # Opened again, nothing changes.
        self.con.close()
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)
        self.assertEqual(sourcedb.failure(self.con, ORDERS), ("gone", FIRST, SOON))

    def test_an_old_failure_of_unknown_kind_is_never_taken_for_a_missing_host(self):
        self.fetch(FIRST, (None, "URLError: <urlopen error [Errno -2] Name or service not known>"))
        self.con.execute("DELETE FROM fetch_failures")
        self.fetch(LATER, (None, NO_SUCH_HOST))
        self.assertEqual(self.orders().status, "fetch_failed")


if __name__ == "__main__":
    unittest.main()
