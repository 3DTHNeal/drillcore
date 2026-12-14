"""Reported statistics, recomputed: `drillcore stats`.

A paper, or notes on one, reports a test as its statistic, degrees of freedom and p-value, as APA style writes it:
"t(28) = 2.10, p = .045". The three must agree, and text an assistant wrote often gives a p-value the statistic can't
give, or a significance the numbers don't bear. This reads each such result in the drafts and the notes and works the
p-value out again from the statistic and its degrees of freedom:

- `t(df)`, `F(df1, df2)`, `χ2(df)` (or `chi2`, `χ²`, `X2`, with an optional `N = 90` after the degrees of freedom),
  `r(df)` (or `r = .32, n = 50`, read as df = n - 2) and `z`, each followed in its sentence by `p = .045`, `p < .05`,
  `p > .05`, `p ≤ .05` or `p ≥ .05`. Other values may stand between, such as an effect size: "t(28) = 2.10, d = 0.79,
  p = .045". Italics, a minus sign, a decimal df (a Welch test's) and spaces are read as written.
- The p-value is two-tailed, worked out with the statistic's rounding allowed for: "2.10" is anything from 2.095 to
  2.105, so p can be anything in the range those give, and a reported "p = .045" is anything from .0445 to .0455. A
  result passes when the ranges meet, or for "p < .05" when some p in the range is below .05. "p = .000" means below
  .0005, as the place it's written to allows.
- A result that doesn't agree fails. When it's significant at .05 one way and not the other, the finding says so.
  When the p reported is half the two-tailed one, as a one-tailed test gives, it passes if the sentence says the test
  was one-tailed (or one-sided, or directional). If it doesn't, an exact p to three places is a warning, since that's
  no chance agreement; anything coarser fails, saying it would agree as a one-tailed test.
- A statistic that can't be, r beyond ±1, a negative F or χ², a p above 1, fails.

And GRIM, the granularity test: a mean of answers that are whole numbers, as a rating scale or a count gives, can only
be a whole total over N. "M = 3.49, N = 25" is no such mean, since 25 answers give 3.48 or 3.52. It's a warning, since
the answers may not be whole numbers (a mean of several items, or of ages in years and months). A mean with more
answers than its places can tell apart (N of 100 or more for two places) can't be tested, and isn't.

Code spans and fenced blocks aren't read. Nothing is fetched and nothing is run. Results go in data/stats.csv;
`stats` exits 1 on a failure.
"""
import argparse
import csv
import math
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from . import judge, sourcedb
from .drafts import read_draft
from .overlap import draft_files
from .workspace import Workspace

PASS, WARN, FAIL = "pass", "warn", "fail"
REPORT = "stats.csv"
ALPHA = 0.05

# ---------------------------------------------------------------- the distributions

_TINY = 1e-300
_EPS = 3e-16


def _beta_fraction(a: float, b: float, x: float) -> float:
    """The continued fraction of the incomplete beta function, by the modified Lentz method."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > _TINY else _TINY)
    h = d
    for m in range(1, 10000):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > _TINY else _TINY)
        c = 1.0 + aa / c
        c = c if abs(c) > _TINY else _TINY
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > _TINY else _TINY)
        c = 1.0 + aa / c
        c = c if abs(c) > _TINY else _TINY
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h


def beta_regularized(a: float, b: float, x: float) -> float:
    """I_x(a, b), the regularized incomplete beta function."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _beta_fraction(a, b, x) / a
    return 1.0 - front * _beta_fraction(b, a, 1.0 - x) / b


def gamma_upper_regularized(s: float, x: float) -> float:
    """Q(s, x), the regularized upper incomplete gamma function: by its series below s + 1, its fraction above."""
    if x <= 0.0:
        return 1.0
    log_front = s * math.log(x) - x - math.lgamma(s)
    if x < s + 1.0:
        term = total = 1.0 / s
        n = s
        for _ in range(10000):
            n += 1.0
            term *= x / n
            total += term
            if abs(term) < abs(total) * _EPS:
                break
        return max(0.0, 1.0 - total * math.exp(log_front))
    b = x + 1.0 - s
    c, d = 1.0 / _TINY, 1.0 / b
    h = d
    for i in range(1, 10000):
        an = -i * (i - s)
        b += 2.0
        d = an * d + b
        d = 1.0 / (d if abs(d) > _TINY else _TINY)
        c = b + an / c
        c = c if abs(c) > _TINY else _TINY
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return math.exp(log_front) * h


def p_value(kind: str, dfs: tuple[float, ...], value: float) -> float:
    """The two-tailed p-value of a statistic (one-tailed by nature for F and χ²). Raises ValueError for a value the
    statistic can't take."""
    if kind == "z":
        return math.erfc(abs(value) / math.sqrt(2.0))
    if kind == "r":
        if abs(value) > 1.0:
            raise ValueError("r lies between -1 and 1")
        if abs(value) == 1.0:
            return 0.0
        df = dfs[0]
        return p_value("t", (df,), value * math.sqrt(df / (1.0 - value * value)))
    if any(df <= 0 for df in dfs):
        raise ValueError("degrees of freedom are above 0")
    if kind == "t":
        df = dfs[0]
        return beta_regularized(df / 2.0, 0.5, df / (df + value * value))
    if kind == "F":
        if value < 0:
            raise ValueError("F is never negative")
        d1, d2 = dfs
        return beta_regularized(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * value)) if value > 0 else 1.0
    if kind == "chi2":
        if value < 0:
            raise ValueError("χ² is never negative")
        return gamma_upper_regularized(dfs[0] / 2.0, value / 2.0)
    raise ValueError(f"no such statistic: {kind}")


# ---------------------------------------------------------------- reading a result

_E = r"[*_]{0,2}"   # emphasis around a letter: *t*, _p_
_NUM = r"[-−–]?\s?(?:\d+(?:\.\d*)?|\.\d+)"
_DF = r"\d+(?:\.\d+)?"
_P = rf"(?<![\w.]){_E}p{_E}\s*(?P<op>[=<>≤≥]|<=|>=)\s*(?P<p>(?:0|1)?\.\d+|[01](?:\.0+)?)(?![\d.]*\d)"
_BETWEEN = r"[^;\n()]{0,60}?"
RESULT = re.compile(
    rf"(?<![\w.]){_E}(?:"
    rf"(?P<t>t){_E}\s?\(\s*(?P<t_df>{_DF})\s*\)"
    rf"|(?P<F>F){_E}\s?\(\s*(?P<F_df1>{_DF})\s*,\s*(?P<F_df2>{_DF})\s*\)"
    rf"|(?P<chi>χ2|χ²|chi2|chi-square|X2|Χ2|χ\^2){_E}\s?\(\s*(?P<chi_df>{_DF})\s*(?:,\s*{_E}N{_E}\s*=\s*\d[\d,]*\s*)?\)"
    rf"|(?P<r>r){_E}\s?\(\s*(?P<r_df>{_DF})\s*\)"
    rf"|(?P<rn>r){_E}(?=\s*=\s*{_NUM}\s*,\s*{_E}[nN]{_E}\s*=)"
    rf"|(?P<z>z|Z){_E}"
    rf")\s*=\s*(?P<value>{_NUM})(?P<n_part>\s*,\s*{_E}[nN]{_E}\s*=\s*(?P<n>\d[\d,]*))?{_BETWEEN},?\s*{_P}")
ONE_TAILED = re.compile(r"\bone[- ](?:tailed|sided)\b|\bdirectional\b", re.I)
CODE = re.compile(r"`[^`\n]*`")
FENCE = re.compile(r"^\s*(?:```|~~~)")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"“])")


@dataclass(frozen=True)
class Result:
    file: str
    line: int
    check: str      # p-value or GRIM
    verdict: str
    item: str       # the result as written
    detail: str


def _number(text: str) -> float:
    return float(text.replace("−", "-").replace("–", "-").replace(" ", ""))


def _places(text: str) -> int:
    return len(text.split(".", 1)[1]) if "." in text else 0


def _half_step(text: str) -> float:
    return 0.5 * 10.0 ** -_places(text)


def _shown(p: float) -> str:
    """A p-value as a reader writes one: to three places, or as below .001."""
    if p < 0.001:
        return "p < .001"
    return "p = " + f"{p:.3f}".lstrip("0")


def _range(kind: str, dfs: tuple[float, ...], written: str) -> tuple[float, float]:
    """The p-values a statistic written to its places can give, lowest first. Raises ValueError for an impossible one."""
    value = _number(written)
    p_value(kind, dfs, value)   # the statistic as written must be one it can take
    step = _half_step(written.replace("−", "-"))
    low, high = abs(value) - step, abs(value) + step
    if kind == "r":
        high = min(high, 1.0)
    if kind in ("F", "chi2", "r", "t", "z"):
        low = max(low, 0.0)
    ends = [p_value(kind, dfs, end) for end in (low, high)]
    return min(ends), max(ends)


def _agrees(op: str, reported: str, low: float, high: float) -> bool:
    """Whether some p in [low, high] is what's reported."""
    value = float(reported)
    if op == "=":
        if value == 0.0:
            return low < _half_step(reported)
        step = _half_step(reported)
        return low <= value + step and high >= value - step
    if op == "<":
        return low < value
    if op in ("≤", "<="):
        return low <= value
    if op == ">":
        return high > value
    return high >= value


def _significant(op: str, reported: str) -> bool | None:
    """Whether a reported p says significant at .05: None when it doesn't say."""
    value = float(reported)
    if op == "=":
        return value <= ALPHA if value != ALPHA else None
    if op in ("<", "≤", "<="):
        return True if value <= ALPHA else None
    return False if value >= ALPHA else None


def judge_result(match: re.Match[str], sentence: str) -> tuple[str, str]:
    """A result read by `RESULT`, judged: (verdict, detail)."""
    dfs: tuple[float, ...]
    if match.group("t"):
        kind, dfs = "t", (float(match.group("t_df")),)
    elif match.group("F"):
        kind, dfs = "F", (float(match.group("F_df1")), float(match.group("F_df2")))
    elif match.group("chi"):
        kind, dfs = "chi2", (float(match.group("chi_df")),)
    elif match.group("r"):
        kind, dfs = "r", (float(match.group("r_df")),)
    elif match.group("rn"):
        kind, dfs = "r", (float(match.group("n").replace(",", "")) - 2,)
    else:
        kind, dfs = "z", ()
    op, reported = match.group("op"), match.group("p")
    if float(reported) > 1.0:
        return FAIL, f"p = {reported} can't be: a p-value is at most 1"
    try:
        low, high = _range(kind, dfs, match.group("value"))
    except ValueError as problem:
        return FAIL, f"the statistic can't be: {problem}"
    middle = p_value(kind, dfs, _number(match.group("value")))
    recomputed = f"the statistic gives {_shown(middle)} (two-tailed"
    recomputed += f"; from {_shown(low)[4:]} to {_shown(high)[4:]} with its rounding)" if _shown(low) != _shown(high) else ")"
    one_tailed = kind in ("t", "z", "r") and _agrees(op, reported, low / 2.0, high / 2.0)
    if _agrees(op, reported, low, high):
        return PASS, recomputed
    if one_tailed and ONE_TAILED.search(sentence):
        return PASS, f"{recomputed}, and the sentence says the test was one-tailed, which halves it"
    # Exact to three places, half the two-tailed p is no chance agreement; to two, it often is, so that fails as below.
    if one_tailed and op == "=" and _places(reported) >= 3:
        return WARN, (f"{recomputed}; the p reported is half that, as a one-tailed test gives, but the sentence doesn't "
                      "say the test was one-tailed")
    said, worked = _significant(op, reported), middle <= ALPHA
    flip = ""
    if said is not None and said != worked:
        flip = ("; significant at .05 as reported, and not as recomputed" if said
                else "; not significant at .05 as reported, and significant as recomputed")
    halved = "; it would agree as a one-tailed test, which the sentence doesn't say" if one_tailed else ""
    return FAIL, f"p {op} {reported} as reported, but {recomputed}{flip}{halved}"


# ---------------------------------------------------------------- GRIM

_MEAN_VALUE = r"(?P<mean>\d+\.\d+)"
_N = r"(?<![\w.])[*_]{0,2}[nN][*_]{0,2}\s*=\s*(?P<n>\d[\d,]*)(?![\d.,]*\d)"
MEAN = re.compile(rf"(?<![\w.])(?:[*_]{{0,2}}M[*_]{{0,2}}\s*=\s*|(?:[Mm]ean|[Aa]verage)\b[^.=\d;]{{0,40}}?\b(?:was|of|is|=)\s+){_MEAN_VALUE}(?![\d.]*\d)")
N_NEAR = re.compile(_N)
NEAR = 60


def grim(mean: str, n: int) -> tuple[bool, list[str]]:
    """Whether a mean written to its places can be a whole total over n answers, and the nearest that can when not.
    Always true when n is too large for the places to tell totals apart."""
    places = _places(mean)
    if n <= 0 or n >= 10 ** places:
        return True, []
    value = float(mean)
    step = _half_step(mean)
    totals = range(math.floor((value - step) * n), math.ceil((value + step) * n) + 1)
    if any(abs(total / n - value) <= step + 1e-9 for total in totals):
        return True, []
    below, above = math.floor(value * n), math.ceil(value * n)
    return False, [f"{below / n:.{places}f}", f"{above / n:.{places}f}"]


def _grim_results(name: str, line: int, text: str) -> Iterator[Result]:
    for match in MEAN.finditer(text):
        window = text[max(0, match.start() - NEAR):match.end() + NEAR]
        offset = max(0, match.start() - NEAR)
        # The N nearest the mean, in its sentence: not across a full stop.
        candidates = []
        for found in N_NEAR.finditer(window):
            begin, end = offset + found.start(), offset + found.end()
            between = text[min(end, match.end()):max(begin, match.start())]
            if re.search(r"[.;!?]\s", between):
                continue
            candidates.append((abs(begin - match.start()), int(found.group("n").replace(",", ""))))
        if not candidates:
            continue
        n = min(candidates)[1]
        possible, nearest = grim(match.group("mean"), n)
        if not possible:
            yield Result(name, line + text.count("\n", 0, match.start()), "GRIM", WARN, f"{match.group('mean')}, n = {n}",
                         f"no total of {n} whole-number answers gives a mean of {match.group('mean')}: the nearest are "
                         f"{nearest[0]} or {nearest[1]}. If the answers are whole numbers (a rating, a count), the mean or "
                         "the N is wrong")


# ---------------------------------------------------------------- reading a file

def _readable(text: str) -> list[str]:
    """The text's lines with code blanked: spans and fenced blocks keep their place but say nothing."""
    out, fenced = [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            fenced = not fenced
            out.append("")
            continue
        out.append("" if fenced else CODE.sub(lambda m: " " * len(m.group(0)), line))
    return out


def judge_text(name: str, text: str) -> list[Result]:
    """Every reported result and mean in a text, judged."""
    found: list[Result] = []
    for line_no, line in enumerate(_readable(text), 1):
        for match in RESULT.finditer(line):
            sentence = judge.sentence_at(line, match.start())
            verdict, detail = judge_result(match, sentence)
            found.append(Result(name, line_no, "p-value", verdict, match.group(0).strip().rstrip(","), detail))
        found += _grim_results(name, line_no, line)
    return found


def files(ws: Workspace, named: list[str]) -> list[Path]:
    """The drafts named, or with none named every draft and every note."""
    if named:
        return [judge.resolve(ws, given) for given in named]
    return draft_files(ws) + list(sourcedb.note_files(ws))


def check(ws: Workspace, named: list[str] | None = None) -> list[Result]:
    """Judge the files and write data/stats.csv. Raises ValueError for a draft named that isn't there."""
    results = [result for path in files(ws, named or []) for result in judge_text(path.name, read_draft(path))]
    ws.data.mkdir(parents=True, exist_ok=True)
    with (ws.data / REPORT).open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["file", "line_no", "check", "verdict", "item", "detail"])
        writer.writerows((r.file, r.line, r.check, r.verdict, r.item, r.detail) for r in results)
    return results


def run(ws: Workspace, _con: object, args: argparse.Namespace) -> int:
    """Print each failure and warning, then a count. Exits 1 when a result fails."""
    try:
        results = check(ws, list(getattr(args, "drafts", None) or []))
    except ValueError as problem:
        print(problem, file=sys.stderr)
        return 1
    for r in results:
        if r.verdict != PASS:
            print(f"  {r.verdict.upper()} {r.check} {r.file}:{r.line} {r.item!r}: {r.detail}")
    failed = sum(r.verdict == FAIL for r in results)
    warned = sum(r.verdict == WARN for r in results)
    print(f"{failed} failed, {warned} warned, {sum(r.verdict == PASS for r in results)} passed")
    print(f"wrote {ws.data / REPORT}")
    return 1 if failed else 0
