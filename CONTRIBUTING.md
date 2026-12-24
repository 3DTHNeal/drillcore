# Contributing

Drillcore is a personal project. I use it to check my own research notes and drafts against their sources, and I share it so others can read it and run their own copy. A fork is the expected way to change it for yourself.

- **Never post real research.** No notes, drafts, fetched sources, `drillcore.db` rows or workspace paths, in an issue, a pull request or a screenshot. Show the problem on the fictional workspace in `example/`, which every command reads when nothing names another, or on a small made-up case of your own.
- **Bugs** are welcome with steps that reproduce them on the example workspace.
- **Ideas and questions** are welcome as an issue, but I may not get to them.
- **What it's for.** Drillcore checks what a person wrote against the sources they cite. It doesn't write notes or reports, and a change that has it do so won't be taken.
- **Fetching.** Each source is fetched once, under Drillcore's own declared client name, with a pause between requests to one host. When a site refuses, the refusal is recorded. A change that makes the client look like a browser, or routes around a refusal some other way, won't be taken.
- **Pull requests:** open an issue first for anything bigger than a small fix, so neither of us spends time on a change I won't take. Before opening one, run what CI runs: the tests, lint, type check, the changelog check and the privacy check.

  Make a venv with Python 3.11 or newer. These are the Windows paths, and elsewhere it's `.venv/bin/python`:

  ```bash
  python -m venv .venv
  .venv/Scripts/python.exe -m pip install -r tools/requirements.txt -r tools/requirements-dev.txt
  .venv/Scripts/python.exe -m unittest discover -s tools/tests
  .venv/Scripts/python.exe -m ruff check tools
  .venv/Scripts/python.exe -m mypy
  .venv/Scripts/python.exe tools/changelog.py --check
  .venv/Scripts/python.exe tools/check_public.py
  ```

  The privacy check reads every commit, and reads the example PDF with pypdf or poppler's `pdftotext` (Git for Windows ships it; on macOS `brew install poppler`, on Debian or Ubuntu `apt install poppler-utils`). To have lint, the type check and the privacy check run before every push, turn on the hook once per clone. It leaves the tests and the changelog check to you, since the tests take a couple of minutes:

  ```bash
  git config core.hooksPath .githooks
  ```

  The hook uses `git config drillcore.python` when it's set, then this checkout's venv, then the main checkout's from a `git worktree`, then `python3` or `python` on the path, whichever is first to be 3.11 or newer.

  The tests use a throwaway copy of `example/`, which `tools/tests/support.py` sets up, so every test module imports `support` before anything from `drillcore`. Fixtures use the fictional company in `example/` and other made-up names, never a real company, person or place.

  The assay in `tools/assay` is the general fact checker. Two other projects of mine carry a copy of it and of `tools/drillcore`: [Pyrite](https://github.com/3DTHNeal/pyrite), whose copies `tools/mirror_assay.py` makes, and technosig, a private repository that makes its own. Nothing in `tools/assay` may know about Drillcore or Pyrite (`tools/tests/test_assay_core.py` holds it to that). A fix to the assay comes with a test of the text it now judges rightly, and raises `__version__` in `tools/assay/__init__.py` when a verdict could change, since every seal records it.

  A change someone running Drillcore would notice is documented where a reader looks for it: a new command gets a row in the README's command table, and a new flag a mention in its command's row (and both their `--help`), a new kind of finding goes under the section for the command that reports it ("What `check` holds the notes to", "What `assay` holds a draft to"), a new setting is written, commented out, in `example/workspace.toml`, and a step a new user takes goes in `docs/setup.md`. A design worth explaining gets a note in `docs/design/`.

  Note what changed in a file of its own under `changelog.d/`, not in CHANGELOG.md itself, as [changelog.d/README.md](changelog.d/README.md) shows, so pull requests never conflict over the changelog.

- **Security problems** go through [SECURITY.md](SECURITY.md), not an issue.
- **Conduct:** the [code of conduct](CODE_OF_CONDUCT.md) covers how we treat each other here, and how to report someone who doesn't.

Contributions are licensed under the [MIT License](LICENSE).
