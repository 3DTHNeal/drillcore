### Changed

- **`assay` reads a figure by what it says, however it's written.** "x8", "8-times", "twentyfold", "7-figure", "2/3", "⅔", "$3.000.000", "7_000", "USD900K" and "4O" with a letter for its zero were judged by the digits in them, or passed over, so a made-up one could pass. Each now fails when the notes give no such figure, and passes when they give it in any form: "two thirds", 67% and "2 of 3" all give 2/3. Nothing is worked out, so "8 of 12" doesn't. A figure with one dot before three digits, "7.000 hours", is read as 7 and as 7,000, and fails only when the notes give neither.
- `check` and `assay` read a multiple in words above ten, "twentyfold" or "twenty-fivefold", as that multiple.
- The assay is version 1.11.0. Its `claims.mentions` finds a pattern in a text with a percentage written any way in either, 35%, "35 percent", "35-percent", "35 per cent" or "35 pct", and its own checks for unsupported claims use it.

### Fixed

- `check` and `assay` read "a 35-percent gain" as 35%. It failed as the number 35 where a source gave 35%, and passed where one gave 35 of something else.
- The ones of "weekly 1:1s" are no longer read as a figure.
