### Changed

- **`check` fails the right digits at a scale the source contradicts.** A figure found only at another scale fails (`wrong_scale`) when the note states a scale, by its own words ("$43.8bn") or a bare cell's row label, column or table heading ("| Revenue, $M | 1,284,617 |"), and every place the source gives the digits states another, beside the figure or, for money, in its table's heading or lead-in ("$43.8 million", "(in thousands)"). A figure restated in millions from a table in thousands still passes, and so does one the source gives somewhere without a scale, or in a row for a per-share figure, a ratio, a rate, a margin or a count (#52).
- **`check` fails a true figure the source gives only for another full year.** Last year's figure in this year's column fails (`other_period`) when the note's column heading or clause names one year, and every place the source gives the figure names one other year of the same basis, in a column headed by that year alone or a sentence where the year is the figure's own and not a base ("7% above 2024") or a bound ("since 2021"). A quarter, half or month, a fiscal year set against a bare one, an opening balance, a split year and anything that compares stay as they were, and `figures` still warns of them (#51).

### Fixed

- **A currency figure in millions no longer reads as a length of months.** The "3M" of "$187.3M" or "$3M" was taken for three months, so `figures`, `consistency` and `conflicts` could read "$187.3M at the end of 2025" as a quarter's figure. A currency code then a space ("USD 3M") is still read that way.
