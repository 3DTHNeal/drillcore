### Changed

- **`check` fails the right digits at a scale the source contradicts.** A figure found only at another scale fails (`wrong_scale`) when the note states a scale, by its own words ("$43.8bn") or a bare cell's row label, column or table ("| Revenue, $M | 1,284,617 |"), and every place the source gives the digits states another, beside the figure or in its table's heading or lead-in ("$43.8 million", "(in thousands)"). A figure restated in millions from a table in thousands still passes, and so does one the source gives somewhere without a scale (#52).
- **`check` fails a true figure the source gives only for another full year.** Last year's figure in this year's column fails (`other_period`) when the note's own column heading or clause names a year and every place the source gives the figure names one other full year, of the same basis. A quarter, half or month, a fiscal year set against a bare one, an opening balance, and a figure the source also gives where it names no period stay as they were, and `figures` still warns of them (#51).

### Fixed

- **"$187.3M" no longer reads as three months.** The "3M" at the end of a figure in millions was taken for a length of months, so `figures` could report a figure "at the end of 2025" as beside another period.
