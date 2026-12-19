### 2026-12-19 Labels read as source keys

- **Symptom:** A pilot on notes that cite with inline links and have no Sources list gave 307 citation failures, every one false: `check` read labels such as F1, R1a and F0 as source keys, and a labelled bullet ("- F1. ...") as a Sources entry with no address.
- **Cause:** What counts as a key was tested only on notes written in the tool's own format, so a word's letters matching any defined key's made it a key everywhere.
- **Rule:** Phrase family, not phrase: the shapes a note writes a citation in (a key, a link, a bare address) and the shapes that look like one but aren't (a label, a quarter, a page) are now one table of cases in `tools/tests/test_inline_links.py`.

### 2026-12-19 Inline links never read as citations

- **Symptom:** The same pilot judged none of 1,533 figures and quotations against a source: `sources` recorded the links, but `check` said each line cited nothing.
- **Cause:** A line's sources were read only from keys, so a link recorded for fetching was never bound to the line that wrote it.
- **Rule:** Pre-review sweep: a fresh workspace from notes not written for the tool, as well as the example, before review.

### 2026-12-19 A bot check stored as a page

- **Symptom:** `fetch` kept a 211-character "Client Challenge" page, answered with HTTP 200, as a source with text.
- **Cause:** The placeholder test ran only for reference entries in `proof`, and its words didn't include "client challenge".
- **Rule:** Say it once: the one test for a placeholder page (`entry_details.placeholder`) now serves `fetch`, `--reread`, `import-text` and `proof`.

### 2026-12-19 Workings read from the middle

- **Symptom:** `9×84/(21×11) = 3.27` was read from 84 and `(3 − 1)/(5 − 1) × 0.40 = 0.20` from `(5 − 1)`, so both right workings failed.
- **Cause:** An operator was read only between spaces, to keep ranges and dates out, which also kept out an operator touching a bracket or a times sign.
- **Rule:** Phrase family, not phrase: `GluedOperators` in `tools/tests/test_arithmetic.py` holds the forms that must be read and those that mustn't.
