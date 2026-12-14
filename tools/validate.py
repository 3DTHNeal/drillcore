#!/usr/bin/env python3
"""The validation benchmark: how often the checks catch an error planted in notes and drafts, and how often they flag a
claim that is right.

The corpus in validation/corpus/ is fictional. Each case is a set of sources (HTML pages), a note written from them and
a draft written from the note, every claim in them correct, and a case.toml that lists each claim: the line it's on,
the text that states it, and what kind of claim it is. From each claim this makes variants, each a copy of the note or
draft with that one claim changed and nothing else:

- errors, which the checks should flag: digits changed by rule (the last moved by one, the second by five, two
  neighbours swapped), a quotation with a word dropped or two swapped, a working's sign flipped, and the errors a case
  names for a claim, such as the figure of another period, another line, scale or source;
- correct variants a case names, which say the same thing another way (a rounding, "million" spelled out, curly quotes),
  and the clean claims themselves, which the checks should pass.

Each note variant is judged against the sources by `check --strict`, and its figures by `figures` too, and each draft
variant by `assay` against the clean note, all run as a user runs them, on a workspace made for the run. A claim's outcome is the worst verdict reported on
its line about it: fail, warn, not judged or pass.

    python tools/validate.py            run it and print the summary
    python tools/validate.py --write    write validation/results.json and validation/RESULTS.md
    python tools/validate.py --check    exit 1 unless the published results are what a run gives now
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import math
import operator
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import assay
from drillcore import __version__, identity, sourcedb

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "validation" / "corpus"
RESULTS = ROOT / "validation" / "results.json"
REPORT = ROOT / "validation" / "RESULTS.md"
KINDS = ("figure", "quote", "working")
OUTCOMES = ("fail", "warn", "not judged", "pass")  # worst first
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
SEPARATORS = ",."


class CorpusError(ValueError):
    """A case that can't be read as written: the corpus is the ground truth, so a mistake in it stops the run."""


# The rules that plant an error. Each takes the text that states a claim and gives it with the error, or None where the
# rule can't apply. A figure rule changes the first number in the text only.

def _first_number(text: str) -> re.Match[str] | None:
    return NUMBER.search(text)


def _digits_changed(text: str, change: Callable[[list[str]], bool]) -> str | None:
    found = _first_number(text)
    if not found:
        return None
    chars = list(found.group())
    if not change(chars):
        return None
    return text[:found.start()] + "".join(chars) + text[found.end():]


def last_digit(text: str) -> str | None:
    """The last digit moved by one: up, or down from 9. The smallest error a figure can carry."""
    def change(chars: list[str]) -> bool:
        at = max(i for i, c in enumerate(chars) if c.isdigit())
        chars[at] = "8" if chars[at] == "9" else str(int(chars[at]) + 1)
        return True
    return _digits_changed(text, change)


def inner_digit(text: str) -> str | None:
    """The second digit moved by five: a gross error. None for a figure of one digit."""
    def change(chars: list[str]) -> bool:
        places = [i for i, c in enumerate(chars) if c.isdigit()]
        if len(places) < 2:
            return False
        chars[places[1]] = str((int(chars[places[1]]) + 5) % 10)
        return True
    return _digits_changed(text, change)


def transpose(text: str) -> str | None:
    """The first two neighbouring digits that differ swapped, across a separator if one stands between them."""
    def change(chars: list[str]) -> bool:
        places = [i for i, c in enumerate(chars) if c.isdigit()]
        for a, b in zip(places, places[1:], strict=False):
            if chars[a] != chars[b]:
                chars[a], chars[b] = chars[b], chars[a]
                return True
        return False
    return _digits_changed(text, change)


def flip_sign(text: str) -> str:
    """A working's result with its sign turned over; one written without a sign becomes negative."""
    if text[:1] == "+":
        return "-" + text[1:]
    if text[:1] in "-−":
        return "+" + text[1:]
    return "-" + text


def drop_word(text: str) -> str | None:
    """A quotation with its middle word left out."""
    words = text.split()
    if len(words) < 3:
        return None
    del words[len(words) // 2]
    return " ".join(words)


def swap_words(text: str) -> str | None:
    """A quotation with its middle word and the one after it swapped. None when they're the same word."""
    words = text.split()
    at = len(words) // 2
    if at + 1 >= len(words) or words[at] == words[at + 1]:
        return None
    words[at], words[at + 1] = words[at + 1], words[at]
    return " ".join(words)


AUTO: dict[str, tuple[tuple[str, Callable[[str], str | None]], ...]] = {
    "figure": (("last_digit", last_digit), ("inner_digit", inner_digit), ("transpose", transpose)),
    "working": (("last_digit", last_digit), ("inner_digit", inner_digit), ("flip_sign", flip_sign)),
    "quote": (("drop_word", drop_word), ("swap_words", swap_words)),
}

# What each variant is, for the report. A case may name others; they're shown by their own names.
DESCRIBED = {
    "last_digit": "last digit off by one",
    "inner_digit": "second digit off by five",
    "transpose": "two digits swapped",
    "flip_sign": "sign turned over",
    "period": "figure of another period",
    "line": "figure of another line item",
    "scale": "wrong scale",
    "unit": "wrong unit",
    "superseded": "superseded figure",
    "wrong_key": "cites the wrong source",
    "input": "a working's input changed",
    "drop_word": "quotation: a word left out",
    "swap_words": "quotation: two words swapped",
    "substitute": "quotation: a word changed",
    "invented": "quotation: invented, with a figure rounding one the notes give",
    "rounded_line": "rounding of another line item's figure",
    "rounded_period": "rounding of another period's figure",
    "clean": "the claim as written",
}


@dataclass(frozen=True)
class Edit:
    find: str
    replace: str


@dataclass(frozen=True)
class Claim:
    id: str
    file: str  # "note" or "draft"
    line: str
    target: str
    kind: str
    line_no: int
    formula: str = ""
    support: str = ""
    errors: tuple[tuple[str, Edit], ...] = ()
    legit: tuple[tuple[str, Edit], ...] = ()


@dataclass
class Case:
    name: str
    title: str
    path: Path
    sources: dict[str, tuple[str, str]]
    note: str
    draft: str
    claims: list[Claim] = field(default_factory=list)

    def text(self, file: str) -> str:
        return self.note if file == "note" else self.draft


@dataclass(frozen=True)
class Variant:
    case: str
    claim: Claim
    name: str
    expect_error: bool
    text: str
    value: str  # the claim's text as this variant states it

    @property
    def line_no(self) -> int:
        return self.claim.line_no


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    verdict: str  # one of OUTCOMES, never "pass"
    item: str
    check: str
    detail: str


def _edits(case: str, claim: str, target: str, table: dict[str, Any]) -> tuple[tuple[str, Edit], ...]:
    made = []
    for name, value in table.items():
        if isinstance(value, str):
            made.append((name, Edit(target, value)))
        elif isinstance(value, dict) and set(value) == {"find", "replace"}:
            made.append((name, Edit(str(value["find"]), str(value["replace"]))))
        else:
            raise CorpusError(f"{case}: {claim}: {name} is neither a replacement nor a find and replace")
    return tuple(made)


CLAIM_KEYS = {"id", "file", "line", "target", "kind", "formula", "support", "errors", "legit"}
KEY = re.compile(r"\(([A-Z]+\d+)(?:[ ,][^)]*)?\)")


def load_case(path: Path) -> Case:
    """Read one case and check it can be the ground truth: every file it names there, every source a line cites listed,
    every claim where it says it is, once, and every field one the benchmark reads."""
    name = path.name
    try:
        spec = tomllib.loads((path / "case.toml").read_text(encoding="utf-8"))
        note, draft = ((path / f).read_text(encoding="utf-8") for f in ("note.md", "draft.md"))
    except (OSError, tomllib.TOMLDecodeError) as failed:
        raise CorpusError(f"{name}: {failed}") from failed
    sources: dict[str, tuple[str, str]] = {}
    for key, entry in spec.get("sources", {}).items():
        if not isinstance(entry, dict) or not entry.get("url") or not entry.get("file"):
            raise CorpusError(f"{name}: source {key} needs a url and a file")
        if not (path / "sources" / str(entry["file"])).is_file():
            raise CorpusError(f"{name}: source {key}: no file sources/{entry['file']}")
        sources[key] = (str(entry["url"]), str(entry["file"]))
    for text, file in ((note, "note"), (draft, "draft")):
        for key in sorted({k for k in KEY.findall(text)} - set(sources)):
            raise CorpusError(f"{name}: the {file} cites {key}, which [sources] doesn't list")
    case = Case(name, str(spec.get("title", name)), path, sources, note, draft)
    claims = spec.get("claims", [])
    if not isinstance(claims, list):
        raise CorpusError(f"{name}: claims must be an array of tables, written [[claims]]")
    seen = set()
    for raw in claims:
        claim_id = str(raw.get("id", ""))
        if not claim_id:
            raise CorpusError(f"{name}: a claim has no id")
        if claim_id in seen:
            raise CorpusError(f"{name}: two claims are called {claim_id}")
        seen.add(claim_id)
        if unknown := sorted(set(raw) - CLAIM_KEYS):
            raise CorpusError(f"{name}: {claim_id}: unknown field {', '.join(unknown)}; the fields are {', '.join(sorted(CLAIM_KEYS))}")
        for needed in ("file", "line", "target", "kind"):
            if not str(raw.get(needed, "")):
                raise CorpusError(f"{name}: {claim_id}: no {needed}")
        file, kind, target, line = (str(raw[k]) for k in ("file", "kind", "target", "line"))
        if file not in ("note", "draft"):
            raise CorpusError(f"{name}: {claim_id}: file must be note or draft")
        if kind not in KINDS:
            raise CorpusError(f"{name}: {claim_id}: kind must be one of {', '.join(KINDS)}")
        if kind == "working" and not raw.get("formula"):
            raise CorpusError(f"{name}: {claim_id}: a working needs the formula it comes from")
        at = [i for i, text in enumerate(case.text(file).splitlines(), 1) if line in text]
        if not at:
            raise CorpusError(f"{name}: {claim_id}: no line of the {file} holds {line!r}")
        if len(at) > 1:
            raise CorpusError(f"{name}: {claim_id}: {len(at)} lines of the {file} hold {line!r}")
        times = case.text(file).splitlines()[at[0] - 1].count(target)
        if times != 1:
            raise CorpusError(f"{name}: {claim_id}: {target!r} is in its line {times} times, not once")
        case.claims.append(Claim(claim_id, file, line, target, kind, at[0], str(raw.get("formula", "")), str(raw.get("support", "")),
                                 _edits(name, claim_id, target, raw.get("errors", {})), _edits(name, claim_id, target, raw.get("legit", {}))))
    return case


def load_corpus(root: Path = CORPUS) -> list[Case]:
    """Every case under `root`. A folder without a case.toml is refused, and so is a source address two cases give,
    since one workspace holds every case's sources and one would take the other's place."""
    cases = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        if not (folder / "case.toml").is_file():
            raise CorpusError(f"{folder.name}: no case.toml")
        cases.append(load_case(folder))
    owners: dict[str, str] = {}
    for case in cases:
        for url, _ in case.sources.values():
            if url in owners:
                raise CorpusError(f"{case.name}: {url} is a source of {owners[url]} too; give each case addresses of its own")
            owners[url] = case.name
    return cases


def _applied(case: Case, claim: Claim, edit: Edit, label: str) -> tuple[str, str]:
    lines = case.text(claim.file).splitlines(keepends=True)
    line = lines[claim.line_no - 1]
    if line.count(edit.find) != 1:
        raise CorpusError(f"{case.name}: {claim.id}: {label}: {edit.find!r} is not in the claim's line once")
    lines[claim.line_no - 1] = line.replace(edit.find, edit.replace)
    # An edit of the claim's own text gives its new text; one beside it (the key it cites, the quote marks) leaves it.
    value = claim.target.replace(edit.find, edit.replace) if edit.find in claim.target else claim.target
    return "".join(lines), value


def variants(case: Case) -> list[Variant]:
    """Every variant of every claim in a case: the errors the case names, then the rules' errors that differ from them,
    then the correct restatements it names. Two errors that give the same text are made once, the named one kept, and a
    restatement that gives an error's text is refused."""
    made: list[Variant] = []
    for claim in case.claims:
        texts: set[str] = set()
        named = [(n, e, True) for n, e in claim.errors]
        ruled = [(n, Edit(claim.target, changed), True) for n, rule in AUTO[claim.kind] if (changed := rule(claim.target))]
        errors: set[str] = set()
        for label, edit, error in [*named, *ruled, *[(n, e, False) for n, e in claim.legit]]:
            text, value = _applied(case, claim, edit, label)
            if not error and text in errors:
                raise CorpusError(f"{case.name}: {claim.id}: {label} gives the same text as a planted error")
            if text in texts or text == case.text(claim.file):
                continue
            if error:
                errors.add(text)
            texts.add(text)
            made.append(Variant(case.name, claim, label, error, text, value))
    return made


_OPS: dict[type, Callable[..., Any]] = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
                                        ast.USub: operator.neg, ast.UAdd: operator.pos}


def evaluate(formula: str) -> Decimal:
    """A working's formula worked out exactly, reading numbers, brackets and + - * / only."""
    def value(node: ast.AST) -> Decimal:
        if isinstance(node, ast.Expression):
            return value(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
            return Decimal(str(node.value))
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return Decimal(_OPS[type(node.op)](value(node.left), value(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return Decimal(_OPS[type(node.op)](value(node.operand)))
        raise ValueError(f"not arithmetic: {formula!r}")
    try:
        return value(ast.parse(formula, mode="eval"))
    except SyntaxError as failed:
        raise ValueError(f"not arithmetic: {formula!r}") from failed


def numbers(text: str) -> list[str]:
    return NUMBER.findall(text)


WRITTEN = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(%|per ?cent)?")


def written_in(value: str, text: str) -> bool:
    """Whether the first number of `value` is written in `text`, rounded to the places `value` gives, as it is or at a
    thousandfold scale either way (101.9 is in a table in thousands as 101,876): a check that looks only for the figure
    can't tell such a value from a right one. A percentage is looked for among percentages only."""
    found = WRITTEN.search(value)
    if not found:
        return False
    wanted = Decimal(found.group(1).replace(",", ""))
    places = Decimal(1).scaleb(wanted.as_tuple().exponent)  # type: ignore[arg-type]
    percent = bool(found.group(2))
    for other in WRITTEN.finditer(text):
        if bool(other.group(2)) != percent:
            continue
        written = Decimal(other.group(1).replace(",", ""))
        for k in (0, 3, -3, 6, -6, 9, -9):
            if (written.scaleb(-k)).quantize(places) == wanted:
                return True
    return False


def source_text(path: Path) -> str:
    """A source page's text as the tool keeps it after a fetch: read by its own HTML reader, then tidied."""
    reader = sourcedb.TextExtractor()
    reader.feed(path.read_text(encoding="utf-8"))
    return sourcedb.tidy("".join(reader.out))


def wilson(successes: float, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """The Wilson score interval for a proportion, 95% by default. None when there's nothing to estimate from.
    `successes` may be fractional, for a share of `n` units counted as if each were one trial."""
    if n == 0:
        return None
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (0.0 if successes == 0 else max(0.0, centre - half)), (1.0 if successes == n else min(1.0, centre + half))


def _key(text: str, kind: str) -> str:
    if kind == "quote":
        return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    found = numbers(text)
    return found[0].replace(",", "") if found else ""


def _names(item: str, value: str, kind: str) -> bool:
    a, b = _key(item, kind), _key(value, kind)
    if not a or not b:
        return False
    if kind == "quote":
        return a in b or b in a
    return b in [n.replace(",", "") for n in numbers(item)]


def outcome(value: str, kind: str, on_line: list[str], findings: Iterable[Finding]) -> str:
    """A claim's outcome from the findings reported on its line: the worst of those about it. A finding is about a claim
    when its item names the claim's figure or words, and about every claim on the line when it names none of them."""
    worst = len(OUTCOMES) - 1
    for found in findings:
        if _names(found.item, value, kind) or not any(_names(found.item, other, kind) for other in on_line):
            worst = min(worst, OUTCOMES.index(found.verdict))
    return OUTCOMES[worst]


def _command(home: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, identity.HOME_VARIABLE: str(home), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(ROOT / "tools" / f"{identity.SLUG}.py"), *argv], env=env, capture_output=True,
                          text=True, encoding="utf-8", check=False, timeout=900)


def _workspace(where: Path, cases: list[Case], extra: str = "") -> Path:
    done = _command(where.parent, "init", str(where), "--name", "Validation")
    if done.returncode:
        raise RuntimeError(f"init failed: {done.stderr}")
    with (where / identity.CONFIG).open("a", encoding="utf-8") as out:
        out.write(extra)
    (where / "data" / "raw").mkdir(parents=True, exist_ok=True)
    captured = [{"url": url, "text": source_text(case.path / "sources" / file), "method": "from the validation corpus"}
                for case in cases for url, file in case.sources.values()]
    (where / "data" / "raw" / "browser_capture.jsonl").write_text("".join(json.dumps(c) + "\n" for c in captured), encoding="utf-8")
    return where


def _ran(home: Path, *argv: str, writes: str = "") -> None:
    """Run a command and stop the benchmark if it didn't do its job. A check exits 1 when it finds something, so 1 is
    taken from a command that `writes` a report, and only when the report is there and nothing crashed."""
    done = _command(home, *argv)
    findings = writes and done.returncode == 1 and "Traceback" not in done.stderr and (home / "data" / writes).is_file()
    if done.returncode != 0 and not findings:
        raise RuntimeError(f"{' '.join(argv)} failed ({done.returncode}): {(done.stderr or done.stdout)[-2000:]}")


def _findings_check(path: Path) -> list[Finding]:
    verdicts = {"FAIL": "fail", "warning": "warn", "not judged": "not judged"}
    with path.open(encoding="utf-8", newline="") as rows:
        return [Finding(r["note_file"], int(r["line_no"] or 0), verdicts[r["verdict"]], r["item"], r["check"], r["detail"])
                for r in csv.DictReader(rows) if r["verdict"] in verdicts and not r["waiver"]]


# How `figures` reports a figure it couldn't confirm: not in the source (or not where the pinpoint says) is a failure,
# found only beside another period or line a warning, and no source to look in not judged.
FIGURES_VERDICT = {"not_found": "fail", "not_on_cited_page": "fail", "not_in_cited_section": "fail",
                   "beside_another_period": "warn", "beside_another_label": "warn",
                   "source_text_unavailable": "not judged", "no_source_key": "not judged"}


def _findings_figures(path: Path) -> list[Finding]:
    with path.open(encoding="utf-8", newline="") as rows:
        return [Finding(r["note_file"], int(r["line_no"] or 0), FIGURES_VERDICT[r["status"]], r["number_text"], "figures", r["detail"] or r["status"])
                for r in csv.DictReader(rows) if r["status"] in FIGURES_VERDICT]


def _figures_read(database: Path) -> set[tuple[str, int, str]]:
    """Every figure `figures` read, confirmed or not, by note, line and number. A figure it never read is one it
    didn't judge, though its report, which lists only what it couldn't confirm, leaves it out just as it leaves out a
    figure it found."""
    con = sqlite3.connect(database)
    try:
        return {(f, line, _key(text, "figure")) for f, line, text in con.execute("SELECT note_file, line_no, number_text FROM note_figures")}
    finally:
        con.close()


def _findings_assay(path: Path) -> list[Finding]:
    with path.open(encoding="utf-8", newline="") as rows:
        return [Finding(r["draft"], int(r["line_no"] or 0), r["verdict"], r["item"], r["check"], r["detail"])
                for r in csv.DictReader(rows) if r["verdict"] in ("fail", "warn") and r["check"] != "verdict" and r["line_no"] != "0"]


def _file_name(case: str, claim: str = "", variant: str = "") -> str:
    return "--".join(p for p in (case, claim, variant) if p) + ".md"


def run(corpus: Path, work: Path) -> dict[str, Any]:
    """Run the benchmark on fresh workspaces under `work` and give its results, the same for the same code and corpus."""
    cases = load_corpus(corpus)
    made = {case.name: variants(case) for case in cases}

    notes = _workspace(work / "notes", cases)
    for case in cases:
        (notes / "research" / _file_name(case.name)).write_text(case.note, encoding="utf-8")
        for v in made[case.name]:
            if v.claim.file == "note":
                (notes / "research" / _file_name(case.name, v.claim.id, v.name)).write_text(v.text, encoding="utf-8")
    _ran(notes, "sources")
    _ran(notes, "import-text")
    _ran(notes, "check", "--strict", writes="research_checks.csv")
    _ran(notes, "figures", writes="figures_not_found.csv")

    scopes = "".join(f'\n[[assay.scope]]\ndrafts = ["{case.name}.md", "{case.name}--*.md"]\nnotes = ["{_file_name(case.name)}"]\n' for case in cases)
    drafts = _workspace(work / "drafts", cases, scopes)
    (drafts / "drafts").mkdir(exist_ok=True)
    for case in cases:
        (drafts / "research" / _file_name(case.name)).write_text(case.note, encoding="utf-8")
        (drafts / "drafts" / _file_name(case.name)).write_text(case.draft, encoding="utf-8")
        for v in made[case.name]:
            if v.claim.file == "draft":
                (drafts / "drafts" / _file_name(case.name, v.claim.id, v.name)).write_text(v.text, encoding="utf-8")
    _ran(drafts, "sources")
    _ran(drafts, "import-text")
    _ran(drafts, "assay", writes="assay.csv")

    # Keyed by checker too: a case's note and its draft share a file name, each in its own workspace.
    found: dict[tuple[str, str, int], list[Finding]] = {}
    for checker, findings in (("check", _findings_check(notes / "data" / "research_checks.csv")),
                              ("figures", _findings_figures(notes / "data" / "figures_not_found.csv")),
                              ("assay", _findings_assay(drafts / "data" / "assay.csv"))):
        for f in findings:
            found.setdefault((checker, f.file, f.line), []).append(f)

    read = _figures_read(notes / "data" / identity.DATABASE)
    rows: list[dict[str, Any]] = []
    claimed: set[tuple[str, str, int]] = set()
    for case in cases:
        texts = {key: source_text(case.path / "sources" / f) for key, (_, f) in case.sources.items()}
        for claim in case.claims:
            checkers = ("check", "figures") if claim.file == "note" and claim.kind == "figure" else ("check",) if claim.file == "note" else ("assay",)
            base = _file_name(case.name)
            judged = [(base, "clean", False, claim.target, case.text(claim.file))]
            judged += [(_file_name(case.name, claim.id, v.name), v.name, v.expect_error, v.value, v.text)
                       for v in made[case.name] if v.claim is claim]
            for checker in checkers:
                neighbours = [c for c in case.claims if c.file == claim.file and c.line_no == claim.line_no
                              and (checker != "figures" or c.kind == "figure")]
                claimed.add((checker, base, claim.line_no))
                clean = ""
                for file, name, error, value, text in judged:
                    line = text.splitlines()[claim.line_no - 1]
                    targets = [value if c is claim else c.target for c in neighbours]
                    reported = found.get((checker, file, claim.line_no), [])
                    result = outcome(value, claim.kind, targets, reported)
                    if checker == "figures" and result == "pass" and (file, claim.line_no, _key(value, "figure")) not in read:
                        result = "not judged"
                    clean = clean or result
                    row: dict[str, Any] = {
                        "case": case.name, "checker": checker, "claim": claim.id, "kind": claim.kind, "variant": name,
                        "expect": "error" if error else "correct", "line": line.strip(), "outcome": result,
                        "reported": sorted({f"{f.verdict}: {f.check}: {f.item}: {f.detail}" for f in reported}),
                    }
                    if error:
                        # Flagged where the claim as written is not, or more strongly: a warning the right claim draws
                        # too doesn't tell the error from it.
                        row["told_apart"] = result in ("fail", "warn") and OUTCOMES.index(result) < OUTCOMES.index(clean)
                    if error and claim.kind == "figure":
                        cited = KEY.findall(line) or list(texts)
                        held = " ".join(texts.get(k, "") for k in cited) if claim.file == "note" else case.note
                        row["value_in_sources"] = written_in(value, held)
                    rows.append(row)

    bases = {_file_name(case.name) for case in cases}
    unclaimed = sorted({f"{key[0]}: {f.file}:{f.line}: {f.verdict}: {f.check}: {f.item}: {f.detail}"
                        for key, fs in found.items() for f in fs if f.file in bases and key not in claimed})
    return {
        "versions": {"tool": __version__, "assay": assay.__version__},
        "corpus": {"cases": len(cases), "claims": sum(len(c.claims) for c in cases),
                   "variants": sum(len(v) for v in made.values())},
        "tally": tally(rows),
        "unclaimed": unclaimed,
        "rows": rows,
    }


def tally(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, dict[str, int]]]]:
    """Counts of each outcome by checker, kind of claim and variant."""
    counts: dict[str, dict[str, dict[str, dict[str, int]]]] = {}
    for row in rows:
        cell = counts.setdefault(row["checker"], {}).setdefault(row["kind"], {}).setdefault(row["variant"], {"n": 0, **{o: 0 for o in OUTCOMES}})
        cell["n"] += 1
        cell[row["outcome"]] += 1
    return counts


# The planted errors pooled by what a check would need to see them, for the summary.
CLASSES = (
    ("a digit wrong (figures and workings)", ("last_digit", "inner_digit", "transpose", "flip_sign", "input")),
    ("a quotation's words changed", ("drop_word", "swap_words", "substitute", "invented")),
    ("cites a source that doesn't hold it", ("wrong_key",)),
    ("a true figure of another period, line or date", ("period", "line", "superseded")),
    ("a rounding of a figure for another line or period", ("rounded_line", "rounded_period")),
    ("the right digits at the wrong scale or unit", ("scale", "unit")),
)


def _rate(k: int, n: int) -> str:
    interval = wilson(k, n)
    if interval is None:
        return "–"
    return f"{100 * k / n:.0f}% ({100 * interval[0]:.0f}–{100 * interval[1]:.0f})"


def clustered(rows: list[dict[str, Any]], hit: Callable[[dict[str, Any]], bool]) -> str:
    """A rate over pooled rows, with a 95% Wilson interval taken as if there were only as many trials as claims. One
    claim gives several variants, and what makes the tool catch or miss one of them often holds for the rest, so the
    rows aren't independent and an interval that counted each as a trial would be too narrow. Counting each claim once
    is the cautious bound: right if a claim's variants always go the same way, and wider than needed otherwise."""
    if not rows:
        return "–"
    share = sum(map(hit, rows)) / len(rows)
    claims = len({(r["case"], r["claim"]) for r in rows})
    low, high = wilson(share * claims, claims) or (0.0, 1.0)
    return f"{100 * share:.0f}% ({100 * low:.0f}–{100 * high:.0f})"


def _flagged(r: dict[str, Any]) -> bool:
    return bool(r["outcome"] in ("fail", "warn"))


def _caught(r: dict[str, Any]) -> bool:
    return bool(r["outcome"] == "fail")


def _apart(r: dict[str, Any]) -> bool:
    return bool(r.get("told_apart"))


def _described(variant: str) -> str:
    return DESCRIBED.get(variant, variant.replace("_", " "))


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _table(header: str, lines: list[str]) -> list[str]:
    if not lines:
        return ["None.", ""]
    columns = header.count("|") - 1
    return [header, "|" + "---|" * columns, *lines, ""]


def render(results: dict[str, Any]) -> str:
    """The results as Markdown, for validation/RESULTS.md."""
    rows = results["rows"]
    out = [
        "# Validation results",
        "",
        "Written by `python tools/validate.py --write`; don't edit by hand. "
        "[README.md](README.md) explains what was done and how to read these figures.",
        "",
        f"Tool {results['versions']['tool']}, assay {results['versions']['assay']}. "
        f"{results['corpus']['cases']} fictional cases, {results['corpus']['claims']} claims, {results['corpus']['variants']} variants.",
        "",
        "**Caught** counts a failure. **Flagged** counts a failure or a warning. **Told apart** counts a planted error flagged where "
        "the claim as written is not flagged, or is flagged less strongly: a warning that the right claim draws as well doesn't "
        "tell the error from it.",
        "",
        "The interval in brackets is a 95% Wilson interval. In the summary and by class, where one claim gives several variants "
        "that aren't independent, it counts each claim as one trial, which is the cautious bound. In the tables by variant, "
        "where each claim gives one row, it counts each row.",
        "",
        "## Summary",
        "",
    ]
    lines = []
    for checker in ("check", "figures", "assay"):
        for label, expect in (("planted errors", "error"), ("correct claims", "correct")):
            picked = [r for r in rows if r["checker"] == checker and r["expect"] == expect]
            if picked:
                apart = clustered(picked, _apart) if expect == "error" else ""
                lines.append(f"| `{checker}` | {label} | {len(picked)} | {clustered(picked, _caught)} | {clustered(picked, _flagged)} | "
                             f"{apart} | {clustered(picked, lambda r: r['outcome'] == 'not judged')} |")
    out += _table("| Checker | Claims | n | Caught | Flagged | Told apart | Not judged |", lines)
    out += ["For planted errors, higher is better. For correct claims, caught and flagged are false alarms, and lower is better.", "",
            "## Planted errors by class", ""]
    lines = []
    for label, names in CLASSES:
        for checker in ("check", "figures", "assay"):
            picked = [r for r in rows if r["checker"] == checker and r["expect"] == "error" and r["variant"] in names]
            if picked:
                claims = len({(r["case"], r["claim"]) for r in picked})
                lines.append(f"| {label} | `{checker}` | {len(picked)} | {claims} | {clustered(picked, _caught)} | "
                             f"{clustered(picked, _flagged)} | {clustered(picked, _apart)} |")
    out += _table("| Class | Checker | Variants | Claims | Caught | Flagged | Told apart |", lines)
    for checker, heading in (("check", "Notes against sources (`check --strict`)"), ("figures", "Note figures against sources (`figures`)"),
                             ("assay", "Drafts against notes (`assay`)")):
        out += [f"## {heading}", ""]
        lines = []
        for kind, by_variant in sorted(results["tally"].get(checker, {}).items()):
            for variant, c in sorted(by_variant.items(), key=lambda kv: (kv[0] != "clean", kv[0])):
                picked = [r for r in rows if r["checker"] == checker and r["kind"] == kind and r["variant"] == variant]
                expect = picked[0]["expect"]
                apart = _rate(sum(map(_apart, picked)), len(picked)) if expect == "error" else ""
                lines.append(f"| {kind} | {_described(variant)} | {expect} | {c['n']} | {c['fail']} | {c['warn']} | {c['not judged']} | "
                             f"{c['pass']} | {_rate(c['fail'], c['n'])} | {_rate(c['fail'] + c['warn'], c['n'])} | {apart} |")
        out += _table("| Claim | Variant | Expected | n | Fail | Warn | Not judged | Pass | Caught | Flagged | Told apart |", lines)
    missed = [r for r in rows if r["expect"] == "error" and not r.get("told_apart")]
    out += ["## Planted errors not told apart", "",
            f"{len(missed)} of {sum(r['expect'] == 'error' for r in rows)}: passed, not judged, or flagged no more strongly than the "
            "claim as written. *In sources* says whether the wrong figure is itself written in what the claim is held to (the "
            "sources its line cites, for a note; the note, for a draft), at the places it gives, as it is or at a thousandfold "
            "scale. A check that looks only for the figure can't tell such a figure from a right one.", ""]
    out += _table("| Case | Checker | Claim | Variant | Line as changed | In sources | Outcome |",
                  [f"| {r['case']} | `{r['checker']}` | {r['claim']} | {_described(r['variant'])} | {_cell(r['line'])} | "
                   f"{ {True: 'yes', False: 'no'}.get(r.get('value_in_sources'), '') } | {r['outcome']} |" for r in missed])
    alarms = [r for r in rows if r["expect"] == "correct" and r["outcome"] != "pass"]
    out += ["## Correct claims flagged or not judged", "", f"{len(alarms)} of {sum(r['expect'] == 'correct' for r in rows)}.", ""]
    out += _table("| Case | Checker | Claim | Variant | Line | Outcome | Reported |",
                  [f"| {r['case']} | `{r['checker']}` | {r['claim']} | {_described(r['variant'])} | {_cell(r['line'])} | {r['outcome']} | "
                   f"{_cell('; '.join(r['reported']))} |" for r in alarms])
    out += ["## Findings on lines no claim is on", "",
            "What the checks reported on the clean notes and drafts away from every labelled claim. Each is a false alarm unless "
            "the line is wrong.", ""]
    out += [f"- {u}" for u in results["unclaimed"]] or ["None."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true", help="write validation/results.json and validation/RESULTS.md")
    group.add_argument("--check", action="store_true", help="exit 1 unless the published results are current")
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
            results = run(CORPUS, Path(work))
    except (CorpusError, RuntimeError, subprocess.TimeoutExpired) as failed:
        print(f"validate: {failed}", file=sys.stderr)
        return 2
    written = json.dumps(results, indent=1, ensure_ascii=False) + "\n"
    if args.write:
        RESULTS.write_text(written, encoding="utf-8")
        REPORT.write_text(render(results), encoding="utf-8")
        print(f"wrote {RESULTS.relative_to(ROOT)} and {REPORT.relative_to(ROOT)}")
        return 0
    if args.check:
        current = RESULTS.is_file() and json.loads(RESULTS.read_text(encoding="utf-8")) == results \
            and REPORT.is_file() and REPORT.read_text(encoding="utf-8") == render(results)
        print("the published results are current" if current else "the published results are out of date: run tools/validate.py --write")
        return 0 if current else 1
    summary = render(results).split("## Notes against sources")[0]  # the summary and the classes
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
