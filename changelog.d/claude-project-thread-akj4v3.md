### Added

- **`drillcore status`** says what's out of date and the command to run next: how each cited source stands, whether the notes changed since `sources` or `check`, the index, each draft's last `assay`, and whether `pdftotext` is there. It writes nothing.
- **`import-text URL FILE`** loads a page saved from a browser (HTML, PDF or text) as the text of an address the notes cite, read as a fetch would read it, with `--title` and `--captured-at`.
- **`drillcore run`** does the day-to-day pass in one command: `sources`, `fetch`, `index`, `check` and `consistency`, then `assay` and `proof` when there are drafts, ending with a line for each step and what to run next, and exiting 1 when any step did. `--offline` fetches nothing; `--notes-only` leaves out the draft checks; `--all` lists every failure.
- **`drillcore use FOLDER`** points this clone at a workspace that's already there, changing nothing in it; `drillcore use --example` goes back to the example.
- **`import-text FILE`** loads the JSON Lines file named, looked for in the workspace too. A line that can't be read, or a file that isn't UTF-8, is named and nothing is loaded; an address no note cites is a warning.
- The example ships the text of the two pages it cites, in `example/captures/northbridge.jsonl`, so `sources`, `import-text captures/northbridge.jsonl` and `check` show a check working with no network.

### Changed

- **`fetch`** never sends an address on a name kept for examples (`example.com`, `example.net`, `example.org`, `.example`, `.test`, `.invalid`, `.localhost`) anywhere, nor follows a redirect to one, and says to load its text with `import-text`; neither `fetch` nor `check` tells you to retry one.
- **`init`** on a folder, without `--use`, points to `drillcore use` to pick it.
