### Added

- **`assay` checks a draft's quotations.** Each quotation in a draft, in quotation marks or a blockquote, must be in the notes word for word, read as `check` reads one in a note. One that only the text of a source the notes cite holds is a warning; one in neither fails, saying how far it matched. Quotations of a document `[check.quotations] not_sources` names, and the sections `[drafts] records` names, are left alone. Results come under a new `quotations` check, so every draft's verdict line now lists it (#30).

### Fixed

- **`assay` no longer passes a rounding of a figure the notes give for something else.** A rounding passes only against a line of the notes that shares a describing word with the draft's sentence and is for its period: "the gross margin was 45% in 2025" is no longer a rounding of the notes' 44.9% for 2024, nor is 45% in a sentence about next year. A figure inside a quotation is never a rounding. Where neither the sentence nor the notes' line says a period, the rounding still passes (#61).
