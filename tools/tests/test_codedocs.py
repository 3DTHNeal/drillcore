"""Tests for checking documentation written about a code base against the code itself. The code is fictional."""
import csv
import os
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

from support import run_cli

from drillcore import codedocs, codefacts

GRADING = '''\
"""Grades ore samples."""
import argparse
import os
from dataclasses import dataclass

MAX_SAMPLES = 500
DEFAULT_UNIT = "g/t"


class Sample:
    """One core sample."""

    def __init__(self, core_id: str, depth: float = 0.0):
        self.core_id = core_id
        self.depth = depth

    def grade(self, element: str, *, unit: str = "g/t") -> float:
        if not element:
            raise ValueError("no element")
        return 0.0

    @staticmethod
    def blank(size=3):
        return size


@dataclass
class Interval:
    start: float
    end: float
    label: str = ""


def average(values: list[float], weights: list[float] | None = None) -> float:
    return sum(values) / len(values)


def load(path, limit=MAX_SAMPLES, *, strict=False):
    if not os.environ.get("ORE_HOME"):
        return []
    return [path, limit, strict]


def build_parser():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers()
    graded = commands.add_parser("grade")
    graded.add_argument("--min-grade", type=float, default=0.5)
    graded.add_argument("-v", "--verbose", action="store_true")
    return parser
'''


def make_code(root: Path) -> Path:
    (root / "orebody").mkdir(parents=True)
    (root / "orebody" / "__init__.py").write_text('"""The orebody package."""\n', encoding="utf-8")
    (root / "orebody" / "grading.py").write_text(GRADING, encoding="utf-8")
    (root / "config").mkdir()
    (root / "config" / "settings.toml").write_text("[grade]\nunit = \"g/t\"\n", encoding="utf-8")
    return root


class CodeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = make_code(Path(self.tmp.name).resolve() / "code")
        self.code = codefacts.read(self.root)

    def verdicts(self, doc: str) -> list[tuple[str, str]]:
        """Each claim judged in a doc, as (status, claim)."""
        return [(f.status, f.claim) for f in codedocs.check(textwrap.dedent(doc), self.code).findings]

    def status_of(self, doc: str, claim: str) -> str:
        found = [status for status, said in self.verdicts(doc) if said == claim]
        self.assertTrue(found, f"{claim!r} wasn't judged in: {self.verdicts(doc)}")
        return found[0]


class ReadsCode(CodeTest):
    def test_finds_functions_classes_and_methods_by_any_dotted_suffix(self):
        for name in ("average", "grading.average", "orebody.grading.average", "Sample.grade", "Sample", "Interval"):
            self.assertTrue(self.code.lookup(name), name)
        self.assertFalse(self.code.lookup("median"))
        self.assertEqual(self.code.lookup("Sample.grade")[0].line, 17)

    def test_reads_signatures_with_defaults_and_annotations(self):
        (average,) = self.code.lookup("average")
        self.assertEqual([p.name for p in average.signature.params], ["values", "weights"])
        self.assertEqual(average.signature.params[1].default, "None")
        self.assertEqual(average.signature.params[1].annotation, "list[float] | None")
        self.assertEqual(average.signature.returns, "float")
        (load,) = self.code.lookup("load")
        self.assertEqual([p.kind for p in load.signature.params], ["positional", "positional", "keyword_only"])

    def test_a_class_is_called_with_its_init_or_its_dataclass_fields(self):
        (sample,) = self.code.lookup("Sample")
        self.assertEqual([p.name for p in sample.signature.params], ["core_id", "depth"])
        (interval,) = self.code.lookup("Interval")
        self.assertEqual([p.name for p in interval.signature.params], ["start", "end", "label"])

    def test_reads_constants_flags_strings_and_files(self):
        self.assertEqual(self.code.lookup("MAX_SAMPLES")[0].value, "500")
        self.assertEqual(self.code.flags["--min-grade"].default, "0.5")
        self.assertIn("-v", self.code.flags)
        self.assertIn("ORE_HOME", self.code.strings)
        self.assertIn("config/settings.toml", self.code.files)
        self.assertIn("config", self.code.dirs)
        self.assertEqual(self.code.python_files, 2)
        self.assertEqual(len(self.code.digest), 64)

    def test_the_digest_changes_with_the_code(self):
        before = self.code.digest
        (self.root / "orebody" / "grading.py").write_text(GRADING + "\nX = 1\n", encoding="utf-8")
        self.assertNotEqual(codefacts.read(self.root).digest, before)

    def test_code_is_parsed_never_run(self):
        marker = self.root / "ran.txt"
        (self.root / "orebody" / "side.py").write_text(f"open({str(marker)!r}, 'w').write('ran')\n", encoding="utf-8")
        codefacts.read(self.root)
        self.assertFalse(marker.exists())

    def test_a_file_that_wont_parse_is_listed_not_fatal(self):
        (self.root / "orebody" / "broken.py").write_text("def nope(:\n", encoding="utf-8")
        code = codefacts.read(self.root)
        self.assertEqual(code.unread, ["orebody/broken.py"])
        self.assertTrue(code.lookup("average"))

    def test_skips_tooling_folders_and_links_out_of_the_tree(self):
        (self.root / ".venv" / "lib").mkdir(parents=True)
        (self.root / ".venv" / "lib" / "vendored.py").write_text("def vendored(): pass\n", encoding="utf-8")
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "elsewhere.py").write_text("def elsewhere(): pass\n", encoding="utf-8")
        try:
            os.symlink(outside, self.root / "linked", target_is_directory=True)
            os.symlink(outside / "elsewhere.py", self.root / "linked_file.py")
        except OSError:
            self.skipTest("this system can't make links")
        code = codefacts.read(self.root)
        self.assertFalse(code.lookup("vendored"))
        self.assertFalse(code.lookup("elsewhere"))

    def test_a_missing_folder_is_an_error(self):
        with self.assertRaises(codefacts.NotCode):
            codefacts.read(self.root / "nowhere")


class Signatures(CodeTest):
    def test_a_matching_signature_passes(self):
        self.assertEqual(self.status_of("Call `average(values, weights=None) -> float`.", "average(values, weights=None) -> float"), "pass")
        self.assertEqual(self.status_of("Use `Sample.grade(element, *, unit=\"g/t\") -> float`.",
                                        'Sample.grade(element, *, unit="g/t") -> float'), "pass")
        self.assertEqual(self.status_of("Make one with `Sample(core_id, depth=0.0)`.", "Sample(core_id, depth=0.0)"), "pass")
        self.assertEqual(self.status_of("`Sample.blank(size=3)` gives a blank.", "Sample.blank(size=3)"), "pass")

    def test_a_signature_may_leave_out_parameters_that_have_defaults(self):
        self.assertEqual(self.status_of("`average(values)`", "average(values)"), "pass")

    def test_a_wrong_default_fails(self):
        self.assertEqual(self.status_of("`average(values, weights=[])`", "average(values, weights=[])"), "fail")

    def test_a_parameter_the_code_lacks_fails(self):
        self.assertEqual(self.status_of("`load(path, max=10)`", "load(path, max=10)"), "fail")

    def test_leaving_out_a_required_parameter_fails(self):
        self.assertEqual(self.status_of("`load(limit=500)`", "load(limit=500)"), "fail")

    def test_parameters_out_of_order_fail(self):
        self.assertEqual(self.status_of("`Sample(depth, core_id)`", "Sample(depth, core_id)"), "fail")

    def test_a_wrong_annotation_or_return_type_fails(self):
        self.assertEqual(self.status_of("`average(values) -> int`", "average(values) -> int"), "fail")
        self.assertEqual(self.status_of("`average(values: list[int])`", "average(values: list[int])"), "fail")

    def test_optional_is_the_same_as_or_none(self):
        self.assertEqual(self.status_of("`average(values, weights: Optional[list[float]] = None)`",
                                        "average(values, weights: Optional[list[float]] = None)"), "pass")

    def test_keyword_only_written_as_positional_fails(self):
        self.assertEqual(self.status_of("`Sample.grade(element, unit=\"g/t\")`", 'Sample.grade(element, unit="g/t")'), "fail")

    def test_a_function_the_code_lacks_fails(self):
        self.assertEqual(self.status_of("`median(values)`", "median(values)"), "fail")
        self.assertEqual(self.status_of("`orebody.grading.median`", "orebody.grading.median"), "fail")

    def test_a_call_with_values_is_checked_as_a_call(self):
        self.assertEqual(self.status_of('`Sample("A1", depth=3)`', 'Sample("A1", depth=3)'), "pass")
        self.assertEqual(self.status_of('`Sample("A1", height=3)`', 'Sample("A1", height=3)'), "fail")
        self.assertEqual(self.status_of('`average(1, 2, 3)`', "average(1, 2, 3)"), "fail")


class Names(CodeTest):
    def test_names_the_code_defines_pass(self):
        for name in ("average", "orebody.grading.load", "Sample.grade", "orebody", "orebody.grading"):
            self.assertEqual(self.status_of(f"See `{name}`.", name), "pass", name)

    def test_builtins_keywords_and_the_standard_library_pass(self):
        for name in ("len", "None", "os.path.join", "dataclasses"):
            self.assertEqual(self.status_of(f"See `{name}`.", name), "pass", name)

    def test_a_dotted_name_through_a_variable_is_a_warning_and_a_made_up_one_fails(self):
        self.assertEqual(self.status_of("See `sample.core_id`.", "sample.core_id"), "warn")
        self.assertEqual(self.status_of("See `sample.colour`.", "sample.colour"), "fail")

    def test_a_word_the_code_never_uses_is_a_warning(self):
        self.assertEqual(self.status_of("Set `ORE_HOME`.", "ORE_HOME"), "pass")
        self.assertEqual(self.status_of("Set `ORE_PATH`.", "ORE_PATH"), "warn")

    def test_a_constant_written_with_its_value_is_checked(self):
        self.assertEqual(self.status_of("`MAX_SAMPLES = 500`", "MAX_SAMPLES = 500"), "pass")
        self.assertEqual(self.status_of("`MAX_SAMPLES = 50`", "MAX_SAMPLES = 50"), "fail")
        self.assertEqual(self.status_of('`DEFAULT_UNIT = "g/t"`', 'DEFAULT_UNIT = "g/t"'), "pass")


class FalseAlarms(CodeTest):
    """What a real doc writes that isn't a mistake about the code."""

    def test_a_constant_written_as_arithmetic_is_worked_out(self):
        (self.root / "orebody" / "limits.py").write_text("MOST_BYTES = 2 * 1024 * 1024\nHUGE = 10 ** 10000\n", encoding="utf-8")
        self.code = codefacts.read(self.root)
        self.assertEqual(self.status_of("`MOST_BYTES = 2097152`", "MOST_BYTES = 2097152"), "pass")
        self.assertEqual(self.status_of("`MOST_BYTES = 1048576`", "MOST_BYTES = 1048576"), "fail")
        self.assertEqual(self.status_of("`HUGE = 1`", "HUGE = 1"), "fail")

    def test_an_assignment_to_a_lowercase_name_is_not_a_constant(self):
        self.assertEqual(self.verdicts("Write `c = a + b` or `strict = true`."), [])

    def test_a_path_the_code_names_but_the_tree_lacks_passes(self):
        (self.root / "orebody" / "files.py").write_text('REPORT = Path("checks") / "waivers.csv"\n', encoding="utf-8")
        self.code = codefacts.read(self.root)
        self.assertEqual(self.status_of("See `checks/waivers.csv`.", "checks/waivers.csv"), "pass")
        self.assertEqual(self.status_of("See `checks/other.csv`.", "checks/other.csv"), "fail")

    def test_tooling_paths_web_hosts_and_numbers_are_not_paths(self):
        self.assertEqual(self.verdicts("Run `.venv/bin/python` on `www.example.com/files/`, port `8017`, at `127.0.0.1`."), [])

    def test_a_word_only_inside_a_string_the_code_writes_is_a_warning(self):
        (self.root / "orebody" / "store.py").write_text('SQL = "CREATE TABLE IF NOT EXISTS rechecks (id)"\n', encoding="utf-8")
        self.code = codefacts.read(self.root)
        self.assertEqual(self.status_of("Rows go in `rechecks`.", "rechecks"), "warn")

    def test_a_call_of_a_name_the_code_holds_as_a_string_is_a_warning(self):
        (self.root / "orebody" / "formula.py").write_text('NAMED = {"cagr": "growth"}\n', encoding="utf-8")
        self.code = codefacts.read(self.root)
        self.assertEqual(self.status_of("Write `cagr(450.0, 551.1, 5)`.", "cagr(450.0, 551.1, 5)"), "warn")

    def test_a_parameter_default_finds_the_function_named_earlier_in_the_section(self):
        doc = "`load` raises `ValueError` and reads `Sample`. Its `strict` parameter defaults to `True`."
        self.assertEqual(self.status_of(doc, "load: strict defaults to True"), "fail")

    def test_a_signature_naming_a_parameter_the_code_lacks_says_so(self):
        report = codedocs.check("`average(values, scale)`", self.code)
        self.assertIn("no parameter scale", report.findings[0].message)

    def test_imports_through_a_package_named_from_inside_the_folder(self):
        root = Path(self.tmp.name) / "nested"
        make_code(root / "src")
        code = codefacts.read(root)
        found = [(f.status, f.claim) for f in codedocs.check("```python\nfrom orebody.grading import sha256\n```\n", code).findings]
        self.assertEqual(found, [("fail", "from orebody.grading import sha256")])

    def test_other_programs_in_a_shell_block_are_left_alone(self):
        doc = """\
        ```bash
        python -m pip install -r requirements.txt
        pip install -e .
        git log -n 3
        python orebody/grading.py --fast
        ```
        """
        self.assertEqual(self.verdicts(doc), [("fail", "--fast")])


class ReviewFindings(CodeTest):
    """What the adversarial and QA reviews found."""

    def write(self, name: str, text: str) -> None:
        (self.root / "orebody" / name).write_text(textwrap.dedent(text), encoding="utf-8")
        self.code = codefacts.read(self.root)

    def test_a_fifo_named_like_python_doesnt_hang(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("no FIFOs here")
        os.mkfifo(self.root / "orebody" / "pipe.py")
        code = codefacts.read(self.root)
        self.assertIn("orebody/pipe.py", code.unread)

    def test_deep_expressions_are_unread_not_fatal(self):
        self.write("deep.py", "X = " + "+".join(["1"] * 3000) + "\n")
        self.assertTrue(self.code.lookup("average"))
        report = codedocs.check("`MAX_SAMPLES = " + "+".join(["1"] * 3000) + "`", self.code)
        self.assertEqual([f.status for f in report.findings], [])  # Too long to be read as a claim.
        self.assertFalse(codedocs.same_value("+".join(["1"] * 3000), "1"))

    def test_long_prose_lines_stay_quick(self):
        started = time.monotonic()
        codedocs.check("`average` " + "returns `int` " * 8000, self.code)
        self.assertLess(time.monotonic() - started, 2)

    def test_a_denial_is_a_warning_not_a_pass(self):
        self.assertEqual(self.status_of("`Sample.grade` never raises `ValueError`.", "Sample.grade raises ValueError"), "warn")
        self.assertEqual(self.status_of("`MAX_SAMPLES` no longer defaults to `500`.", "MAX_SAMPLES defaults to 500"), "warn")

    def test_a_call_form_keeps_its_return_type(self):
        self.assertEqual(self.status_of("`average([1.0]) -> str`", "average([1.0]) -> str"), "fail")

    def test_the_last_binding_counts(self):
        self.write("again.py", "LIMIT = 10\nLIMIT = 20\ndef twice(a, b=1): pass\ndef twice(a): pass\n")
        self.assertEqual(self.status_of("`LIMIT = 10`", "LIMIT = 10"), "fail")
        self.assertEqual(self.status_of("`twice(a, b=1)`", "twice(a, b=1)"), "fail")

    def test_a_name_defined_twice_that_fits_one_is_a_warning(self):
        self.write("other.py", "class Rival:\n    def grade(self, colour): pass\n")
        self.assertEqual(self.status_of("`grade(element)`", "grade(element)"), "warn")

    def test_a_default_with_no_owner_in_its_section_is_a_warning(self):
        self.write("fetching.py", "def fetch(url): pass\ndef unrelated(timeout=30): pass\n")
        self.assertEqual(self.status_of("`fetch(url)` takes a timeout. `timeout` defaults to `30`.", "timeout defaults to 30"), "warn")

    def test_a_word_inside_a_docstring_isnt_a_definition_and_a_number_isnt_a_string(self):
        self.write("text.py", 'LEVEL = "5"\n')
        self.assertEqual(self.status_of("`LEVEL = 5`", "LEVEL = 5"), "fail")

    def test_a_value_passed_twice_fails(self):
        self.assertEqual(self.status_of("`average([1.0], values=[2.0])`", "average([1.0], values=[2.0])"), "fail")

    def test_reexports_lowercase_names_and_except_blocks_are_definitions(self):
        (self.root / "orebody" / "__init__.py").write_text("from .grading import average as mean\n", encoding="utf-8")
        self.write("compat.py", """\
            load_fast = None
            __version__ = "1.6.0"
            try:
                import tomllib
            except ImportError:
                def fallback(): pass
            """)
        doc = "```python\nfrom orebody import mean\nfrom orebody.compat import load_fast, fallback\nmean([1.0], weights=None)\n```\n"
        self.assertEqual({status for status, _ in self.verdicts(doc)}, {"pass"})
        self.assertEqual(self.status_of('`__version__ = "1.6.0"`', '__version__ = "1.6.0"'), "pass")

    def test_an_inherited_init_gives_the_signature(self):
        self.write("kinds.py", "from orebody.grading import Sample\nclass Twin(Sample):\n    pass\n")
        self.assertEqual(self.status_of("`Twin(core_id, depth=0.0)`", "Twin(core_id, depth=0.0)"), "pass")

    def test_a_default_through_a_constant_is_the_constants_value(self):
        self.assertEqual(self.status_of("`load(path, limit=500)`", "load(path, limit=500)"), "pass")

    def test_help_is_a_flag_of_every_parser(self):
        self.assertEqual(self.status_of("Pass `-h`.", "-h"), "pass")

    def test_default_in_brackets_at_a_sentence_end(self):
        self.assertEqual(self.status_of("Caps a load (`MAX_SAMPLES`, default: `500`).", "MAX_SAMPLES defaults to 500"), "pass")

    def test_calls_through_a_plain_import(self):
        doc = "```python\nimport orebody.grading\norebody.grading.average([1.0], weight=1)\n```\n"
        self.assertIn(("fail", "orebody.grading.average([1.0], weight=1)"), self.verdicts(doc))

    def test_prose_after_a_span_written_as_a_call(self):
        self.assertEqual(self.status_of("`average(values)` returns an `int`.", "average returns int"), "fail")

    def test_one_python_file_is_counted_as_one(self):
        one = Path(self.tmp.name) / "one"
        one.mkdir()
        (one / "only.py").write_text("def only():\n    return 1\n", encoding="utf-8")
        doc = Path(self.tmp.name) / "d.md"
        doc.write_text("Call `only()`.\n", encoding="utf-8")
        out, _, _ = run_cli("codedocs", str(doc), "--code", str(one))
        self.assertIn("(1 Python file, sha256", out)

    def test_a_folder_with_no_python_is_refused(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        doc = Path(self.tmp.name) / "d.md"
        doc.write_text("`x`\n", encoding="utf-8")
        _, err, status = run_cli("codedocs", str(doc), "--code", str(empty))
        self.assertEqual(status, 1)
        self.assertIn("no Python", err)


class PathsAndFlags(CodeTest):
    def test_paths(self):
        self.assertEqual(self.status_of("Edit `orebody/grading.py`.", "orebody/grading.py"), "pass")
        self.assertEqual(self.status_of("Edit `config/settings.toml`.", "config/settings.toml"), "pass")
        self.assertEqual(self.status_of("Edit `config/`.", "config/"), "pass")
        self.assertEqual(self.status_of("Edit `orebody/scoring.py`.", "orebody/scoring.py"), "fail")
        self.assertEqual(self.status_of("Edit `grading.py`.", "grading.py"), "pass")

    def test_a_path_cant_climb_out_of_the_code(self):
        self.assertEqual(self.status_of("Read `../outside/secret.txt`.", "../outside/secret.txt"), "fail")

    def test_flags(self):
        self.assertEqual(self.status_of("Pass `--min-grade`.", "--min-grade"), "pass")
        self.assertEqual(self.status_of("Pass `-v`.", "-v"), "pass")
        self.assertEqual(self.status_of("Pass `--max-grade`.", "--max-grade"), "fail")
        self.assertEqual(self.status_of("Pass `--min-grade 2`.", "--min-grade 2"), "pass")

    def test_flags_in_a_shell_block(self):
        doc = """\
        ```bash
        ore grade --min-grade 1 --fast \\
            --verbose
        ```
        """
        found = self.verdicts(doc)
        self.assertIn(("pass", "--min-grade"), found)
        self.assertIn(("pass", "--verbose"), found)
        self.assertIn(("fail", "--fast"), found)


class Prose(CodeTest):
    def test_a_flag_default(self):
        self.assertEqual(self.status_of("`--min-grade` defaults to `0.5`.", "--min-grade defaults to 0.5"), "pass")
        self.assertEqual(self.status_of("`--min-grade` defaults to 1.", "--min-grade defaults to 1"), "fail")

    def test_a_parameter_default_takes_the_function_named_before_it(self):
        doc = "`load` reads a file. Its `strict` parameter defaults to `True`."
        self.assertEqual(self.status_of(doc, "load: strict defaults to True"), "fail")
        doc = "`load` reads a file. Its `strict` parameter defaults to `False`."
        self.assertEqual(self.status_of(doc, "load: strict defaults to False"), "pass")

    def test_a_default_written_in_brackets(self):
        self.assertEqual(self.status_of("`MAX_SAMPLES` (default: 500) caps a load.", "MAX_SAMPLES defaults to 500"), "pass")

    def test_returns(self):
        self.assertEqual(self.status_of("`average` returns a `float`.", "average returns float"), "pass")
        self.assertEqual(self.status_of("`average` returns an `int`.", "average returns int"), "fail")
        self.assertEqual(self.status_of("`load` returns a `list`.", "load returns list"), "warn")

    def test_raises(self):
        self.assertEqual(self.status_of("`Sample.grade` raises `ValueError` on a blank element.", "Sample.grade raises ValueError"), "pass")
        self.assertEqual(self.status_of("`Sample.grade` raises `KeyError`.", "Sample.grade raises KeyError"), "warn")


class Examples(CodeTest):
    def test_imports_and_calls_in_a_python_block(self):
        doc = """\
        ```python
        from orebody.grading import average, median, Sample
        import orebody.grading as grading
        average([1.0], weight=[1.0])
        Sample("A1", depth=3).grade("Au", unit="ppm")
        grading.load("x.csv", 10, 20)
        ```
        """
        found = self.verdicts(doc)
        self.assertIn(("pass", "from orebody.grading import average"), found)
        self.assertIn(("fail", "from orebody.grading import median"), found)
        self.assertIn(("fail", "average([1.0], weight=[1.0])"), found)
        self.assertIn(("pass", 'Sample("A1", depth=3)'), found)
        self.assertIn(("fail", 'grading.load("x.csv", 10, 20)'), found)

    def test_example_code_is_never_run(self):
        marker = Path(self.tmp.name) / "ran.txt"
        doc = f"```python\nopen({str(marker)!r}, 'w').write('ran')\n```\n"
        codedocs.check(doc, self.code)
        self.assertFalse(marker.exists())

    def test_a_block_in_another_language_or_that_wont_parse_is_not_judged(self):
        report = codedocs.check("```js\nload('x')\n```\n\n```python\ndef (:\n```\n", self.code)
        self.assertEqual(report.findings, [])
        self.assertEqual(len(report.not_judged), 2)

    def test_line_numbers_count_the_doc(self):
        report = codedocs.check("# Title\n\nSome text.\n\nCall `median(x)` here.\n", self.code)
        self.assertEqual([(f.line, f.claim) for f in report.findings], [(5, "median(x)")])

    def test_spans_inside_a_block_are_not_read_as_inline(self):
        report = codedocs.check("```text\n`median(x)`\n```\n", self.code)
        self.assertEqual(report.findings, [])


class Command(CodeTest):
    def write_doc(self, text: str) -> Path:
        doc = Path(self.tmp.name) / "guide.md"
        doc.write_text(textwrap.dedent(text), encoding="utf-8")
        return doc

    def test_exits_1_on_a_failure_and_names_the_line(self):
        doc = self.write_doc("# Guide\n\nCall `median(values)`.\n")
        out, _, status = run_cli("codedocs", str(doc), "--code", str(self.root))
        self.assertEqual(status, 1)
        self.assertIn("guide.md:3", out)
        self.assertIn("median(values)", out)
        self.assertIn(self.code.digest[:12], out)

    def test_exits_0_when_all_pass_and_strict_fails_a_warning(self):
        doc = self.write_doc("Call `average(values)`. Set `ORE_PATH`.\n")
        _, _, status = run_cli("codedocs", str(doc), "--code", str(self.root))
        self.assertEqual(status, 0)
        _, _, status = run_cli("codedocs", str(doc), "--code", str(self.root), "--strict")
        self.assertEqual(status, 1)

    def test_writes_a_csv_when_asked(self):
        doc = self.write_doc("Call `median(values)` and `average(values)`.\n")
        report = Path(self.tmp.name) / "out" / "codedocs.csv"
        run_cli("codedocs", str(doc), "--code", str(self.root), "--csv", str(report))
        with report.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([(r["status"], r["claim"]) for r in rows], [("fail", "median(values)"), ("pass", "average(values)")])
        self.assertEqual(rows[0]["doc"], str(doc))

    def test_a_missing_doc_or_code_folder_says_so(self):
        _, err, status = run_cli("codedocs", str(Path(self.tmp.name) / "none.md"), "--code", str(self.root))
        self.assertEqual(status, 1)
        self.assertIn("none.md", err)
        doc = self.write_doc("x\n")
        _, err, status = run_cli("codedocs", str(doc), "--code", str(Path(self.tmp.name) / "nowhere"))
        self.assertEqual(status, 1)
        self.assertIn("nowhere", err)

    def test_a_doc_with_nothing_to_check_exits_1(self):
        doc = self.write_doc("Just prose, nothing in code.\n")
        out, err, status = run_cli("codedocs", str(doc), "--code", str(self.root))
        self.assertEqual(status, 1)
        self.assertIn("nothing", (out + err).lower())


if __name__ == "__main__":
    unittest.main()
