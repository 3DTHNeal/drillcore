### Fixed

- **`assay`** no longer fails a figure that the SEC's facts as filed give, where the notes work it out from rounded figures: following its own warning turned a warning into a failure. It now warns, names the notes' working and says to bring it up to date, when the sentence names what the working is about and measures, its year and its sign, at the scale its line states. A figure the notes also give on a line about something else gets that one warning too, rather than two saying it may be a figure for something else.
- **`check`** no longer fails a share claimed in words, "half of" or "a third of", that its source doesn't give in those words: a source usually gives a share as a figure, which the check can't tie to the words, so it's a warning to read by hand, which a waiver can accept by its words. "Doubled" and other multiples still fail.
- **`status`** counts only the drafts in the folder, says when `check` last ran before counts were kept, says its not-judged count is across every check, and points a fetched JSON source with no text to `[sources] read_json` and a PDF to `pdftotext`. It puts `check`'s failures ahead of a source still without text.
- **`assay`** keeps the number of findings that failed, not one more for the draft's verdict.
- **`check`** says what to do for a PDF it read no text from: `fetch --reread` with pdftotext installed, or `import-text` for a scan.
- **`proof`** finds a reference entry's Chinese, Japanese or Korean title in its source however the source's text spaces it, but not as part of a longer phrase (that warns) or a Latin word, and sets aside a translation in brackets after it. It warns rather than fails a filing described by its form ("Annual Report on Form 10-K for the Fiscal Year Ended ...") whose cover gives the same words in another order, names the entry's company and ends on the title's date. It says which reference list and companion files it read, and when each was saved, in UTC.

### Changed

- **Faster** on large workspaces: the text of a recently read source is prepared for matching once rather than once a check, and what's set aside before numbers are read is found in one pass, without changing a verdict.
