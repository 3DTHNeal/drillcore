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


def load_case(path: Path) -> Case:
    """Read one case and check every claim is where it says it is, once."""
    name = path.name
    try:
        spec = tomllib.loads((path / "case.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as failed:
        raise CorpusError(f"{name}: case.toml: {failed}") from failed
    sources = {key: (str(entry["url"]), str(entry["file"])) for key, entry in spec.get("sources", {}).items()}
    case = Case(name, str(spec.get("title", name)), path, sources,
                (path / "note.md").read_text(encoding="utf-8"), (path / "draft.md").read_text(encoding="utf-8"))
    seen = set()
    for raw in spec.get("claims", []):
        claim_id = str(raw.get("id", ""))
        if not claim_id or claim_id in seen:
            raise CorpusError(f"{name}: a claim has no id, or one another claim has: {claim_id!r}")
        seen.add(claim_id)
        file, kind, target, line = (str(raw.get(k, "")) for k in ("file", "kind", "target", "line"))
        if file not in ("note", "draft"):
            raise CorpusError(f"{name}: {claim_id}: file must be note or draft")
        if kind not in KINDS:
            raise CorpusError(f"{name}: {claim_id}: kind must be one of {', '.join(KINDS)}")
        at = [i for i, text in enumerate(case.text(file).splitlines(), 1) if line in text]
        if not at:
            raise CorpusError(f"{name}: {claim_id}: no line of the {file} holds {line!r}")
        if len(at) > 1:
            raise CorpusError(f"{name}: {claim_id}: {len(at)} lines of the {file} hold {line!r}")
        if case.text(file).splitlines()[at[0] - 1].count(target) != 1:
            raise CorpusError(f"{name}: {claim_id}: {target!r} is not in its line once")
        case.claims.append(Claim(claim_id, file, line, target, kind, at[0], str(raw.get("formula", "")), str(raw.get("support", "")),
                                 _edits(name, claim_id, target, raw.get("errors", {})), _edits(name, claim_id, target, raw.get("legit", {}))))
    return case


def load_corpus(root: Path = CORPUS) -> list[Case]:
    return [load_case(p) for p in sorted(root.iterdir()) if (p / "case.toml").is_file()]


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
    then the correct restatements it names. Two variants that give the same text are made once, the named one kept."""
    made: list[Variant] = []
    for claim in case.claims:
        texts: set[str] = set()
        named = [(n, e, True) for n, e in claim.errors]
        ruled = [(n, Edit(claim.target, changed), True) for n, rule in AUTO[claim.kind] if (changed := rule(claim.target))]
        for label, edit, error in [*named, *ruled, *[(n, e, False) for n, e in claim.legit]]:
            text, value = _applied(case, claim, edit, label)
            if text in texts or text == case.text(claim.file):
                continue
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


def written_in(value: str, text: str) -> bool:
    """Whether the first number of `value` is written in `text`, as it is or at a thousandfold scale (1,197.3 is in a
    table in thousands as 1,197,342): a check that looks only for the figure can't tell such a value from a right one."""
    found = numbers(value)
    if not found:
        return False
    whole, _, places = found[0].replace(",", "").partition(".")
    for other in numbers(text):
        o_whole, _, o_places = other.replace(",", "").partition(".")
        if (o_whole + o_places).startswith(whole + places) and len(o_whole) - len(whole) in (0, 3, 6, 9):
            return True
    return False


def source_text(path: Path) -> str:
    """A source page's text as the tool keeps it after a fetch: read by its own HTML reader, then tidied."""
    reader = sourcedb.TextExtractor()
    reader.feed(path.read_text(encoding="utf-8"))
    return sourcedb.tidy("".join(reader.out))


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """The Wilson score interval for a proportion, 95% by default. None when there's nothing to estimate from."""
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


def _ran(home: Path, *argv: str) -> None:
    done = _command(home, *argv)
    if done.returncode not in (0, 1):
        raise RuntimeError(f"{' '.join(argv)} failed ({done.returncode}): {done.stderr[-2000:]}")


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
    for argv in (("sources",), ("import-text",), ("check", "--strict"), ("figures",)):
        _ran(notes, *argv)

    scopes = "".join(f'\n[[assay.scope]]\ndrafts = ["{case.name}*.md"]\nnotes = ["{_file_name(case.name)}"]\n' for case in cases)
    drafts = _workspace(work / "drafts", cases, scopes)
    (drafts / "drafts").mkdir(exist_ok=True)
    for case in cases:
        (drafts / "research" / _file_name(case.name)).write_text(case.note, encoding="utf-8")
        (drafts / "drafts" / _file_name(case.name)).write_text(case.draft, encoding="utf-8")
        for v in made[case.name]:
            if v.claim.file == "draft":
                (drafts / "drafts" / _file_name(case.name, v.claim.id, v.name)).write_text(v.text, encoding="utf-8")
    for argv in (("sources",), ("import-text",), ("assay",)):
        _ran(drafts, *argv)

    # Keyed by checker too: a case's note and its draft share a file name, each in its own workspace.
    found: dict[tuple[str, str, int], list[Finding]] = {}
    for checker, findings in (("check", _findings_check(notes / "data" / "research_checks.csv")),
                              ("figures", _findings_figures(notes / "data" / "figures_not_found.csv")),
                              ("assay", _findings_assay(drafts / "data" / "assay.csv"))):
        for f in findings:
            found.setdefault((checker, f.file, f.line), []).append(f)

    rows: list[dict[str, Any]] = []
    claimed: set[tuple[str, str, int]] = set()
    for case in cases:
        texts = " ".join(source_text(case.path / "sources" / f) for _, f in case.sources.values())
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
                for file, name, error, value, text in judged:
                    targets = [value if c is claim else c.target for c in neighbours]
                    reported = found.get((checker, file, claim.line_no), [])
                    row: dict[str, Any] = {
                        "case": case.name, "checker": checker, "claim": claim.id, "kind": claim.kind, "variant": name,
                        "expect": "error" if error else "correct", "line": text.splitlines()[claim.line_no - 1].strip(),
                        "outcome": outcome(value, claim.kind, targets, reported),
                        "reported": sorted({f"{f.verdict}: {f.check}: {f.item}: {f.detail}" for f in reported}),
                    }
                    if error and claim.kind == "figure":
                        row["value_in_sources"] = written_in(value, texts if claim.file == "note" else case.note)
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
    ("a quotation's words changed", ("drop_word", "swap_words", "substitute")),
    ("cites a source that doesn't hold it", ("wrong_key",)),
    ("a true figure of another period, line or date", ("period", "line", "superseded")),
    ("the right digits at the wrong scale or unit", ("scale", "unit")),
)


def _rate(k: int, n: int) -> str:
    interval = wilson(k, n)
    if interval is None:
        return "–"
    return f"{100 * k / n:.0f}% ({100 * interval[0]:.0f}–{100 * interval[1]:.0f})"


def _pooled(rows: list[dict[str, Any]], **match: str) -> dict[str, int]:
    picked = [r for r in rows if all(r[k] == v for k, v in match.items())]
    return {"n": len(picked), **{o: sum(r["outcome"] == o for r in picked) for o in OUTCOMES}}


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
        "Rates are of the claims in the row, with a 95% Wilson interval in brackets. **Caught** counts a failure; "
        "**flagged** counts a failure or a warning.",
        "",
        "## Summary",
        "",
        "| Checker | Claims | n | Caught | Flagged | Not judged |",
        "|---|---|---|---|---|---|",
    ]
    for checker in ("check", "figures", "assay"):
        for label, expect in (("planted errors", "error"), ("correct claims", "correct")):
            c = _pooled(rows, checker=checker, expect=expect)
            out.append(f"| `{checker}` | {label} | {c['n']} | {_rate(c['fail'], c['n'])} | {_rate(c['fail'] + c['warn'], c['n'])} | "
                       f"{_rate(c['not judged'], c['n'])} |")
    out += ["", "For planted errors, higher is better; for correct claims, every rate is a false alarm and lower is better.", "",
            "## Planted errors by class", "", "| Class | Checker | n | Caught | Flagged |", "|---|---|---|---|---|"]
    for label, names in CLASSES:
        for checker in ("check", "figures", "assay"):
            picked = [r for r in rows if r["checker"] == checker and r["expect"] == "error" and r["variant"] in names]
            if picked:
                fails = sum(r["outcome"] == "fail" for r in picked)
                flags = sum(r["outcome"] in ("fail", "warn") for r in picked)
                out.append(f"| {label} | `{checker}` | {len(picked)} | {_rate(fails, len(picked))} | {_rate(flags, len(picked))} |")
    out.append("")
    for checker, heading in (("check", "Notes against sources (`check --strict`)"), ("figures", "Note figures against sources (`figures`)"),
                             ("assay", "Drafts against notes (`assay`)")):
        out += [f"## {heading}", "", "| Claim | Variant | Expected | n | Fail | Warn | Not judged | Pass | Caught | Flagged |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for kind, by_variant in sorted(results["tally"].get(checker, {}).items()):
            for variant, c in sorted(by_variant.items(), key=lambda kv: (kv[0] != "clean", kv[0])):
                expect = next(r["expect"] for r in rows if r["checker"] == checker and r["kind"] == kind and r["variant"] == variant)
                out.append(f"| {kind} | {DESCRIBED.get(variant, variant.replace('_', ' '))} | {expect} | {c['n']} | {c['fail']} | {c['warn']} | "
                           f"{c['not judged']} | {c['pass']} | {_rate(c['fail'], c['n'])} | {_rate(c['fail'] + c['warn'], c['n'])} |")
        out.append("")
    missed = [r for r in rows if r["expect"] == "error" and r["outcome"] in ("pass", "not judged")]
    out += ["## Planted errors not flagged", "", f"{len(missed)} of {sum(r['expect'] == 'error' for r in rows)}. "
            "*In sources* says whether the wrong figure is itself written in what the claim is held to (the cited sources for a note, "
            "the note for a draft), so a check that looks only for the figure can't tell it from a right one.", "",
            "| Case | Checker | Claim | Variant | Line as changed | In sources | Outcome |", "|---|---|---|---|---|---|---|"]
    for r in missed:
        shown = r["line"].replace("|", "\\|")
        within = {True: "yes", False: "no"}.get(r.get("value_in_sources"), "")
        out.append(f"| {r['case']} | `{r['checker']}` | {r['claim']} | {DESCRIBED.get(r['variant'], r['variant'])} | {shown} | {within} | {r['outcome']} |")
    alarms = [r for r in rows if r["expect"] == "correct" and r["outcome"] != "pass"]
    out += ["", "## Correct claims flagged", "", f"{len(alarms)} of {sum(r['expect'] == 'correct' for r in rows)}.", "",
            "| Case | Checker | Claim | Variant | Line | Outcome | Reported |", "|---|---|---|---|---|---|---|"]
    for r in alarms:
        reported = "; ".join(r["reported"]).replace("|", "\\|")
        out.append(f"| {r['case']} | `{r['checker']}` | {r['claim']} | {DESCRIBED.get(r['variant'], r['variant'].replace('_', ' '))} | "
                   f"{r['line'].replace('|', chr(92) + '|')} | {r['outcome']} | {reported} |")
    out += ["", "## Findings on lines no claim is on", "",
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
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        results = run(CORPUS, Path(work))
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
    summary = render(results).split("## Notes against sources")[0]
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
