### Changed

- **`assay` reads a figure by what it says, however it's written.** "x8", "8-times", "twentyfold", "7-figure", "2/3", "⅔", "$3.000.000", "7_000", "USD900K" and "4O" with a letter for its zero were judged by the digits in them, or passed over, so a made-up one could pass. Each now fails when the notes give no such figure, and passes when they give it in any form: "two thirds", 67% and "two of three" all give 2/3. It's read so only where the words beside it say a change, a share or an amount, so "x8 GPUs", "3/4 of an inch", "layer 2/3" and "available by 2/3" are read as before. Nothing is worked out, so "8 of 12" doesn't. A figure with one dot before three digits, "7.000 hours", is read as 7 and as 7,000, and fails only when the notes give neither.
- `check` and `assay` read a multiple in words above ten, "twentyfold" or "twenty-fivefold", as that multiple.
- The assay is version 1.11.0. Its `claims.mentions` finds a pattern in a text with a percentage written any way in either, 35%, "35 percent", "35-percent", "35 per cent" or "35 pct", and its own checks for unsupported claims use it. An exception a pattern makes for a percentage, `uptime by (?!12%)\d+%`, holds however the text writes it.
- `assay` finds a confidential name, an unsupported claim or a judgment that has a percentage in it however the draft writes the percentage: a rule with `35%` also finds "35 percent".

### Fixed

- `check` and `assay` read "a 35-percent gain" as 35%. It failed as the number 35 where a source gave 35%, and passed where one gave 35 of something else.
- The ones of "weekly 1:1s" are no longer read as a figure, and "twenty-fold" passes where a source gives 20x: its "twenty" was read as a number of its own.
- `tools/mirror_assay.py` refreshes the tool's stamp in Pyrite when only the assay changed, and `--check` says when the assay named there isn't this one. It said the copy already matched.
