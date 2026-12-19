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

### 2026-12-19 Stored text dropped by commands that only read

- **Symptom:** Adversarial review of round 6: any command that opened the database, `review` included, deleted the stored text of a genuine short page that mentioned a captcha, "access denied" or JavaScript, and `import-text` then refused to load it back.
- **Cause:** The bot-check test matched words a page of work may say, and ran on every connection rather than only in `fetch`.
- **Rule:** Measure a filter before keeping it: the test now reads only a challenge's own title or opening, runs only in `fetch` and `fetch --reread`, which name what they mark, and never refuses text gathered by hand.

### 2026-12-19 Incidental links replacing a heading's key

- **Symptom:** Adversarial review: under `## 1. Results (S1)`, a row linking a glossary was judged against the glossary alone and failed; a prose link ("the code is at [its repo]") cited every row below it.
- **Cause:** A link was read exactly as a key, so it replaced the heading's keys on a row and joined the section's keys in prose.
- **Rule:** Phrase family, not phrase: the shapes of link and key binding are cases in `InlineLinks` in `tools/tests/test_inline_links.py`.

### 2026-12-19 Ranges and years read as glued subtractions

- **Symptom:** Adversarial review: `Net debt (2025)−(2024) = 12.1`, `pp. 12-(14) = 2` and `range 10−15% = 5 points` were read as sums and failed, and a working in backticks was still read from the middle.
- **Cause:** A minus touching its figures was read as an operator wherever it stood, and a backtick or letter before a figure joined it to a word.
- **Rule:** Phrase family, not phrase: `GluedOperators` now holds the unsure forms, which abstain, beside those read whole.

### 2026-12-19 Own measurements judged against the link naming what was measured

- **Symptom:** A pilot on round 6 failed 39 figures, all false: commit counts and test results on rows whose first cell or line links the repository or pull request measured were judged against that page.
- **Cause:** A link was read as a citation wherever it stood, and the notes had no way to say a figure was their own, as COMPUTED says one is worked out.
- **Rule:** Phrase family, not phrase: the MEASURED and OWN markers, and a first cell's link as the row's subject, are tables of cases that must and mustn't count in `tools/tests/test_own_measures.py`.

### 2026-12-19 One bracketed label failing every line

- **Symptom:** The same pilot failed 23 citations: one "(S2, a side test)" in a note with no Sources list made S2 a key on 13 lines, each a failure.
- **Cause:** Round 6 made a bracketed S key a key for the whole note where no note cites by keys, so a label written once in brackets failed wherever it was written.
- **Rule:** Measure a filter before keeping it: round 6's fix for "(S1)" was tested on one line written in the tool's format, not on notes whose labels share the key's shape.

### 2026-12-19 Bot checks stored by an older version left unnoticed

- **Symptom:** The pilot's workspace, fetched before round 6, still held a "Request Access" page as a source's text, and `status` said nothing of it.
- **Cause:** Only `fetch` and `fetch --reread` held stored text to the bot-check test, and "Request Access" wasn't a known challenge title.
- **Rule:** Pre-review sweep: try each change on a workspace an older version made, as well as a fresh one.

### 2026-12-19 A quotation judged against another link on its line

- **Symptom:** The pilot's quotation "Scroll Up" was judged against a page its line linked for something else, not the link beside it.
- **Cause:** A quotation was held to every link on its line, as a key on the line is.
- **Rule:** Phrase family, not phrase: `QuotationBinding` in `tools/tests/test_own_measures.py` holds where a quotation's link stands.

### 2026-12-19 A paper's link in a literature table read as the row's subject

- **Symptom:** Adversarial review of round 7: `| [Drift survey](...) | 9,999 | "We call it a loud sky" |` judged nothing, figure or quotation, and `check` exited 0.
- **Cause:** Round 7 read any first cell's link as the row's subject, where the pilot's cases were all code hosts' pages, and dropped it for quotations too.
- **Rule:** Measure a filter before keeping it: the rule was measured on the pilot's tables of runs, never on a literature table.

### 2026-12-19 MEASURED read in headings, addresses and rows that cite a source

- **Symptom:** The same review: "## WHAT THE SURVEY MEASURED", `?view=OWN` in an address, and bullets after a marked table each hid figures the survey was cited for, and `--strict` passed them.
- **Cause:** The marker was any capitalised word on the line, a heading or the prose above, and won over a citation written on the row.
- **Rule:** Phrase family, not phrase: `OwnMarkers.test_what_is_a_marker` holds the forms that mark and those that don't.

### 2026-12-19 A quotation failed for the link beside it

- **Symptom:** The same review: a quotation given by one link on its line failed against the link beside it, where round 6 had found it exact.
- **Cause:** Round 7 made the nearest link the only place to look, not the first.
- **Rule:** Measure a filter before keeping it: what a narrowing loses is shown before it's kept.

### 2026-12-19 A stored bot check still judged against

- **Symptom:** The same review: `check` passed a quotation as exact against a stored "Federal Register :: Request Access" page.
- **Cause:** Round 7 taught `status` to notice such a page, but `check` and `assay` still read its text as the source's.
- **Rule:** Pre-review sweep: try each change on a workspace an older version made, through every command that reads it.
