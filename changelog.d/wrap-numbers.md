### Changed

- **`assay` reads a number written in a way that can't be anything else.** "USD900K", "$3.000.000", "7_000 hours" and "4O" with a letter for its zero were judged by the digits in them, or passed over, so a made-up one could pass. Each now fails when the notes don't give that number. A figure with one dot before three digits, "7.000 hours", is read as 7 and as 7,000, and fails only when the notes give neither.
- `assay` finds a confidential name, an unsupported claim or a judgment that has a percentage in it however the draft writes the percentage: a rule with `35%` also finds "35 percent", "35-percent", "35 per cent" and "35 pct". A rule that makes an exception, as `by (?!12\b)\d+%` does, is read as it was.
- The assay is version 1.11.0. Its `claims.mentions` finds a pattern so.

### Fixed

- `check` and `assay` read "a 35-percent gain" as 35%. It failed as the number 35 where a source gave 35%, and passed where one gave 35 of something else.
- The ones of "weekly 1:1s" are no longer read as a figure.
- `tools/mirror_assay.py` refreshes the tool's stamp in Pyrite when only the assay changed, and `--check` says when the assay named there isn't this one. It said the copy already matched.
