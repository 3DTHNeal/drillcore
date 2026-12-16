"""A cited address that isn't there: what `fetch` records of a failure, and how `check` holds a citation to it.

A page that answers 404 or 410, or a host that doesn't exist, fails its citation only once a later fetch, an hour or
more after the first, answers the same: a page can be missing for a moment while a site is rebuilt. A timeout or a
server error is never more than not judged, and a refusal (401, 403, 429, 451) is recorded and not judged, with what to
do instead of asking again. Nothing here reaches the network: each fetch is answered by a stand-in."""
import json
import shutil
import socket
import sqlite3
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from support import CODE_ROOT, run_cli

from drillcore import citations, identity, research, sourcedb, workspace

ANNUAL = "https://example.com/northbridge/annual-2025.html"
ORDERS = "https://example.com/northbridge/orders.html"
ANNUAL_PAGE = (200, "text/html", b"<title>Annual Report 2025</title><table><tr><th>Revenue, $M</th><td>551.1</td><td>572.5</td></tr>"
                                  b"<tr><th>Gross margin</th><td>41.2%</td><td>44.9%</td></tr>"
                                  b"<tr><th>Staff at year end</th><td>1,757</td><td>1,820</td></tr></table>"
                                  b"<p>Research spending fell to $77.3M.</p>")
NO_SUCH_HOST = f"{sourcedb.NO_SUCH_HOST}URLError: <urlopen error [Errno -2] Name or service not known>"
FIRST, SOON, LATER = "2026-12-01T09:00:00Z", "2026-12-01T09:20:00Z", "2026-12-01T11:00:00Z"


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
        patch = mock.patch.object(sourcedb, "dns_works", return_value=True)
        self.dns = patch.start()
        self.addCleanup(patch.stop)

    def fetch(self, at, orders, annual=ANNUAL_PAGE, retry=True):
        """Fetch the example's sources at the time `at`, ORDERS answering (status, error)."""
        def get(url):
            if url == ANNUAL:
                status, kind, body = annual
                return status, kind, url, body, None if status == 200 else f"HTTP {status}"
            status, error = orders
            return status, "text/plain", url, b"Order book $95.4M" if status == 200 and error is None else b"", error
        sourcedb.record_sources(self.ws, self.con)
        with mock.patch.object(sourcedb, "now", return_value=at):
            sourcedb.fetch(self.ws, self.con, retry_failed=retry, get=get, say=lambda _: None)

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

    def fail_with(self, reason):
        with mock.patch.object(sourcedb.OPENER, "open", side_effect=urllib.error.URLError(reason)), \
                mock.patch.object(sourcedb, "polite_wait"):
            return sourcedb.http_get("https://no-such-host.example/page")

    def test_a_host_that_doesnt_exist_is_said_so(self):
        status, _, _, _, error = self.fail_with(socket.gaierror(socket.EAI_NONAME, "Name or service not known"))
        self.assertIsNone(status)
        self.assertEqual(sourcedb.failure_kind(status, error), "no_such_host")

    def test_a_lookup_that_failed_for_now_is_only_a_failure(self):
        status, _, _, _, error = self.fail_with(socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution"))
        self.assertEqual(sourcedb.failure_kind(status, error), "failed")
        status, _, _, _, error = self.fail_with(TimeoutError("timed out"))
        self.assertEqual(sourcedb.failure_kind(status, error), "failed")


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
        recorded = "SELECT error_kind, failed_since FROM fetches WHERE url=?"
        self.assertEqual(self.con.execute(recorded, (ORDERS,)).fetchone(), (None, None))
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
        self.assertIn("no such host", found.detail)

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


class OldDatabases(Dead):
    def test_a_database_made_before_failures_were_told_apart_gains_the_columns(self):
        self.con.close()
        self.ws.database_path.unlink()
        with sqlite3.connect(self.ws.database_path) as old:
            old.execute("CREATE TABLE fetches (url TEXT PRIMARY KEY, final_url TEXT, http_status INTEGER, content_type TEXT,"
                        " bytes INTEGER, sha256 TEXT, raw_path TEXT, fetched_at TEXT, error TEXT)")
            old.execute("INSERT INTO fetches VALUES (?,?,?,?,?,?,?,?,?)", (ORDERS, ORDERS, 404, "", 0, None, None, FIRST, "HTTP 404"))
        old.close()
        self.con = sourcedb.connect(self.ws)
        self.addCleanup(self.con.close)
        columns = {row[1] for row in self.con.execute("PRAGMA table_info(fetches)")}
        self.assertLessEqual({"error_kind", "failed_since"}, columns)
        # A 404 recorded before is one sighting: it isn't confirmed by itself, but a later one confirms it.
        sourcedb.record_sources(self.ws, self.con)
        self.assertEqual(citations.url_problem(self.ws, self.con, ORDERS)[1], "fetch_failed")
        self.fetch(LATER, (404, "HTTP 404"))
        self.assertEqual(self.orders().status, "source_gone")

    def test_an_old_failure_of_unknown_kind_is_never_taken_for_a_missing_host(self):
        self.fetch(FIRST, (None, "URLError: <urlopen error [Errno -2] Name or service not known>"))
        self.con.execute("UPDATE fetches SET error_kind=NULL, failed_since=NULL")
        self.fetch(LATER, (None, NO_SUCH_HOST))
        self.assertEqual(self.orders().status, "fetch_failed")


if __name__ == "__main__":
    unittest.main()
