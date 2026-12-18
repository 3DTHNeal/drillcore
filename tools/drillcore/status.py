"""`status`: what's out of date in the workspace and the command to run next.

It reads and writes nothing of the workspace's: the database is opened read-only, or not at all when there's none
yet, and what the notes cite now is read into a database in memory, to compare with what `sources` last recorded.
"""
import argparse
import contextlib
import platform
import shutil
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from . import identity, overlap, record, sourcedb
from .workspace import Workspace


def read_only(ws: Workspace) -> sqlite3.Connection | None:
    """The workspace's database opened so nothing can be written to it, or None when there's none yet."""
    if not ws.database_path.is_file():
        return None
    return sqlite3.connect(ws.database_path.resolve().as_uri() + "?mode=ro", uri=True)


def table(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def cited(con: sqlite3.Connection) -> set[tuple[str, str | None, str]]:
    return {(note, key, url) for note, key, url in con.execute(
        "SELECT note_file, source_key, url FROM sources WHERE origin IN ('cited', 'r_page')")}


def cited_now(ws: Workspace) -> set[tuple[str, str | None, str]]:
    """What the notes cite as they stand, read as `sources` reads them, into a database in memory."""
    with contextlib.closing(sqlite3.connect(":memory:")) as memory:
        memory.executescript(sourcedb.SCHEMA)
        sourcedb.record_sources(ws, memory)
        return cited(memory)


def when(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def changed_since(paths: list[Path], stamp: str) -> bool:
    """Whether any of the files was written after a time the database records."""
    after = when(stamp).timestamp()
    return any(path.stat().st_mtime > after for path in paths)


def source_states(con: sqlite3.Connection) -> Counter[str]:
    """How each address the notes cite stands: with text, made up, refused, failed or not fetched."""
    texts = {url for (url,) in con.execute("SELECT url FROM documents")}
    fetched = {url: (status, error or "") for url, status, error in con.execute("SELECT url, http_status, error FROM fetches")}
    local = {address for (address,) in con.execute("SELECT address FROM local_files")}
    states: Counter[str] = Counter()
    for (url,) in con.execute("SELECT DISTINCT url FROM sources"):
        if url in texts:
            states["with text"] += 1
        elif url.startswith(sourcedb.LOCAL):
            states["imported file" if url in local else "file to import"] += 1
        elif url not in fetched:
            states["not fetched"] += 1
        elif fetched[url][1].startswith(sourcedb.RESERVED_SAID):
            states["made up"] += 1
        elif fetched[url][0] in sourcedb.REFUSED:
            states["refused"] += 1
        else:
            states["failed"] += 1
    return states


ORDER = ("with text", "not fetched", "made up", "refused", "failed", "file to import", "imported file")


def run(args: argparse.Namespace, ws: Workspace) -> int:
    lines: list[tuple[str, str]] = [("workspace", f"{ws.root}" + (f" (named by {ws.origin})" if ws.origin
                                                                    else " (the example)" if ws.is_example else ""))]
    notes, drafts = sourcedb.note_files(ws), overlap.draft_files(ws)
    lines.append(("notes", f"{len(notes)} in {sourcedb.notes_folder(ws)}, {len(drafts)} draft{'' if len(drafts) == 1 else 's'}"))
    pdf = shutil.which("pdftotext")
    tools = f"Python {platform.python_version()}; pdftotext {'found' if pdf else 'not found (needed to read PDF sources)'}"
    next_ = ""
    if not notes:
        next_ = f"put your notes, as Markdown files, in {sourcedb.notes_folder(ws)}"
    opened = read_only(ws)
    if opened is None:
        lines.append(("sources", "none recorded yet"))
        next_ = next_ or f"`{identity.SLUG} sources`, to record the addresses the notes cite"
    else:
        with contextlib.closing(opened) as con:
            next_ = summarise(ws, con, notes, drafts, lines, next_)
    lines.append(("tools", tools))
    width = max(len(name) for name, _ in lines)
    for name, said in lines:
        print(f"{name:<{width}}  {said}")
    print(f"Next: {next_ or 'nothing is out of date.'}")
    return 0


def summarise(ws: Workspace, con: sqlite3.Connection, notes: list[Path], drafts: list[Path],
              lines: list[tuple[str, str]], next_: str) -> str:
    """Add what the database says to `lines`, and return the command to run next."""
    def need(command: str, why: str) -> None:
        nonlocal next_
        next_ = next_ or f"`{identity.SLUG} {command}`, {why}"

    if not table(con, "sources"):
        lines.append(("sources", "none recorded yet"))
        need("sources", "to record the addresses the notes cite")
        return next_
    stale_sources = notes and cited(con) != cited_now(ws)
    states = source_states(con)
    said = ", ".join(f"{states[state]} {state}" for state in ORDER if states[state]) or "none cited"
    lines.append(("sources", said + ("; the notes cite other addresses now than `sources` last recorded" if stale_sources else "")))
    if stale_sources:
        need("sources", "since the notes changed what they cite")
    if states["not fetched"]:
        need("fetch", f"to fetch the {states['not fetched']} not fetched")
    missing = states["made up"] + states["refused"] + states["failed"]
    if missing and not states["with text"]:
        need("import-text", "to load text gathered by hand" + (", or `fetch --retry-failed` for those that failed"
                                                               if states["failed"] else ""))
    if table(con, "index_state"):
        current = sourcedb.index_is_current(con)
        lines.append(("index", "current" if current else "out of date: text was added, changed or removed since `index` "
                      "(search builds it again itself)" if table(con, "documents_fts") else "not built"))
    check = last_check(con)
    if check is None:
        lines.append(("check", "never run"))
        if notes:
            need("check", "to check the notes against their sources")
    else:
        ran_at, counts, digest = check
        notes_changed = digest != record.digest(ws)
        lines.append(("check", f"last run {ran_at}: {counts.get('failed', 0)} failed, {counts.get('warnings', 0)} warnings, "
                      f"{counts.get('not judged', 0)} not judged" + ("; the notes have changed since" if notes_changed else "")))
        if notes_changed:
            need("check", "since the notes changed")
    if drafts:
        judged = last_assays(con)
        unjudged = [draft.name for draft in drafts if draft.name not in judged
                 or changed_since([draft, *notes], judged[draft.name][0])]
        failed = sum(1 for _, verdict in judged.values() if verdict == "fail")
        lines.append(("assay", f"{len(judged)} of {len(drafts)} drafts judged, {failed} failed"
                      + (f"; not judged since a change: {', '.join(unjudged)}" if unjudged else "")))
        if unjudged:
            need("assay", "to judge the drafts against the notes")
    proofed = ws.data / "proof.csv"
    if drafts:
        lines.append(("proof", f"last written {datetime.fromtimestamp(proofed.stat().st_mtime, UTC):%Y-%m-%dT%H:%M:%SZ}"
                      if proofed.is_file() else "never run"))
    if missing:
        need("import-text", f"to load the text of the {missing} cited source{'' if missing == 1 else 's'} with none"
             + (", or `fetch --retry-failed` for those that failed" if states["failed"] else ""))
    if check and check[1].get("failed"):
        need("review", "to step through what `check` failed beside its source")
    return next_


def last_check(con: sqlite3.Connection) -> tuple[str, dict[str, int], str] | None:
    """When `check` last ran, its counts and the digest of the notes it read, or None when it hasn't kept any."""
    if not (table(con, "runs") and table(con, "run_counts")):
        return None
    run = con.execute("SELECT runs.id, runs.ran_at FROM runs WHERE command='check' AND id IN (SELECT run FROM run_counts) "
                      "ORDER BY id DESC LIMIT 1").fetchone()
    if not run:
        return None
    kept = dict(con.execute("SELECT measure, value FROM run_counts WHERE run=?", (run[0],)).fetchall())
    digest = kept.pop(record.NOTES, "")
    return run[1], {measure: int(value) for measure, value in kept.items() if value.isdigit()}, digest


def last_assays(con: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """When each draft was last judged, and its verdict."""
    if not table(con, "assay_verdicts"):
        return {}
    found: dict[str, tuple[str, str]] = {}
    for draft, verdict, at in con.execute("SELECT draft, verdict, judged_at FROM assay_verdicts ORDER BY judged_at, rowid"):
        found[draft] = (at, verdict)
    return found
