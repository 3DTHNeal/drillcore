# How well the checks work: a seeded-error benchmark

This folder asks a question someone deciding whether to trust Drillcore should ask: **when a note or draft holds an error, how often does the tool catch it, and when a claim is right, how often does the tool flag it anyway?**

It answers it with a benchmark anyone can run again. Errors of known kinds are planted, one at a time, into notes and drafts that are otherwise right. Every outcome is counted, and every miss and false alarm is listed. The figures are in [RESULTS.md](RESULTS.md), which the code writes. This page says how they were made and how far they go.

## In short

- **A wrong digit is caught.** The tool caught almost every figure with a digit changed, swapped or off by one in its last place, and every working whose result was changed. It caught every quotation with a word changed, dropped or swapped. That holds for notes checked against sources (`check`, `figures`) and for drafts checked against notes (`assay`).
- **A true figure in the wrong place mostly isn't.** Some errors use a figure the source really gives, put where it doesn't belong: last year's figure in this year's column, statutory profit given as adjusted, guidance that was later replaced. `check` passes almost all of them, because the figure is in the source it cites. `figures` warns about roughly two in three, when it can read a different period or label beside the figure in the source. `assay` warns when the draft's figure is in a source but not in the notes. None of the three fails such an error. **If you use only `check`, you are not checking for this kind of error.** Run `figures` and read its warnings. `claims`, which compares figures with a company's own tagged filings, is the strict test for SEC data, but this benchmark doesn't measure it.
- **The right digits at the wrong scale pass the notes checks.** "$43.8bn" against a source saying "$43.8 million" passes `check` and `figures`. That follows from a documented choice: a figure counts as found at another scale, so that 551.1 matches 551,102 in a table stated in thousands. `assay` warns about scale errors in drafts.
- **False alarms are mostly warnings.** No correct claim in a note failed. A few correct claims drew warnings, most often because the note describes a figure in words the source doesn't use near it ("Headline CPI" for a source that says "consumer prices"). In drafts, two correct roundings failed: "7%" for a note's "+6.8%" and "some 4,200" for 4,215. "About 9%" for 9.2% drew a warning. Those are listed in RESULTS.md and filed as issues.

The rates and their intervals are in [RESULTS.md](RESULTS.md#summary). Read them with the limits below in mind, because they come from a small corpus that isn't real-world data.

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

Each case has its sources as HTML pages, a note written from them, a draft written from the note, and a `case.toml`. The `case.toml` labels every claim with the line it's on, the text that states it, and its kind: a figure, a quotation or a worked-out figure. Every claim in the note and draft is right. The notes follow the shape the [README](../README.md) documents: figures in table rows and bullets, each citing its source key, and workings under a COMPUTED lead-in.

The ground truth is checked without the tool, by the `Corpus` tests in [`tools/tests/test_validate.py`](../tools/tests/test_validate.py). Each clean figure must be written in the text of its source, or of its note for a draft. Each quotation must be word for word in its source. Each working's formula must come out to the figure written, to the places written.

### The variants

From each claim, [`tools/validate.py`](../tools/validate.py) makes variants. Each variant is a copy of the note or draft with that one claim changed, and every other line left as it was.

Planted errors, which should be flagged:

- **By rule, for every claim of a kind**, so the authors couldn't choose easy cases. For a figure, the last digit is moved by one, the second digit by five, or the first two different neighbouring digits are swapped. For a working, its result gets the same changes, or has its sign turned over. For a quotation, its middle word is dropped, or swapped with the next one.
- **Named in the case**, where an error needs knowledge of the source. These are a figure of another period or line item that the source also gives, a superseded figure, a figure at the wrong scale or in the wrong unit, a citation of a source that doesn't hold the figure, a changed word in a quotation, and a changed input to a working.

Correct variants, which shouldn't be flagged: the clean claims themselves, plus restatements named in the case. Those are a rounding in a draft, a unit spelled out, curly quotation marks, more or fewer decimal places, and a figure in cents. Two variants that would give the same text are made once.

### How each variant is judged

The runner builds two fresh workspaces and runs the tool on them as a user would, through its command line:

1. **Notes against sources.** Every note variant goes in one workspace with the sources' text. The sources' HTML is read by the tool's own HTML reader and loaded with `import-text`, as text gathered by hand is. Then `check --strict` and `figures` run.
2. **Drafts against notes.** Every draft variant goes in a second workspace with the clean notes and the sources. `[[assay.scope]]` holds each case's drafts to its own note, and `assay` runs.

A claim's outcome is the worst verdict on its line about it: **fail**, **warn**, **not judged** or **pass**. A finding is about a claim when the item it reports names the claim's figure, or the claim's words for a quotation. A finding on the line that names no claim counts against every claim on the line. What the checks reported on the clean files away from every labelled line is listed as well. In this run there was none.

### What is counted

- **Caught**: the share of planted errors that failed.
- **Flagged**: the share that failed or drew a warning. A warning asks a person to look, so it's a catch for someone who reads warnings, and a miss for someone who reads only the exit status.
- **False alarm rates**: the same shares for correct claims.

Each rate comes with a 95% Wilson score interval, which stays sensible for small counts and for rates near 0 or 100%. RESULTS.md gives the rates by checker, by class of error, and by each kind of variant. It also lists every planted error that wasn't flagged and every correct claim that was. For each miss, it says whether the wrong figure is itself written in what the claim is held to, as written or at a thousandfold scale. That is what decides most misses.

## How far the figures go

- **The cases are fictional and few.** There are five cases with 91 labelled claims. Every case is English-language financial or statistical reporting, and every source is HTML. PDFs and their page pinpoints, filings read from the SEC, JSON and CSV sources, and other fields aren't covered. The intervals reflect the sample size, not how well these cases stand for your notes.
- **The rates are rates for these errors, not for your errors.** Each variant holds one planted error of a known kind. The mix of kinds was chosen by the authors, so the pooled rates in the summary depend on that mix. Read the per-class rows. How often a real note holds each kind of error, and so how many of a tool's flags are real, would need real notes labelled by hand. That is a separate study.
- **The tool and the corpus come from the same project.** The corpus was written by the AI assistant that also works on the tool. Three things guard against a benchmark that flatters the tool. Most errors are made by rule, for every claim. Every outcome is published, misses included. The ground truth is checked independently of the tool.
- **The protocol, as it happened.** The corpus was written before the first run. After the first run, one fault in the corpus was found and fixed. Its workings sat under a heading the tool doesn't treat as worked out, so they were never judged. A COMPUTED lead-in was added, as the README documents. That fault is a finding in its own right: a working that isn't marked is reported only as "cites no source", and nothing says it was never recomputed. Two invented product and place names were also renamed so that they couldn't be read as real ones. No code under `tools/drillcore` or `tools/assay` was changed for this benchmark.
- **Attribution is by line and by figure.** A finding counts against the claim whose figure it names. It doesn't count against a claim on the same line with a different figure. A warning that names the right figure for the wrong reason would still count as flagged. Every finding is kept in `results.json` with its reason, so each one can be read.
- **The commands not measured:** `claims`, `conflicts`, `consistency`, `newer`, `proof`, `names`, `overlap`, `codedocs` and `recheck`.

## Run it again

```
python tools/validate.py            # run it and print the summary
python tools/validate.py --write    # write results.json and RESULTS.md
python tools/validate.py --check    # exit 1 unless they are what a run gives now
```

The runner reads nothing from your workspace and fetches nothing. Its workspaces are made in a temporary folder and removed afterwards. A test in the suite, `Published`, runs the benchmark and fails if `results.json` or `RESULTS.md` differs from what the code gives now. A change to the checks that moves any figure therefore has to come with the new results, and the change shows in the pull request's diff.

To add a case, add a folder to `corpus/` with `case.toml`, `note.md`, `draft.md` and `sources/`, and follow an existing case. The `Corpus` tests then check its ground truth.
