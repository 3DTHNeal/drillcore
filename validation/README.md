# How well the checks work: a seeded-error benchmark

This folder asks a question someone deciding whether to trust Drillcore should ask: **when a note or draft holds an error, how often does the tool catch it, and when a claim is right, how often does the tool flag it anyway?**

It answers it with a benchmark anyone can run again. Errors of known kinds are planted, one at a time, into notes and drafts that are otherwise right. Every outcome is counted, and every miss and false alarm is listed. The figures are in [RESULTS.md](RESULTS.md), which the code writes. This page says how they were made and how far they go.

## In short

- **A wrong digit is caught.** The tool caught almost every figure with a digit changed, swapped or off by one in its last place, and every working whose result was changed. That holds for notes checked against sources (`check`, `figures`) and for drafts checked against notes (`assay`).
- **A changed quotation is caught in notes and in drafts.** `check` caught every quotation in a note with a word changed, dropped or swapped, and `assay` every such quotation in a draft, as well as a quotation the notes never give at all ([#30](https://github.com/3DTHNeal/drillcore/issues/30)).
- **A true figure in the wrong place mostly isn't caught.** Some errors use a figure the source really gives, put where it doesn't belong: last year's figure in this year's column, statutory profit given as adjusted, guidance that was later replaced.
  - `check` fails a quarter of these: a figure the source gives only for another full year, where the note's column or clause names one year and every place in the source names another ([#51](https://github.com/3DTHNeal/drillcore/issues/51)). It passes the rest. A quarter, a month, a figure for another line, a superseded figure, a fiscal year set against a bare one, and a figure the source also gives somewhere it names no period beside, can each be read two ways, and failing them would fail right claims too.
  - `figures` tells a little under three quarters apart, when it can read a different period or label beside the figure in the source.
  - `assay` warns when the draft's figure is in a source but not in the notes.
  - **If you use only `check`, you are checking for this kind of error only where it can't be read two ways.** Run `figures` and read its warnings. For SEC data, `claims` is the strict test, since it compares figures with the company's own tagged filings, but this benchmark doesn't measure it.
- **The right digits at the wrong scale fail `check`.** "$43.8bn" against a source saying "$43.8 million", and 1,284,617 under a note's "$M" against a source's table in thousands, fail, since the note states one scale and the source, beside the very figure, another ([#52](https://github.com/3DTHNeal/drillcore/issues/52)). A figure the source gives at a scale it states apart from the figure, as a table in thousands does, still passes restated in millions. `figures` compares digits alone, so it still passes these, and a per-share "$0.21" can match "$214.3 million" there. `assay` warns about scale errors in drafts.
- **False alarms are mostly warnings, and they cluster.** No correct claim in a note failed, including an opening balance the source gives for the year before and figures restated in millions from a table in thousands. `figures` flags no correct claim. It used to read "the year to October 2025" as full year 2025 and warn of every annual rate in the price release, and it read an opening balance as the year it opens ([#54](https://github.com/3DTHNeal/drillcore/issues/54)). Two planted errors it warned of only through that misreading now pass it: a core rate given as the headline one, and an annual rate given as a monthly one. The warnings on correct claims mostly come from one cause, in `check`: the note describes a figure in words the source doesn't use near it, such as "Headline CPI" for a source that says "consumer prices".
- **A rounding of another line's or year's figure is flagged in drafts.** `assay` used to pass "12%" in a sentence about revenue growth because the notes give 11.9% for the operating margin, and "$761M" for 2025 revenue because they give $760.9M for 2024. A rounding now passes only on a line of the notes about what the sentence says and for its year, so the first fails and the second draws a warning that only a source holds it ([#61](https://github.com/3DTHNeal/drillcore/issues/61)). A sentence that names no year still takes a rounding of a figure for any year: the check can't tell which year it means.
- **Correct roundings pass in drafts.** "7%" for a note's "+6.8%", "some 4,200" employees for 4,215 staff and "about 9%" for 9.2% pass as roundings ([#55](https://github.com/3DTHNeal/drillcore/issues/55)). A percentage to one digit rounds only on a line of the notes about what its sentence says, and a whole number's trailing zeros are read as rounding only after a word such as "some" or "about". `assay` flags no correct claim.

The rates and their intervals are in [RESULTS.md](RESULTS.md#summary). Read them with the limits below in mind, because they come from a small corpus that isn't real-world data. The other problem the benchmark found is [#56](https://github.com/3DTHNeal/drillcore/issues/56) (unmarked workings silently not recomputed). Two more are fixed: `figures` now reads a figure in cents ([#57](https://github.com/3DTHNeal/drillcore/issues/57)), and a UK bracketed comparative against a note line that names no year, "Net debt at year end: £139.5m" ([#53](https://github.com/3DTHNeal/drillcore/issues/53)). That line is read with the one year the note's title names, and only against a comparative in brackets, so the catch depends on the note having such a title.

## What was done

### The corpus

[`corpus/`](corpus) holds five fictional cases, each written in a different style a researcher meets:

| Case | Source | What it tests |
|---|---|---|
| `annual-prose` | An annual report: a letter, prose results and a table in millions | Prose and table figures, a quotation, two workings |
| `thousands-table` | A 10-K statement of operations in thousands, three years | A note that restates the table in millions, so every figure is found at another scale, and three periods side by side |
| `uk-comparatives` | A UK annual report in £m and pence | The prior year given in brackets, "£642.8m (2024: £618.3m)", and adjusted against statutory figures |
| `price-release` | A statistics release | Annual and monthly rates, core and headline, two months in one table, percentage-point workings |
| `quarterly-release` | A results release and a supplement | Two sources, guidance that replaces earlier guidance, segment figures, quotations |

Each case has its sources as HTML pages, a note written from them, a draft written from the note, and a `case.toml`. Two drafts also quote a source. The `case.toml` labels every claim with the line it's on, the text that states it, and its kind: a figure, a quotation or a worked-out figure. Every claim in the note and draft is right. The notes follow the shape the [README](../README.md) documents: figures in table rows and bullets, each citing its source key, and workings under a COMPUTED lead-in.

The ground truth is checked without the tool, by the `Corpus` tests in [`tools/tests/test_validate.py`](../tools/tests/test_validate.py):

- Each clean figure must be written in the text of its source, or of its note for a draft. Where the note restates a table in thousands, the case names the source's figure, and the note's figure must round from it.
- Each quotation must be word for word in its source.
- Each working's formula must come out to the figure written, sign included, to the places written.
- Each planted figure of another period, line or date must be one that the source its line cites really gives.

The tests don't check that every other planted error is wrong, or that every correct restatement is right. Those are listed line by line in RESULTS.md for a reader to judge.

### The variants

From each claim, [`tools/validate.py`](../tools/validate.py) makes variants. Each variant is a copy of the note or draft with that one claim changed, and every other line left as it was.

Planted errors, which should be flagged:

- **By rule, for every claim of a kind**, so the authors couldn't choose easy cases. For a figure, the last digit is moved by one, the second digit by five, or the first two different neighbouring digits are swapped. For a working, its result has its last or second digit changed in the same way, or its sign turned over. For a quotation, its middle word is dropped, or swapped with the next one.
- **Named in the case**, where an error needs knowledge of the source. These are a figure of another period or line item that the source also gives, a superseded figure, a figure at the wrong scale or in the wrong unit, a citation of a source that doesn't hold the figure, a changed word in a quotation, an invented quotation, a rounding of a figure the note gives for another line or year, and a changed input to a working.

Correct variants, which shouldn't be flagged: the clean claims themselves, plus restatements named in the case. Those are a rounding in a draft, a unit spelled out, curly quotation marks, more or fewer decimal places, and a figure in cents. Two errors that would give the same text are made once. A restatement that would give an error's text is refused.

### How each variant is judged

The runner builds two fresh workspaces and runs the tool on them as a user would, through its command line:

1. **Notes against sources.** Every note variant goes in one workspace with the sources' text. The sources' HTML is read by the tool's own HTML reader and loaded with `import-text`, as text gathered by hand is. Then `check --strict` and `figures` run.
2. **Drafts against notes.** Every draft variant goes in a second workspace with the clean notes and the sources. `[[assay.scope]]` holds each case's drafts to its own note, and `assay` runs.

A claim's outcome is the worst verdict on its line about it: **fail**, **warn**, **not judged** or **pass**. A finding is about a claim when the item it reports names the claim's figure, or the claim's words for a quotation. A finding on the line that names no claim counts against every claim on the line. `figures` lists only what it couldn't confirm, so a figure it didn't read at all would look like a pass. The runner therefore reads which figures it read, and scores the rest as not judged. `check` and `assay` give no such list, so for them silence is scored as a pass. What the checks reported on the clean files away from every labelled line is listed as well. In this run there was none.

The runner stops if a command crashes or fails to write its report, rather than scoring what it didn't judge.

### What is counted

- **Caught**: the share of planted errors that failed.
- **Flagged**: the share that failed or drew a warning. A warning asks a person to look, so it's a catch for someone who reads warnings, and a miss for someone who reads only the exit status.
- **Told apart**: the share flagged where the claim as written isn't flagged, or is flagged less strongly. A warning that the right claim draws too, such as "Headline" not appearing near the figure, doesn't tell the error from the right claim, so it isn't counted here. This is the fairest single measure of a catch.
- **False alarm rates**: caught and flagged, for correct claims.

Each rate comes with a 95% Wilson score interval, which stays sensible for small counts and for rates near 0 or 100%. One claim gives several variants, and what makes the tool catch or miss one of them often holds for the rest. So the pooled rates in the summary and by class count each claim as one trial. That is the cautious bound, wider than the true interval when a claim's variants don't all go the same way. Within the tables by variant, each claim gives one row. Claims within a case still share a writing style, so even those intervals are somewhat narrow. RESULTS.md gives the rates by checker, by class of error, and by each kind of variant. It also lists every planted error that wasn't flagged and every correct claim that was. For each miss, it says whether the wrong figure is itself written in what the claim is held to, as written or at a thousandfold scale. That is what decides most misses.

## How far the figures go

- **The cases are fictional and few.** There are five cases with 91 labelled claims. Every case is English-language financial or statistical reporting, and every source is HTML. PDFs and their page pinpoints, filings read from the SEC, JSON and CSV sources, and other fields aren't covered. The intervals reflect the sample size, not how well these cases stand for your notes.
- **The rates are rates for these errors, not for your errors.** Each variant holds one planted error of a known kind. The mix of kinds was chosen by the authors, so the pooled rates in the summary depend on that mix. Read the per-class rows. How often a real note holds each kind of error, and so how many of a tool's flags are real, would need real notes labelled by hand. That is a separate study.
- **The tool and the corpus come from the same project.** The corpus was written by the AI assistant that also works on the tool. Three things guard against a benchmark that flatters the tool. Most errors are made by rule, for every claim. Every outcome is published, misses included. The ground truth is checked independently of the tool.
- **The protocol, as it happened.** The corpus was written before the first run. The corpus and the results arrived in one pull request, so nothing outside this page shows that order. Every change to the corpus since then is in the pull request's commits:
  - After the first run, the workings were found under a heading the tool doesn't treat as worked out, so they were never judged. A COMPUTED lead-in was added, as the README documents. That fault is a finding in its own right ([#56](https://github.com/3DTHNeal/drillcore/issues/56)).
  - Two invented product and place names were renamed, so that they couldn't be read as real ones.
  - After an adversarial review, one planted "period" error was found to cite a source that doesn't hold the figure. It was really a wrong-source error, so its citation was corrected. A test now checks every such error.
  - After the same review, draft quotations and a negative working were added, so that what the benchmark doesn't cover shows as a miss rather than going unmentioned.
  - No code under `tools/drillcore` or `tools/assay` was changed for this benchmark.
  - When `check` began failing scale and full-year period errors ([#52](https://github.com/3DTHNeal/drillcore/issues/52), [#51](https://github.com/3DTHNeal/drillcore/issues/51)), three scale errors, a spelled-out unit and an opening balance were added, the last a correct claim the period check must pass.
  - The fixes for [#53](https://github.com/3DTHNeal/drillcore/issues/53), [#54](https://github.com/3DTHNeal/drillcore/issues/54) and [#57](https://github.com/3DTHNeal/drillcore/issues/57) changed `figures`, each with tests of its own outside the corpus, including correct claims it must pass. The corpus wasn't changed for them.
- **Attribution is by line and by figure.** A finding counts against the claim whose figure it names. It doesn't count against a claim on the same line with a different figure. A warning that names the right figure for the wrong reason still counts as flagged. Every finding is kept in `results.json` with its reason, so each one can be read.
- **Some false alarms may be fair.** The three warnings on clean workings are each about an input (212.8, 618.3, 60.4) that no note row gives and the line doesn't cite a source for. A reader may well count them as real findings about provenance. Every note variant shares one workspace, and an input is traced wherever in the notes it's written, so two of these were hidden until `check` began failing the period errors whose notes wrote those figures.
- **The commands not measured:** `claims`, `conflicts`, `consistency`, `newer`, `proof`, `names`, `overlap`, `codedocs` and `recheck`.

## Run it again

```
python tools/validate.py            # run it and print the summary
python tools/validate.py --write    # write results.json and RESULTS.md
python tools/validate.py --check    # exit 1 unless they are what a run gives now
```

The runner reads nothing from your workspace and fetches nothing. Its workspaces are made in a temporary folder and removed afterwards. A test in the suite, `Published`, runs the benchmark and fails if `results.json` or `RESULTS.md` differs from what the code gives now. A change to the checks that moves any figure therefore has to come with the new results, and the change shows in the pull request's diff.

To add a case, add a folder to `corpus/` with `case.toml`, `note.md`, `draft.md` and `sources/`, and follow an existing case. Give its sources addresses of their own, since every case's sources share one workspace. A planted error a case names takes one of the names in `CLASSES` in `tools/validate.py`: `period`, `line`, `superseded`, `scale`, `unit`, `wrong_key`, `input` or `substitute`. The loader refuses a case it can't read as ground truth, and the `Corpus` tests then check what it says against its sources.
