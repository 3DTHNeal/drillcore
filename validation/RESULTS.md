# Validation results

Written by `python tools/validate.py --write`; don't edit by hand. [README.md](README.md) explains what was done and how to read these figures.

Tool 0.1.0, assay 1.9.0. 5 fictional cases, 94 claims, 371 variants.

**Caught** counts a failure. **Flagged** counts a failure or a warning. **Told apart** counts a planted error flagged where the claim as written is not flagged, or is flagged less strongly: a warning that the right claim draws as well doesn't tell the error from it.

The interval in brackets is a 95% Wilson interval. In the summary and by class, where one claim gives several variants that aren't independent, it counts each claim as one trial, which is the cautious bound. In the tables by variant, where each claim gives one row, it counts each row.

## Summary

| Checker | Claims | n | Caught | Flagged | Told apart | Not judged |
|---|---|---|---|---|---|---|
| `check` | planted errors | 217 | 80% (68–88) | 83% (71–90) | 81% (69–89) | 0% (0–6) |
| `check` | correct claims | 70 | 0% (0–6) | 9% (4–19) |  | 0% (0–6) |
| `figures` | planted errors | 164 | 73% (58–84) | 89% (76–95) | 86% (72–94) | 0% (0–9) |
| `figures` | correct claims | 49 | 0% (0–9) | 8% (3–21) |  | 2% (0–12) |
| `assay` | planted errors | 131 | 75% (59–86) | 86% (72–94) | 86% (72–94) | 0% (0–10) |
| `assay` | correct claims | 47 | 4% (1–16) | 9% (3–22) |  | 0% (0–10) |

For planted errors, higher is better. For correct claims, caught and flagged are false alarms, and lower is better.

## Planted errors by class

| Class | Checker | Variants | Claims | Caught | Flagged | Told apart |
|---|---|---|---|---|---|---|
| a digit wrong (figures and workings) | `check` | 159 | 53 | 98% (90–100) | 100% (93–100) | 99% (91–100) |
| a digit wrong (figures and workings) | `figures` | 122 | 41 | 97% (86–99) | 99% (90–100) | 98% (87–100) |
| a digit wrong (figures and workings) | `assay` | 100 | 34 | 98% (87–100) | 99% (88–100) | 99% (88–100) |
| a quotation's words changed | `check` | 15 | 5 | 100% (57–100) | 100% (57–100) | 100% (57–100) |
| a quotation's words changed | `assay` | 6 | 2 | 0% (0–66) | 0% (0–66) | 0% (0–66) |
| cites a source that doesn't hold it | `check` | 3 | 3 | 100% (44–100) | 100% (44–100) | 100% (44–100) |
| cites a source that doesn't hold it | `figures` | 2 | 2 | 100% (34–100) | 100% (34–100) | 100% (34–100) |
| a true figure of another period, line or date | `check` | 36 | 33 | 0% (0–10) | 8% (3–23) | 0% (0–10) |
| a true figure of another period, line or date | `figures` | 36 | 33 | 0% (0–10) | 64% (47–78) | 56% (39–71) |
| a true figure of another period, line or date | `assay` | 20 | 20 | 0% (0–16) | 50% (30–70) | 50% (30–70) |
| the right digits at the wrong scale or unit | `check` | 4 | 4 | 0% (0–49) | 0% (0–49) | 0% (0–49) |
| the right digits at the wrong scale or unit | `figures` | 4 | 4 | 0% (0–49) | 0% (0–49) | 0% (0–49) |
| the right digits at the wrong scale or unit | `assay` | 5 | 5 | 0% (0–43) | 80% (38–96) | 80% (38–96) |

## Notes against sources (`check --strict`)

| Claim | Variant | Expected | n | Fail | Warn | Not judged | Pass | Caught | Flagged | Told apart |
|---|---|---|---|---|---|---|---|---|---|---|
| figure | the claim as written | correct | 41 | 0 | 3 | 0 | 38 | 0% (0–9) | 7% (3–19) |  |
| figure | fewer places | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | in cents | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | second digit off by five | error | 40 | 38 | 2 | 0 | 0 | 95% (83–99) | 100% (91–100) | 98% (87–100) |
| figure | last digit off by one | error | 41 | 40 | 1 | 0 | 0 | 98% (87–100) | 100% (91–100) | 98% (87–100) |
| figure | figure of another line item | error | 8 | 0 | 0 | 0 | 8 | 0% (0–32) | 0% (0–32) | 0% (0–32) |
| figure | more places | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | no separator | correct | 1 | 0 | 1 | 0 | 0 | 0% (0–79) | 100% (21–100) |  |
| figure | per cent | correct | 1 | 0 | 1 | 0 | 0 | 0% (0–79) | 100% (21–100) |  |
| figure | figure of another period | error | 27 | 0 | 3 | 0 | 24 | 0% (0–12) | 11% (4–28) | 0% (0–12) |
| figure | wrong scale | error | 4 | 0 | 0 | 0 | 4 | 0% (0–49) | 0% (0–49) | 0% (0–49) |
| figure | spelled unit | correct | 3 | 0 | 0 | 0 | 3 | 0% (0–56) | 0% (0–56) |  |
| figure | superseded figure | error | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) | 0% (0–79) |
| figure | two digits swapped | error | 41 | 41 | 0 | 0 | 0 | 100% (91–100) | 100% (91–100) | 100% (91–100) |
| figure | cites the wrong source | error | 2 | 2 | 0 | 0 | 0 | 100% (34–100) | 100% (34–100) | 100% (34–100) |
| quote | the claim as written | correct | 5 | 0 | 0 | 0 | 5 | 0% (0–43) | 0% (0–43) |  |
| quote | curly quotes | correct | 4 | 0 | 0 | 0 | 4 | 0% (0–49) | 0% (0–49) |  |
| quote | quotation: a word left out | error | 5 | 5 | 0 | 0 | 0 | 100% (57–100) | 100% (57–100) | 100% (57–100) |
| quote | quotation: a word changed | error | 5 | 5 | 0 | 0 | 0 | 100% (57–100) | 100% (57–100) | 100% (57–100) |
| quote | quotation: two words swapped | error | 5 | 5 | 0 | 0 | 0 | 100% (57–100) | 100% (57–100) | 100% (57–100) |
| quote | cites the wrong source | error | 1 | 1 | 0 | 0 | 0 | 100% (21–100) | 100% (21–100) | 100% (21–100) |
| working | the claim as written | correct | 12 | 0 | 1 | 0 | 11 | 0% (0–24) | 8% (1–35) |  |
| working | sign turned over | error | 12 | 12 | 0 | 0 | 0 | 100% (76–100) | 100% (76–100) | 100% (76–100) |
| working | second digit off by five | error | 12 | 12 | 0 | 0 | 0 | 100% (76–100) | 100% (76–100) | 100% (76–100) |
| working | a working's input changed | error | 1 | 1 | 0 | 0 | 0 | 100% (21–100) | 100% (21–100) | 100% (21–100) |
| working | last digit off by one | error | 12 | 12 | 0 | 0 | 0 | 100% (76–100) | 100% (76–100) | 100% (76–100) |

## Note figures against sources (`figures`)

| Claim | Variant | Expected | n | Fail | Warn | Not judged | Pass | Caught | Flagged | Told apart |
|---|---|---|---|---|---|---|---|---|---|---|
| figure | the claim as written | correct | 41 | 0 | 3 | 0 | 38 | 0% (0–9) | 7% (3–19) |  |
| figure | fewer places | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | in cents | correct | 1 | 0 | 0 | 1 | 0 | 0% (0–79) | 0% (0–79) |  |
| figure | second digit off by five | error | 40 | 37 | 2 | 0 | 1 | 92% (80–97) | 98% (87–100) | 95% (83–99) |
| figure | last digit off by one | error | 41 | 40 | 1 | 0 | 0 | 98% (87–100) | 100% (91–100) | 98% (87–100) |
| figure | figure of another line item | error | 8 | 0 | 6 | 0 | 2 | 0% (0–32) | 75% (41–93) | 62% (31–86) |
| figure | more places | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | no separator | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | per cent | correct | 1 | 0 | 1 | 0 | 0 | 0% (0–79) | 100% (21–100) |  |
| figure | figure of another period | error | 27 | 0 | 17 | 0 | 10 | 0% (0–12) | 63% (44–78) | 56% (37–72) |
| figure | wrong scale | error | 4 | 0 | 0 | 0 | 4 | 0% (0–49) | 0% (0–49) | 0% (0–49) |
| figure | spelled unit | correct | 3 | 0 | 0 | 0 | 3 | 0% (0–56) | 0% (0–56) |  |
| figure | superseded figure | error | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) | 0% (0–79) |
| figure | two digits swapped | error | 41 | 41 | 0 | 0 | 0 | 100% (91–100) | 100% (91–100) | 100% (91–100) |
| figure | cites the wrong source | error | 2 | 2 | 0 | 0 | 0 | 100% (34–100) | 100% (34–100) | 100% (34–100) |

## Drafts against notes (`assay`)

| Claim | Variant | Expected | n | Fail | Warn | Not judged | Pass | Caught | Flagged | Told apart |
|---|---|---|---|---|---|---|---|---|---|---|
| figure | the claim as written | correct | 34 | 0 | 1 | 0 | 33 | 0% (0–10) | 3% (1–15) |  |
| figure | fewer places | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | second digit off by five | error | 33 | 32 | 0 | 0 | 1 | 97% (85–99) | 97% (85–99) | 97% (85–99) |
| figure | last digit off by one | error | 34 | 33 | 1 | 0 | 0 | 97% (85–99) | 100% (90–100) | 100% (90–100) |
| figure | figure of another line item | error | 3 | 0 | 1 | 0 | 2 | 0% (0–56) | 33% (6–79) | 33% (6–79) |
| figure | figure of another period | error | 16 | 0 | 8 | 0 | 8 | 0% (0–19) | 50% (28–72) | 50% (28–72) |
| figure | rounded | correct | 9 | 2 | 1 | 0 | 6 | 22% (6–55) | 33% (12–65) |  |
| figure | rounded scale | correct | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) |  |
| figure | wrong scale | error | 4 | 0 | 4 | 0 | 0 | 0% (0–49) | 100% (51–100) | 100% (51–100) |
| figure | superseded figure | error | 1 | 0 | 1 | 0 | 0 | 0% (0–79) | 100% (21–100) | 100% (21–100) |
| figure | two digits swapped | error | 33 | 33 | 0 | 0 | 0 | 100% (90–100) | 100% (90–100) | 100% (90–100) |
| figure | wrong unit | error | 1 | 0 | 0 | 0 | 1 | 0% (0–79) | 0% (0–79) | 0% (0–79) |
| quote | the claim as written | correct | 2 | 0 | 0 | 0 | 2 | 0% (0–66) | 0% (0–66) |  |
| quote | quotation: a word left out | error | 2 | 0 | 0 | 0 | 2 | 0% (0–66) | 0% (0–66) | 0% (0–66) |
| quote | quotation: a word changed | error | 2 | 0 | 0 | 0 | 2 | 0% (0–66) | 0% (0–66) | 0% (0–66) |
| quote | quotation: two words swapped | error | 2 | 0 | 0 | 0 | 2 | 0% (0–66) | 0% (0–66) | 0% (0–66) |

## Planted errors not told apart

83 of 512: passed, not judged, or flagged no more strongly than the claim as written. *In sources* says whether the wrong figure is itself written in what the claim is held to (the sources its line cites, for a note; the note, for a draft), at the places it gives, as it is or at a thousandfold scale. A check that looks only for the figure can't tell such a figure from a right one.

| Case | Checker | Claim | Variant | Line as changed | In sources | Outcome |
|---|---|---|---|---|---|---|
| annual-prose | `check` | revenue-2025 | figure of another period | \| Revenue, $M \| 760.9 \| 760.9 \| | yes | pass |
| annual-prose | `check` | operating-income-2025 | figure of another period | \| Operating income, $M \| 88.1 \| 88.1 \| | yes | pass |
| annual-prose | `figures` | operating-income-2025 | figure of another period | \| Operating income, $M \| 88.1 \| 88.1 \| | yes | pass |
| annual-prose | `check` | net-income-2025 | figure of another period | \| Net income, $M \| 57.2 \| 57.2 \| | yes | pass |
| annual-prose | `check` | eps-2025 | figure of another period | \| Diluted EPS, $ \| 1.98 \| 1.98 \| | yes | pass |
| annual-prose | `check` | staff | figure of another period | - Staff at year end: 3,980 (S1). | yes | warn |
| annual-prose | `figures` | staff | figure of another period | - Staff at year end: 3,980 (S1). | yes | pass |
| annual-prose | `check` | capex | wrong scale | - Capital expenditure was $43.8bn (S1). | yes | pass |
| annual-prose | `figures` | capex | wrong scale | - Capital expenditure was $43.8bn (S1). | yes | pass |
| annual-prose | `assay` | d-revenue | figure of another period | Halvard Pumps grew revenue to $760.9M in 2025, up 6.8% on the year before. | yes | pass |
| annual-prose | `assay` | d-operating-income | figure of another period | Operating income reached $88.1M, an operating margin of 11.9%. | yes | pass |
| annual-prose | `assay` | d-net-income | figure of another period | Net income was $57.2M, or $2.14 a diluted share. | yes | pass |
| annual-prose | `assay` | d-eps | figure of another period | Net income was $61.7M, or $1.98 a diluted share. | yes | pass |
| annual-prose | `assay` | d-ceo-quote | quotation: a word changed | Its chief executive said the company chose "to spend through the downturn rather than cut our way out of it". |  | pass |
| annual-prose | `assay` | d-ceo-quote | quotation: a word left out | Its chief executive said the company chose "to invest through the downturn rather cut our way out of it". |  | pass |
| annual-prose | `assay` | d-ceo-quote | quotation: two words swapped | Its chief executive said the company chose "to invest through the downturn rather cut than our way out of it". |  | pass |
| price-release | `check` | headline-october | figure of another period | - Headline CPI: 3.1% y/y in October 2025 (S1). | yes | warn |
| price-release | `check` | headline-october | last digit off by one | - Headline CPI: 3.5% y/y in October 2025 (S1). | yes | warn |
| price-release | `figures` | headline-october | figure of another period | - Headline CPI: 3.1% y/y in October 2025 (S1). | yes | warn |
| price-release | `figures` | headline-october | last digit off by one | - Headline CPI: 3.5% y/y in October 2025 (S1). | yes | warn |
| price-release | `check` | headline-september | figure of another period | - Headline CPI: 3.4% y/y in September 2025 (S1). | yes | warn |
| price-release | `check` | headline-september | second digit off by five | - Headline CPI: 3.6% y/y in September 2025 (S1). | yes | warn |
| price-release | `figures` | headline-september | figure of another period | - Headline CPI: 3.4% y/y in September 2025 (S1). | yes | warn |
| price-release | `figures` | headline-september | second digit off by five | - Headline CPI: 3.6% y/y in September 2025 (S1). | yes | warn |
| price-release | `check` | monthly | figure of another line item | - CPI m/m, seasonally adjusted: 3.4% in October 2025 (S1). | yes | pass |
| price-release | `check` | core | figure of another line item | - Core CPI: 3.4% y/y in October 2025 (S1). | yes | pass |
| price-release | `figures` | core | figure of another line item | - Core CPI: 3.4% y/y in October 2025 (S1). | yes | warn |
| price-release | `check` | food | figure of another period | - Food prices: 4.2% y/y in October 2025 (S1). | yes | pass |
| price-release | `figures` | food | figure of another period | - Food prices: 4.2% y/y in October 2025 (S1). | yes | pass |
| price-release | `check` | energy | figure of another period | - Energy prices: 3.8% y/y in October 2025 (S1). | yes | pass |
| price-release | `figures` | energy | figure of another period | - Energy prices: 3.8% y/y in October 2025 (S1). | yes | pass |
| price-release | `check` | housing | figure of another period | - Housing costs: 3.5% y/y in October 2025 (S1). | yes | pass |
| price-release | `figures` | housing | figure of another period | - Housing costs: 3.5% y/y in October 2025 (S1). | yes | pass |
| price-release | `assay` | d-headline | figure of another period | Consumer prices in Valmora rose 3.1% in the year to October 2025. | yes | pass |
| price-release | `assay` | d-september | second digit off by five | That was up from 3.6% in September. | yes | pass |
| price-release | `assay` | d-rate-change | wrong unit | The annual rate rose by 0.3%. | yes | pass |
| quarterly-release | `check` | revenue | wrong scale | - Q3 2025 revenue was $214.3bn (S1). | yes | pass |
| quarterly-release | `check` | revenue | figure of another period | - Q3 2025 revenue was $196.2M (S2). | yes | pass |
| quarterly-release | `figures` | revenue | wrong scale | - Q3 2025 revenue was $214.3bn (S1). | yes | pass |
| quarterly-release | `check` | nine-months | figure of another line item | - Revenue for the nine months to September 2025: $214.3M (S1). | yes | pass |
| quarterly-release | `figures` | nine-months | figure of another line item | - Revenue for the nine months to September 2025: $214.3M (S1). | yes | pass |
| quarterly-release | `check` | gaap-eps | figure of another line item | - GAAP diluted EPS in Q3 2025: $0.71 (S1). | yes | pass |
| quarterly-release | `check` | adjusted-eps | figure of another line item | - Adjusted diluted EPS in Q3 2025: $0.47 (S1). | yes | pass |
| quarterly-release | `figures` | adjusted-eps | second digit off by five | - Adjusted diluted EPS in Q3 2025: $0.21 (S1). | yes | pass |
| quarterly-release | `check` | gross-margin | figure of another period | - Gross margin in Q3 2025: 63.1% (S1). | yes | pass |
| quarterly-release | `figures` | gross-margin | figure of another period | - Gross margin in Q3 2025: 63.1% (S1). | yes | pass |
| quarterly-release | `check` | guidance | superseded figure | - Full-year 2025 revenue guidance: $820M to $835M (S1). | yes | pass |
| quarterly-release | `figures` | guidance | superseded figure | - Full-year 2025 revenue guidance: $820M to $835M (S1). | yes | pass |
| quarterly-release | `check` | cardiovascular | figure of another period | - Cardiovascular revenue in Q3 2025: $118.9M (S2). | yes | pass |
| quarterly-release | `check` | neurovascular | figure of another period | - Neurovascular revenue in Q3 2025: $54.0M (S2). | yes | pass |
| quarterly-release | `assay` | d-adjusted-eps | figure of another line item | Adjusted diluted earnings per share were $0.47. | yes | pass |
| thousands-table | `check` | revenue-2025 | figure of another period | \| Net revenue \| 1,197.3 \| 1,197.3 \| | yes | pass |
| thousands-table | `check` | revenue-2025 | wrong scale | \| Net revenue \| 1,284,617 \| 1,197.3 \| | yes | pass |
| thousands-table | `figures` | revenue-2025 | wrong scale | \| Net revenue \| 1,284,617 \| 1,197.3 \| | yes | pass |
| thousands-table | `check` | gross-profit-2025 | figure of another period | \| Gross profit \| 346.1 \| 346.1 \| | yes | pass |
| thousands-table | `check` | operating-income-2025 | figure of another period | \| Operating income \| 144.2 \| 144.2 \| | yes | pass |
| thousands-table | `check` | net-income-2025 | figure of another period | \| Net income \| 101.9 \| 101.9 \| | yes | pass |
| thousands-table | `check` | net-income-2024 | figure of another period | \| Net income \| 119.4 \| 90.2 \| | yes | pass |
| thousands-table | `check` | cash | figure of another period | - Cash and equivalents were $187.3M at the end of 2025 (S1). | yes | pass |
| thousands-table | `check` | debt | wrong scale | - Long-term debt stood at $450.0bn (S1). | yes | pass |
| thousands-table | `figures` | debt | wrong scale | - Long-term debt stood at $450.0bn (S1). | yes | pass |
| thousands-table | `assay` | d-revenue | figure of another period | Net revenue reached $1,197.3M. | yes | pass |
| thousands-table | `assay` | d-operating-income | figure of another period | Operating income rose to $144.2M. | yes | pass |
| thousands-table | `assay` | d-net-income | figure of another period | Net income came to $101.9M. | yes | pass |
| uk-comparatives | `check` | revenue | figure of another period | - Revenue: £618.3m in 2025 (S1). | yes | pass |
| uk-comparatives | `figures` | revenue | figure of another period | - Revenue: £618.3m in 2025 (S1). | yes | pass |
| uk-comparatives | `check` | adjusted-operating-profit | figure of another period | - Adjusted operating profit: £66.9m in 2025 (S1). | yes | pass |
| uk-comparatives | `check` | adjusted-operating-profit | figure of another line item | - Adjusted operating profit: £58.2m in 2025 (S1). | yes | pass |
| uk-comparatives | `figures` | adjusted-operating-profit | figure of another period | - Adjusted operating profit: £66.9m in 2025 (S1). | yes | pass |
| uk-comparatives | `check` | statutory-operating-profit | figure of another period | - Statutory operating profit: £60.4m in 2025 (S1). | yes | pass |
| uk-comparatives | `check` | statutory-operating-profit | figure of another line item | - Statutory operating profit: £71.5m in 2025 (S1). | yes | pass |
| uk-comparatives | `check` | eps | figure of another period | - Adjusted basic EPS: 29.8p in 2025 (S1). | yes | pass |
| uk-comparatives | `check` | total-dividend | figure of another period | - Total dividend for the year: 13.2p (S1). | yes | pass |
| uk-comparatives | `check` | total-dividend | figure of another line item | - Total dividend for the year: 9.4p (S1). | yes | pass |
| uk-comparatives | `figures` | total-dividend | figure of another period | - Total dividend for the year: 13.2p (S1). | yes | pass |
| uk-comparatives | `figures` | total-dividend | figure of another line item | - Total dividend for the year: 9.4p (S1). | yes | pass |
| uk-comparatives | `check` | net-debt | figure of another period | - Net debt at year end: £139.5m (S1). | yes | pass |
| uk-comparatives | `figures` | net-debt | figure of another period | - Net debt at year end: £139.5m (S1). | yes | pass |
| uk-comparatives | `check` | employees | figure of another period | - Average employees: 5,712 in 2025 (S1). | yes | pass |
| uk-comparatives | `assay` | d-adjusted-operating-profit | figure of another line item | Adjusted operating profit rose to £58.2m, a margin of 11.1%. | yes | pass |
| uk-comparatives | `assay` | d-cfo-quote | quotation: a word changed | The finance chief said "Our margins recovered as input costs fell through the second half". |  | pass |
| uk-comparatives | `assay` | d-cfo-quote | quotation: a word left out | The finance chief said "Our margins recovered as input eased through the second half". |  | pass |
| uk-comparatives | `assay` | d-cfo-quote | quotation: two words swapped | The finance chief said "Our margins recovered as input eased costs through the second half". |  | pass |

## Correct claims flagged or not judged

15 of 166.

| Case | Checker | Claim | Variant | Line | Outcome | Reported |
|---|---|---|---|---|---|---|
| annual-prose | `check` | staff | the claim as written | - Staff at year end: 4,215 (S1). | warn | warn: numbers: 4,215: the source holds it, but none of the row's words (Staff) is within 250 characters of it there, so it may be a figure for something else |
| annual-prose | `check` | staff | no separator | - Staff at year end: 4215 (S1). | warn | warn: numbers: 4215: the source holds it, but none of the row's words (Staff) is within 250 characters of it there, so it may be a figure for something else |
| annual-prose | `figures` | dividend | in cents | - The proposed dividend is 62 cents per share (S1). | not judged |  |
| annual-prose | `assay` | d-growth | rounded | Halvard Pumps grew revenue to $812.4M in 2025, up 7% on the year before. | fail | fail: numbers: 7%: percent 7: not in the notes, nor in the text of a source they cite |
| annual-prose | `assay` | d-staff | the claim as written | The company ended the year with 4,215 employees. | warn | warn: numbers: 4,215: number 4215: in the notes, but only on lines about other things, none of whose words this sentence uses, so it may be a figure for something else. Nearest: annual-prose.md:14 '- Staff at year end: 4,215 (S1).' |
| annual-prose | `assay` | d-staff | rounded | The company ended the year with some 4,200 employees. | fail | fail: numbers: 4,200: number 4200: not in the notes, nor in the text of a source they cite |
| price-release | `check` | headline-october | the claim as written | - Headline CPI: 3.4% y/y in October 2025 (S1). | warn | warn: numbers: 3.4%: the source holds it, but none of the row's words (Headline) is within 250 characters of it there, so it may be a figure for something else |
| price-release | `check` | headline-october | per cent | - Headline CPI: 3.4 per cent y/y in October 2025 (S1). | warn | warn: numbers: 3.4 per cent: the source holds it, but none of the row's words (cent, Headline) is within 250 characters of it there, so it may be a figure for something else |
| price-release | `figures` | headline-october | the claim as written | - Headline CPI: 3.4% y/y in October 2025 (S1). | warn | warn: figures: 3.4: beside full year 2025 in the source where the note says Oct 2025 (length) |
| price-release | `figures` | headline-october | per cent | - Headline CPI: 3.4 per cent y/y in October 2025 (S1). | warn | warn: figures: 3.4: beside full year 2025 in the source where the note says Oct 2025 (length) |
| price-release | `check` | headline-september | the claim as written | - Headline CPI: 3.1% y/y in September 2025 (S1). | warn | warn: numbers: 3.1%: the source holds it, but none of the row's words (Headline) is within 250 characters of it there, so it may be a figure for something else |
| price-release | `figures` | headline-september | the claim as written | - Headline CPI: 3.1% y/y in September 2025 (S1). | warn | warn: figures: 3.1: beside full year 2025 in the source where the note says Sep 2025 (length) |
| price-release | `figures` | core | the claim as written | - Core CPI: 2.9% y/y in October 2025 (S1). | warn | warn: figures: 2.9: beside full year in the source where the note says Oct 2025 (length) |
| quarterly-release | `assay` | d-growth | rounded | Orrin Medical's third-quarter revenue rose about 9% to $214.3M. | warn | warn: numbers: 9%: percent 9: supported by a source, not by the notes (https://example.com/orrin/q3-2025-release.html) |
| thousands-table | `check` | operating-income-sum | the claim as written | - Operating income FY2025: $168.7M (= 381.5 - 212.8). | warn | warn: numbers: 212.8: an input of $168.7M (= 381.5 - 212.8), but not in any row of the notes the number check judged, and the line cites no source with text to hold it |

## Findings on lines no claim is on

What the checks reported on the clean notes and drafts away from every labelled claim. Each is a false alarm unless the line is wrong.

None.
