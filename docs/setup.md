# Setting up Drillcore

This guide takes you from a fresh clone to a set of notes checked against their sources. Every screenshot here was made by running the commands on the fictional example workspace that ships in `example/`.

## What it's for

Research notes are full of figures: revenue, margins, headcounts, quotations, a percentage worked out from two other numbers. Each one came from somewhere, and by the time the notes become a report, that somewhere is easy to lose. A figure gets copied wrong, a quotation gets tidied, a source changes or disappears.

Drillcore's goal is that **every figure, quotation and calculation in a set of notes can be traced to a raw copy of the source it cites, and the ones that can't are caught before they reach a draft.** It does three things toward that:

1. **Keeps the sources.** It reads the notes, finds every address they cite, fetches each one once and keeps the raw bytes with where and when they came from. A source that later changes or vanishes is still there to check against.
2. **Checks the notes against them.** Every source key resolves to an address, every quotation appears word for word, every worked-out figure recomputes from its working, and every number in a sourced row is in the source that row names.
3. **Checks a draft against the notes.** Every figure in a draft must be in the notes, as written or as a fair rounding of one, every link one the notes give, and no confidential name may appear.

It checks what you wrote. It never writes or rewrites the notes or the report for you.

## What you need

- **Python 3.11 or newer.** Nothing else: the core and the assay, the fact checker `check` and `assay` use, are the standard library only.
- **poppler's `pdftotext`**, if your sources include PDFs. Git for Windows ships it; on macOS `brew install poppler`, on Debian or Ubuntu `apt install poppler-utils`.

## 1. Get the code

```bash
git clone https://github.com/3DTHNeal/drillcore.git
cd drillcore
```

You can run it straight away with `python tools/drillcore.py --help`. To get a `drillcore` command on your path, install it into a virtual environment:

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r tools/requirements.txt
.venv/Scripts/python.exe -m pip install -e .
```

On macOS and Linux the interpreter is `.venv/bin/python`. Every example below writes `drillcore`; `python tools/drillcore.py` does the same thing.

## Try it on the example first

Before making a workspace of your own, you can see a check work on the fictional example, with no network:

```bash
drillcore sources
drillcore import-text captures/northbridge.jsonl
drillcore check
```

The example's addresses are made up (`example.com` is kept for examples), so `fetch` never sends them anywhere; `import-text` loads the text the example ships for them instead. `check` then finds the one figure no source holds, as the screenshot in [Check the notes](#5-check-the-notes) shows, and exits 1. These commands write to `example/data/`, which git ignores; delete that folder to start the example afresh.

## 2. Make a workspace

The code and your research live apart. Your notes, the database and the fetched sources go in a **workspace**, a folder outside this repository, so nothing of yours can ever be committed by mistake.

With nothing set, every command reads the fictional example. Make a workspace of your own and point this clone at it:

```bash
drillcore init ~/northbridge-research --use
```

![drillcore where and init: the example workspace is in use until init --use names a new one](screenshots/setup.png)

`--use` writes `.drillcore-home` in the clone, which git ignores. To pick a workspace for one run instead, set `DRILLCORE_HOME`. A workspace you already have, on a second computer or after a fresh clone, is named with `drillcore use <its folder>`, which points this clone at it and changes nothing in it (`drillcore init <its folder> --use` does the same). `drillcore use --example` goes back to the example. `.drillcore-home` holds the workspace's path on its first line, so you can also write it yourself. `drillcore where` always tells you which one is in use and what named it; run it before anything that writes.

A workspace looks like this once it's in use:

```
workspace.toml          settings: where the notes are, which companies to load from the SEC
research/*.md           your notes
checks/xbrl_claims.csv  optional: headline figures to hold against SEC facts
checks/waivers.csv      optional: findings you've judged and accepted, each with why, who and when
drafts/*.md             optional: drafts to hold against the notes
data/drillcore.db       the database, which Drillcore builds
data/raw/               one file for each page fetched, named by its hash
```

`init` makes `workspace.toml`, `research/` and `data/`. Add `checks/` and `drafts/` when you need them. Back up `data/`: the raw copies are the record of what a source said when you fetched it, and a page that has since changed can't be fetched again as it was.

## 3. Write notes it can read

Notes are Markdown files in `research/`. Drillcore reads figures in table rows and bullets, and each row names the source it comes from by a key. A **Sources** section gives each key its address:

```markdown
## 1. Results (S1)

| Item | 2025 | 2024 |
|---|---|---|
| Revenue, $M | 551.1 | 572.5 |
| Gross margin | 41.2% | 44.9% |

- The order book stood at $95.4M, of which $67.5M falls due within a year (S2).

## 2. Worked out

COMPUTED from the table above:

- Revenue change: -3.7% (551.1 against 572.5).

## Sources

- **S1.** Northbridge Robotics. 2026. *Annual Report 2025.* https://example.com/northbridge/annual-2025.html
- **S2.** Northbridge Robotics. 2026. "Order book update." https://example.com/northbridge/orders.html
```

- A row cites a key by writing it, or, when it writes none, inherits the keys named in its section's heading or the line leading into it. A key written on the row replaces the heading's, even one with no address.
- Rows marked COMPUTED or derived are arithmetic. They aren't looked for in a source; their working is recomputed instead. A working on a row that isn't marked isn't recomputed, and `arithmetic` says so.
- Rows marked as the notes' own measurements, such as commit counts or test results, give figures no source holds. Mark them with `(MEASURED)` or `(OWN)`, in capitals and brackets, on the row, its heading or the line leading into a table (`## Our runs (MEASURED)`, `Counted from the logs (OWN):`); a heading or lead-in may instead open with the word (`MEASURED from the logs:`, `## OWN`), and a table cell after the first may be the word alone. A heading in capitals that only says the word (`## WHAT THE SURVEY MEASURED`, `## OWN RESULTS`) marks nothing, nor does the word in an address, in code or in a quotation. A lead-in's marker covers the rows straight after it, up to the blank line that ends them. A link to a code host's page (a repository, a pull request, a commit) on such a row names what was measured, so its figures aren't looked for there: `check` lists them as own measurements, not judged, and `check --strict` names each. A row that cites a source of its own, with a key or a link to any other page, is judged whatever marks it; when the row itself is marked, `check` warns that one of the two is wrong. A quotation on a marked row is still judged. When a figure fails against a code repository's page alone, `check` and `status` suggest this marker.
- In a note with no Sources list, a link to a code host's page that is the whole first cell of a table row, as `| [scanner](https://codeberg.org/...) | 412 |`, names what the row is about and cites nothing by itself, nor does any first cell's link on a marked row; a link anywhere else on the row cites it, and so does a first cell's link to another page, as a paper's in a literature table. In a note with a Sources list it cites as any link on a row does. A quotation is always held to every link on its row, the first cell's too.
- On a line that links more than one page, a quotation is looked for first in the link it's in or that stands straight after it, as `"Scroll Up" ([the docs](https://...))`, then in the links in its own sentence (in a table, its cell), then in every link on the line. Where none holds it, it fails against the first, or waits on it when that page has no text yet.
- Where no note has a Sources list, a key written in brackets, as `(S2)`, cites nothing: `citations` warns once a note for each such key, and says how to give it an entry, since it may be a label (`(S2, a side test)`). Where the notes do cite by keys, a key no list defines fails on each line that cites it.
- Write the working beside a worked-out figure, as `-3.7% (551.1 against 572.5)`, `70.8% (67.5 of 95.4)` or `$27.9M (= 95.4 - 67.5)`, or as an equation.
- Give a page or section after a key, as `(S1 p.47)`, `(S1 pp.47-48)` or `(S1 §Note 12)`, and the checks hold the row's figures and quotations to it. A page is counted from the front of a PDF or read as the number printed on it; a section is found by the line that starts with its heading.
- Say what a figure measures where a reader would: a table's column headings (`Q3 2025`, `9M 2025`, `FY2025`) and row labels, or a period in the sentence. `figures` reads them to tell the right number for the wrong period or line from the right one.

`example/research/01_northbridge.md` is a complete note to copy from.

## 4. Gather the sources

```bash
drillcore sources      # record every address the notes cite
drillcore fetch        # download each one once and extract its text
drillcore index        # build the full-text index
drillcore search 551.1 # look for a figure across everything fetched
```

![sources, import-text, index and search on the example workspace](screenshots/gather.png)

`fetch` identifies itself by a declared client name, waits between requests to one host, and fetches each address only once. A site that refuses an automated client is recorded as refusing; Drillcore doesn't disguise itself or try another way round. For those pages, open the page in your browser, save it (as HTML, PDF or text), and load it as the text of the address the notes cite: `drillcore import-text https://example.com/northbridge/orders.html orders.html`. It's read as a fetch of that address would be read; `--title` and `--captured-at` say what the file doesn't. To load many pages at once, `import-text` also reads a JSON Lines file, one JSON object a line, with `url` and `text`, and optionally `title`, `captured_at` and `method`: the file you name, as `drillcore import-text pages.jsonl`, or `data/raw/browser_capture.jsonl` when you name none. A line that can't be read is named by its number, and then nothing is loaded:

```json
{"url": "https://example.com/northbridge/orders.html", "title": "Order book update", "text": "The order book stood at $95.4 million ...", "captured_at": "2026-11-10", "method": "by hand"}
```

The example's addresses are made up, so the screenshot above loads their text that way, from `example/captures/northbridge.jsonl`.

A source that is JSON, such as a price series, is kept but not read as text until you say the notes take their figures from that very file, by listing its address in `workspace.toml`:

```toml
[sources]
read_json = ["https://example.com/northbridge/prices.json"]
```

`fetch` then writes each value in the file as a line of text, unchanged. A copy already fetched is read where it's kept, not fetched again. Leave an address unlisted when it stands for more than its own file, as one address of a data service given as the source of everything the service holds: those figures are `claims`'s to check.

A cited SEC filing index brings in the documents inside the filing. To load the structured facts a company tags in its filings, list it in `workspace.toml` and run `drillcore sec`:

```toml
[[sec.company]]
cik = 1234567           # the SEC's identifier for the filer, from its EDGAR page
name = "Example Corp"
```

## 5. Check the notes

```bash
drillcore check
```

`check` runs four checks on every note, each against the sources a line cites: citations, quotations, arithmetic and numbers, and a fifth on any section `[[check.sections]]` names. It writes what didn't pass to `data/research_checks.csv` and exits 1 on any failure, so it can gate a script or a commit hook. Its last lines say how much of the notes it held to a source: a row that cites no source, or one whose source hasn't been fetched, isn't judged, and nor is a line with nothing the checks judge, such as prose, which is counted so you know what to read yourself. Each cited source with no text is listed with what to do about it, and a run that judged nothing exits 1 too, saying what kept it from judging. A cited address that answered 404 or 410, or whose host doesn't exist, on a fetch and again on `fetch --retry-failed` an hour or more later, has nothing at it, and its citation fails. One such answer alone, a timeout, a server error or a refusal leaves the citation not judged.

Warnings are listed but don't fail the run: a figure the source gives only away from every word the row uses for it, an input to a worked-out figure that no checked row or cited source holds, a quotation found far from the person the note says said it, a Sources entry nothing cites, a waiver that lapsed or matches nothing, and a `[[check.sections]]` rule that covers no note. To make every warning and every row not judged count, run `drillcore check --strict`, or set `strict = true` under `[check]` in `workspace.toml`. Then each must pass or be accepted with a row of `checks/waivers.csv`.

![drillcore check finds a $999.9M figure that isn't in the source it cites](screenshots/check.png)

### Sections that must rest on a source

The count of what was held to a source is for the notes as a whole. When a note follows a framework, such as Five Forces, a section of judgment can pass with nothing under it while the results table carries the count. Name the sections that must rest on something a source holds, and how many lines under each must be held to one:

```toml
[[check.sections]]
notes = ["*_industry.md"]          # which notes; left out, every note
headings = ["Rivalry", "New entrants", "Substitutes", "Buyer power", "Supplier power"]
min_sourced = 2                    # lines under each heading held to a source; 1 when left out
```

`check` then has a `sections` line. A section with fewer lines held to a source fails as thin and says what's under it: lines citing no source, lines waiting on a source not yet fetched, lines with nothing to judge. A note the rule covers with no matching heading fails too. A heading matches without its number, its case or the keys in brackets at its end, so `## 4. Buyer power (S3)` is `Buyer power`. A section runs to the next heading at its level or above, so its sub-headings count toward it. A line counts when a quotation or figure on it was judged against its source, passed or not, since a figure that didn't hold up already fails on its own. A worked-out row counts once its inputs are traced.

The headings are yours. Drillcore doesn't supply a framework, or add a heading to a note. A section you accept as thin, such as one about suppliers that publish nothing, takes a waiver with `sections` as its check and the heading as its item. It lapses when any line of the section changes.

The example note deliberately holds a figure no source states, and `check` catches it. Each check can also run on its own: `citations`, `quotes`, `arithmetic`, and `figures`, a looser number check that says where it did find a near miss:

![drillcore figures lists the one figure it couldn't find](screenshots/figures.png)

`figures` also reads what stands around a figure it finds. A figure the source holds only beside another period (Q3 where the note says nine months, 2024 where it says 2025) or another line (gross profit where the note says net) is listed as found beside another period or label, and one held only away from the page or section cited as not on the page cited. Where the source's words can't be read, the figure is found and nothing more is said.

Two more checks look across everything the workspace holds:

```bash
drillcore conflicts    # another source states a different figure for the same label and period
drillcore consistency  # the notes and drafts state one measure two ways
```

`conflicts` reads the tables in every source fetched, and for each figure a note takes from one source lists any other source that gives the same label and period a different figure. It names both and picks neither. `consistency` reads the tables and plain sentences ("Revenue for 2025 was $551.1M") of the notes and drafts, and lists each measure stated two ways beyond the rounding each is written to.

`drillcore claims` holds the headline figures in `checks/xbrl_claims.csv` against the SEC facts loaded by `sec`. It then works the notes' worked-out figures again from those facts as filed, where every input is a claim it matched, and lists the ones whose last digit changes, as warnings.

### Review each claim beside its source

```bash
drillcore review
```

`check` says what it found. `review` lets you look for yourself. It opens a page in your browser with the list of claims on the left, the note in the middle and the stored copy of the source it cites on the right, and steps through every claim `check` judges: each figure, quotation and worked-out figure, and each citation that didn't resolve.

- **Colours say the verdict.** In the note, each claim is marked red when it fails, amber for a warning, grey when it wasn't judged, violet when a waiver accepts it and green when it passes. Each verdict has a shape in the list as well, so colour isn't the only signal.
- **The source opens at the passage.** The figure or quotation is highlighted where the stored copy holds it, at whatever scale it was found (551.1 in the note, 551,102 in a table in thousands). The words the row describes it by are underlined nearby. When a key cites a page or a section, that stretch is shaded. Where the source holds a figure in several places, `[` and `]` step through them.
- **Corrections the source gives.** A quotation a word or two off is offered the words the source has at the closest passage. A worked-out figure that doesn't recompute is offered what its working gives. A figure on another page than the one cited is offered that page. Each offer shows the change word by word and is applied only when you press `s` or click Apply; `u` puts the line back. Nothing else is ever suggested: the review checks what you wrote, and doesn't write it for you.
- **Your judgment, kept.** `a` marks a claim as matching its source. `d` marks it as disagreeing, and asks what the source says instead. Marks go to `checks/review.csv` with your name and the date. A mark records the line and the source text it was made against, and asks you to look again once either changes.
- **Accepting a finding.** `w` writes a waiver for a failure or a warning, with your reason, to `checks/waivers.csv`, just as you'd write one by hand.
- **Your own edits.** `e`, or a double-click on any line, edits that line of the note, and the checks run again once it's saved.

`j` and `k` step through the claims, and `J` and `K` skip to the ones not yet marked; `?` lists every key. The list on the left can show only some verdicts, only the claims not yet marked, or the claims grouped by source.

The page is served from your computer to your computer only (`127.0.0.1`, port 8801 unless it's taken). It loads nothing from anywhere else, and only the page itself can send it a change. On the example workspace it shows everything and changes nothing.

## 6. Check a draft

Put the report you're writing in `drafts/`, as Markdown, as a Word document or PDF exported from wherever you write it, or as the HTML pages a site builds, and run:

```bash
drillcore assay
drillcore proof
drillcore overlap
```

`assay` judges each draft against the notes. A number the notes don't hold fails; one only a cited source holds is a warning, and so is one the notes hold only on lines about something else. A figure is read as a writer states it: a unit a table's heading or a line's label gives once applies to the figures under it, "tenfold" is 10x, and 7.4% passes as a rounding of the notes' 7.36%, saying so, when the line giving 7.36% is about what the sentence says and for its year. A quotation must be one the notes quote word for word; one only a cited source holds, or a term of a word or two in quotation marks, is a warning. A title the notes don't give whole, such as "Senior Vice President" made from a senior engineer and a vice president, is a warning. Web addresses must be ones the notes give, or ones `[assay.accept_addresses]` names with a reason, and names listed under `[assay] forbidden` in `workspace.toml` must not appear, except where `[assay.allowed]` lets one stand.

`proof` holds a draft together: each citation such as "(Northbridge Robotics 2025)" must name an entry of the draft's reference list (or the files `[proof] references` names), and a narrative one such as "Roe et al. (2024) argue" a year the list gives that author (a warning), each cross-reference ("section 2", "Exhibit 1", "Appendix A") a heading or caption that exists, each exhibit be captioned once and mentioned, each Total add up, and nothing personal (a local path, an email, an account handle) be left in. It also warns when a figure of the executive summary appears nowhere else in the drafts, or when a sentence that points to "(sections 2.1 and 4)" gives a figure those sections don't, and when a figure isn't in the text of the source its sentence cites, unless the sentence labels it as the author's working ("author's calculation from ...") and a worked-out line of the notes gives it. `overlap` lists any run of 12 or more words a draft shares with a fetched source, outside quotations.

None of the three reads a draft's reference list as what the draft says, and none reads a section you name as a record, such as a log of prompts quoted word for word: list its heading under `[drafts] records = ["Appendix B"]`.

![drillcore assay fails a draft that says "sixty" when the notes give no such figure](screenshots/assay.png)

Here the draft says the company has "some sixty fewer" staff. The notes give 1,757 and 1,820 but never sixty, so the draft fails. Run it now and the draft fails twice more, on its two quotations: the example notes quote nothing, so neither is one they give. (The two warnings in this picture are gone now: the notes give revenue as `551.1` on a table row labelled `Revenue, $M`, and the draft's `$551.1M` is matched to that cell.)

## 7. Follow a figure, and keep the sources current

```bash
drillcore trace 551.1               # where a figure came from: draft line, note row, source, passage
drillcore trace 01_northbridge.md:6 # the same for every figure on a draft's line
drillcore evidence                  # a page for each draft, every figure linked to its passage
```

`trace` follows a figure back through each link: the draft lines that state it, the note row that holds it, the source key that row cites, the address with its fetch date and hash, and the passage in the stored copy with the figure marked. Where a link is missing it says where the chain stops. `evidence` writes the same for a whole draft, as a page in `data/evidence/` with each figure and quotation linked to its highlighted passage and the last findings of `assay` and `check` beside the lines they concern. Both read only the stored copies.

```bash
drillcore inventory   # every source, its status, hash and the lines citing it
drillcore recheck     # fetch each source again and say what changed
drillcore newer       # a later SEC filing follows, or restates, one the notes use
drillcore names       # a name spelled more than one way in the notes and drafts
```

`recheck` never replaces the copy the notes were checked against: a changed page is kept beside it, with a short diff of the text, and a page that's gone gets the Internet Archive's closest copy recorded as a second address. `newer` only warns. `names` reads spacing, hyphens, accents and case, and `[names] preferred` in `workspace.toml` holds a name to the spelling you want.

A source with no public address, such as a PDF from a data room or an email, can stand behind a key too: `drillcore import-file deck.pdf --key S7` keeps it by its hash and reads its text, and the Sources entry names it as `file:deck.pdf`. `export-sources` writes every Sources list as BibTeX and CSL JSON for a reference manager, and `import-sources` reads one back as proposed entries in `data/proposed_sources.md`, never into the notes.

## Day to day

A typical pass after editing notes:

```bash
drillcore status   # what's out of date, and what to run next
drillcore run      # the whole pass
```

`run` does `sources`, `fetch`, `index`, `check` and `consistency`, then `assay` and `proof` when there are drafts, each once and in order by its own rules, and ends with a line for each step, naming the report to read for one that failed. It exits 1 when any step did, and a step that crashes is reported while the rest still run. `--offline` fetches nothing, `--notes-only` leaves out the draft checks, and `--all` has `check` and `assay` list every failure, not only the ones new since the last run.

Every report goes to the workspace's `data/` folder as CSV. `check`, `citations`, `quotes`, `arithmetic`, `claims`, `conflicts`, `consistency`, `names`, `overlap`, `assay`, `proof`, `stats` and `recheck` exit 1 when they find a problem, `sec` when a request to the SEC fails, and `trace` when no chain reaches a stored passage, so any of them can stop a script. `figures`, `newer` and `inventory` only report. `codedocs`, which needs no workspace and writes a CSV only where `--csv` says, exits 1 on a failure too.

With nothing to work on, such as no notes, no drafts, no `checks/xbrl_claims.csv` or no `[[sec.company]]`, a command exits 0 and says so on stderr, so a script carries on but the run doesn't read as all clear. A few exit 1 instead, because an empty run is the problem there: `check` when it judged nothing, `search` when there's no text to search, and `import-text` when there's no file of gathered text to load.

A PDF fetched by an earlier version was read without its pages, so a page pinpoint on it isn't judged. `drillcore fetch --reread` reads it again with them.

`--reread` reads every copy as this version reads a page, so a page kept by a version that read what the page hides loses that text, and a row that passed on it then fails. Run `check` before and after, and keep a copy of `data/drillcore.db` first: the earlier text can't be read again. A page whose words a script lays out reads as no text at all. Gather its text by hand and load it with `import-text`; `--reread` leaves text loaded that way as it is.

## Troubleshooting

| You see | Do this |
|---|---|
| `This is the example that ships with Drillcore` | Nothing names your workspace. Run `drillcore init <folder> --use`, or set `DRILLCORE_HOME`. |
| `Python found a different package named assay` | An earlier setup installed the assay from Pyrite. `python -m pip uninstall pyrite-jobs`, then `python -m pip install -e .` |
| `fetched 0, failed N` | The reason is printed for each. `fetch --retry-failed` tries them again; a 404, 410 or missing host it meets again an hour or more after the first fails the citation in `check`. |
| `N failed earlier` | Those addresses failed on an earlier run, and `fetch` doesn't try them again by itself. `fetch --retry-failed` does. |
| `refused N`, `N refused earlier` | Those sites refused this client (401, 403, 429 or 451). The refusal is recorded and they aren't asked again, `--retry-failed` or not: open each page yourself, save its text, and run `import-text`. |
| `blocked ... answered with a bot check, not the page` | The site sent a bot check in the page's place: a short page titled as a known challenge ("Client Challenge", "Just a moment..."), a very short one titled "Request Access" alone or after the site's name and a double colon ("Federal Register :: Request Access"), or a very short one opening with a challenge's words. `fetch` and `fetch --reread` name each such page; nothing else changes what's stored. It counts as a refusal: recorded, not kept as text, and not asked again. Open the page in your browser, let it load, save it, and run `import-text URL PAGE`, which loads what you give it. |
| `Some figures cite a source with no text held` | Each such source is listed with what to do: `fetch` one not fetched yet, `fetch --retry-failed` one that failed, or gather its text by hand and run `import-text`. |
| `Nothing in the notes was judged against a source` | No row cites a source whose text was fetched. The message says why: a source with no text yet, a key whose Sources entry gives no address, a row citing nothing, or a worked-out figure whose inputs no row gives. A line cites a source with a key, as (S1), and an entry `- **S1.** Title. https://...` under a Sources heading, or with a link to the page, `[title](https://...)`. |
| `... answered with an empty page` | `fetch --retry-failed` tries it again. If it stays empty, open it in a browser, gather its text by hand and run `import-text`. |
| `... was fetched, and is JSON` | If the notes take figures from that file itself, list its address under `[sources] read_json` in `workspace.toml` and run `fetch`. Otherwise leave it: `claims` checks figures a data service tags. |
| `No SEC facts are loaded` | Run `drillcore sec` before `claims`. |
| A PDF source has no text | Install poppler's `pdftotext` and run `drillcore fetch --reread`. |
| `status` says text is stored that reads as a bot check | An older version kept a bot check as a page's text. Until it's read again, `check` and `assay` judge nothing against it, and `check` lists it as a source with no text held. Run `drillcore fetch --reread`, which records each as a refusal, then save each page from your browser and load it with `import-text URL PAGE`. `status` and `check` only read it, and change nothing stored. |

## Working on the code

See [Work on it](../README.md#work-on-it) in the README and [CLAUDE.md](../CLAUDE.md) for the rules the code is held to.
