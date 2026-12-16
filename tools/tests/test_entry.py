"""The two ways in: the script a clone runs, and the `run()` that `python -m` and the installed command call."""
import contextlib
import errno
import io
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

from support import CODE_ROOT, WORKSPACE

from drillcore import __main__ as entry
from drillcore import __version__, identity

SCRIPT = CODE_ROOT / "tools" / f"{identity.SLUG}.py"


def run_script(*argv: str) -> subprocess.CompletedProcess[str]:
    # The throwaway workspace is named outright, so the child can never fall back on a pointer file in this clone.
    env = {**os.environ, identity.HOME_VARIABLE: str(WORKSPACE), "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True, encoding="utf-8",
                          env=env, cwd=CODE_ROOT, timeout=60, check=False)


class TheScript(unittest.TestCase):
    def test_version(self):
        done = run_script("--version")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), f"{identity.SLUG} {__version__}")

    def test_where_names_the_workspace_it_was_given(self):
        done = run_script("where")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(Path(done.stdout.strip()).resolve(), WORKSPACE.resolve())
        self.assertIn(identity.HOME_VARIABLE, done.stderr)

    def test_in_this_process_too(self):
        # A child process isn't measured for coverage, so the script also runs here once.
        out = io.StringIO()
        with mock.patch.object(sys, "argv", [str(SCRIPT), "--version"]), contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as stop:
                runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(stop.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), f"{identity.SLUG} {__version__}")

    def test_a_reader_that_stops_early_ends_the_run_quietly(self):
        # `check --strict | head` closes the pipe once it has its lines. The rest is dropped, with no traceback.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            ws = Path(folder) / "workspace"
            shutil.copytree(CODE_ROOT / "example", ws, ignore=shutil.ignore_patterns("data"))
            # Output written as it goes is cut off in the middle of the command, and output held back as it ends.
            # Windows says the reader went with EINVAL, which is taken for that only when stdout still holds what it
            # couldn't write, and output written as it goes holds nothing back.
            for unbuffered in ("1", "") if sys.platform != "win32" else ("",):
                env = {**os.environ, identity.HOME_VARIABLE: str(ws), "PYTHONUTF8": "1", "PYTHONUNBUFFERED": unbuffered}
                if not unbuffered:
                    del env["PYTHONUNBUFFERED"]
                with self.subTest(unbuffered=unbuffered):
                    reader, writer = os.pipe()
                    os.close(reader)
                    try:
                        done = subprocess.run([sys.executable, str(SCRIPT), "check", "--strict"], stdout=writer,
                                              stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env, cwd=CODE_ROOT,
                                              timeout=60, check=False)
                    finally:
                        os.close(writer)
                    self.assertNotRegex(done.stderr, "Traceback|Exception ignored|Error")
                    self.assertEqual(done.returncode, 1)


class Run(unittest.TestCase):
    def test_outside_a_clone_it_says_to_install_from_one(self):
        with tempfile.TemporaryDirectory() as bare:
            with mock.patch.object(entry, "CODE_ROOT", Path(bare)):
                with self.assertRaises(SystemExit) as stop:
                    entry.run()
        self.assertIsInstance(stop.exception.code, str)
        self.assertIn("runs from a clone", str(stop.exception.code))
        self.assertIn("pip install -e .", str(stop.exception.code))

    def test_in_a_clone_it_exits_with_the_command_line_status(self):
        with mock.patch("drillcore.cli.main", return_value=3):
            with self.assertRaises(SystemExit) as stop:
                entry.run()
        self.assertEqual(stop.exception.code, 3)

    def test_only_a_reader_gone_is_taken_for_one(self):
        self.assertTrue(entry.reader_gone(BrokenPipeError(errno.EPIPE, "Broken pipe")))
        invalid = OSError(errno.EINVAL, "Invalid argument")
        self.assertFalse(entry.reader_gone(invalid))
        # Windows says a pipe's reader went with EINVAL, as it says a bad file name: stdout tells the two apart.
        with mock.patch.object(entry.sys, "platform", "win32"):
            with mock.patch.object(sys, "stdout", io.StringIO()):
                self.assertFalse(entry.reader_gone(invalid))
            gone = mock.Mock(flush=mock.Mock(side_effect=OSError(errno.EINVAL, "Invalid argument")))
            with mock.patch.object(sys, "stdout", gone):
                self.assertTrue(entry.reader_gone(invalid))
        # Any other error is the command's, and is raised as it was.
        with mock.patch("drillcore.cli.main", side_effect=FileNotFoundError(errno.ENOENT, "No such file")):
            with self.assertRaises(FileNotFoundError):
                entry.run()

    def test_a_closed_stdout_is_no_crash(self):
        # `drillcore citations >&-` starts with no stdout at all: Python sets it to None, and print writes nothing.
        with mock.patch.object(sys, "stdout", None), mock.patch("drillcore.cli.main", return_value=0):
            with self.assertRaises(SystemExit) as stop:
                entry.run()
        self.assertEqual(stop.exception.code, 0)

    def test_an_error_is_raised_though_the_reader_has_gone(self):
        # The command's own error is what's said, not a quiet exit because what was held back couldn't be written.
        gone = mock.Mock(flush=mock.Mock(side_effect=BrokenPipeError(errno.EPIPE, "Broken pipe")), fileno=lambda: 1)
        with mock.patch.object(sys, "stdout", gone), mock.patch.object(entry.os, "dup2"), \
                mock.patch("drillcore.cli.main", side_effect=ValueError("the command's own")):
            with self.assertRaises(ValueError):
                entry.run()

    def test_a_reader_gone_after_help_still_ends_the_run_quietly_with_1(self):
        gone = mock.Mock(flush=mock.Mock(side_effect=BrokenPipeError(errno.EPIPE, "Broken pipe")), fileno=lambda: 1)
        with mock.patch.object(sys, "stdout", gone), mock.patch.object(entry.os, "dup2"), \
                mock.patch("drillcore.cli.main", side_effect=SystemExit(0)):
            with self.assertRaises(SystemExit) as stop:
                entry.run()
        self.assertEqual(stop.exception.code, 1)

    def printed(self, text: str, environ: dict[str, str]) -> tuple[bytes, int]:
        """What `run` writes to a pipe Windows opened with cp1252, as bytes, with the environment given."""
        raw = io.BytesIO()
        pipe = io.TextIOWrapper(raw, encoding="cp1252")

        def report() -> int:
            print(text)
            return 1
        with mock.patch.object(sys, "stdout", pipe), mock.patch("drillcore.cli.main", side_effect=report), \
                mock.patch.dict(os.environ, environ):
            if not environ:
                os.environ.pop("PYTHONIOENCODING", None)
            with self.assertRaises(SystemExit) as stop:
                entry.run()
            pipe.flush()
        return raw.getvalue(), int(stop.exception.code or 0)

    def test_a_pipe_is_written_as_utf8(self):
        # Git Bash, Windows Terminal and editors read a pipe as UTF-8, so a name written in cp1252 came out garbled.
        written, code = self.printed("Osterfeld Büro and 营收", {})
        self.assertEqual(code, 1)
        self.assertEqual(written.decode("utf-8").strip(), "Osterfeld Büro and 营收")

    def test_what_the_encoding_asked_for_cant_write_is_shown_as_its_escape(self):
        # Named by PYTHONIOENCODING, cp1252 is kept, and it has no Chinese. A finding that quotes some still has to be
        # printed.
        written, code = self.printed("FAIL '营收' and the rest", {"PYTHONIOENCODING": "cp1252"})
        self.assertEqual(code, 1)
        escaped = "营收".encode("ascii", "backslashreplace").decode("ascii")
        self.assertEqual(written.decode("cp1252").strip(), f"FAIL '{escaped}' and the rest")


if __name__ == "__main__":
    unittest.main()
