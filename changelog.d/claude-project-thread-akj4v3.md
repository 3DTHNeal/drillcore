### Fixed

- **`assay`** no longer fails a figure that the SEC's facts as filed give, where the notes work it out from rounded figures: following its own warning turned a warning into a failure. It now warns, names the notes' working and says to bring it up to date.
- **`check`** no longer fails a share claimed in words, "half of", against a source that gives the percentage: 45% to 55% is half, 30% to 36.7% a third (assay 1.11).
- **`status`** counts only the drafts in the folder, says when `check` last ran before counts were kept, says its not-judged count is across every check, and points a fetched JSON source with no text to `[sources] read_json` and a PDF to `pdftotext`. It puts `check`'s failures ahead of a source still without text.
- **`assay`** keeps the number of findings that failed, not one more for the draft's verdict.
