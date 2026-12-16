### Changed

- **`figures` reads a line with no period by the year its note's title names, against a comparative in brackets.** "Net debt at year end: £139.5m" in a note titled "2025 results" is now warned of where the source gives £139.5m only as "(2024: £139.5m)". The title must name one whole year and no other heading another, the line must say nothing of another time ("a year earlier", "from", "prior", a month or a quarter), and the year is held against nothing but a comparative in brackets, where the source says plainly the figure is another year's (#53).

### Fixed

- **`figures` no longer reads "the year to October 2025" as full year 2025.** A year to a month, as statistics offices state an annual rate ("the year to October 2025", "the 12 months to September 2025"), is read as the year ending in that month, so a note's "3.4% y/y in October 2025" is no longer warned of, while "September 2025" against it still is. Such a rate is a change on the year, so a note's "m/m" beside it is warned of as another line (#54).
- **`figures` no longer holds an opening balance to the year it opens.** "Opening net debt for 2025" is no longer warned of against the source's "(2024: £139.5m)", since a year's opening balance is the year before's closing one.
- **`figures` reads a figure in cents.** "62 cents per share" was passed over as a small whole number. A figure of 10 or more in cents, "62 cents" or "62¢", is now looked for as $0.62 and as 62 (#57).
