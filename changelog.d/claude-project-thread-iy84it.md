### Changed

- A command with nothing to work on exits 0 and says so on stderr: `claims` with no `checks/xbrl_claims.csv` and `sec` with no `[[sec.company]]` used to exit 1, while `assay` with no drafts exited 0. Commands that read the notes now say when there are none. `check` (nothing judged) and `search` (no text) still exit 1. The rule is in the setup guide's Day to day section.
- `search` builds the full-text index again first when text was added, changed or removed since `index` last ran, and says so. With no text at all it exits 1 and says to run `fetch`, where it used to say to run `index`, or, once `index` had run, matched nothing and said nothing.

- CI tests on Linux and Windows only. macOS isn't required, and its scarce hosted runners left cells cancelled.

### Fixed

- `check` exits 1 when there are no notes, or `[notes] folder` names the wrong folder, and when the notes hold nothing to judge. It used to print `0 failed` and exit 0.
- A key in `workspace.toml` that isn't a setting, such as `[assay] forbiden` or `[chek]`, is a warning on every command that reads the workspace, naming the nearest setting. Inside `[assay]`, which keeps confidential names out of a draft, it's an error instead. A value of the wrong kind, such as `[check] strict = "no"`, stops the command with an error, where it used to be read as something else.
- `search` no longer misses text loaded by `fetch` or `import-text` since the last `index`.
- A rerun of `check`, `figures` or `assay` says how many failures and warnings it isn't listing because they're unchanged, so a run that fails always says what failed. Warnings, waived findings, rows not judged and `assay --all`'s passes with a reason each print under a heading of their own, so none reads as fixed.
