### Added

- **An HTML page is a draft.** A `.html` or `.htm` file in the drafts folder is read as its reader sees it and judged as a Markdown draft is: headings, lists, tables, code, links, an SVG drawing's text and an image's description are kept, and scripts, styles and what the page hides are left out, so the data a chart is drawn from isn't read as the draft's figures. Every address the page sends a reader to or loads (a link, a frame, a form, an image map, a base address, a refresh) is judged.
- **`[[assay.scope]]` holds a set of drafts to its own notes.** A draft whose file name a scope's `drafts` patterns match is judged against the notes its `notes` patterns match, not every note, so a figure some unrelated note happens to hold no longer passes it. Patterns match in any case. A draft two scopes claim, or a scope whose drafts or notes pattern matches nothing, is refused.
- **`[notes.superseded]` names a note a later one replaces.** `assay` warns of a draft's figure that only superseded notes give, naming the note that replaces each.
- **A figure given for the wrong entity is a warning.** Where a draft's clause ties a figure to one of the entities `[consistency] entities` or `[[sec.company]]` names ("41% of scipy's"), and the notes give it only on lines about another entity or about none, `assay` warns and names the nearest lines. Names in code spans and paths don't count as mentions.
- **A figure given the wrong direction is a warning.** A figure written negative beside a word of increase ("files save −40%"), or of decrease ("fell -3.7%", a double negative), and a figure stated as a rise where every line of the notes about it writes it negative (or the other way round), are warnings in `assay`.

### Fixed

- A dotted name in a draft's code span that reads as code, such as `Flask.run` or `View.as_view`, is no longer read as a web address the notes don't write; one with a hyphen, a common or often-abused ending (`other.com`, `Evil.xyz`) or all in lowercase (`bit.ly`) still is.
- The digits of a hash, such as a commit's `314e623`, are no longer read as a figure. Assay 1.8.0.
