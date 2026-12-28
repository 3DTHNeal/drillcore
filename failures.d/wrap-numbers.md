### 2026-12-28 Figures read in new forms blocked true lines

- **Symptom:** two reviews in a row of the forms "x8", "2/3", "7-figure" and "twentyfold" found true lines newly blocked ("by 3/4 of an inch", "won the award for sales x3", "shut the line down by 3/4") and evidence that held a figure it didn't give. The guards added after the first review moved the faults, and the second found as many.
- **Cause:** each form is also an ordinary way to write a count, a day, a part's name or a measure, and only the sentence's meaning tells them apart.
- **Rule:** Proposed: a check that blocks reads a new form only where it can't be anything else. What needs its context read is a warning.

### 2026-12-28 An exception got round by a respelling

- **Symptom:** a pattern for any percentage but one, `by (?!12\b)\d+\s?(?:%|percent)`, found "by 12%" itself.
- **Cause:** the text was tried in other spellings, and in "12percent" the `\b` no longer held, so the exception didn't refuse.
- **Rule:** Proposed: what a person's rule lets by is decided on the text as written, never on a copy.

### 2026-12-28 A mirror's stamp left behind

- **Symptom:** `tools/mirror_assay.py --check` said both copies matched while the tool's stamp named an older assay.
- **Cause:** two readers of the stamp compared one of its lines, and not the one that names the other package.
- **Rule:** Say it once, decide it once.
