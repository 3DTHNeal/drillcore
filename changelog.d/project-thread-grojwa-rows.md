### Added

- **A working on a row not marked as worked out is said to be not recomputed.** A row that writes a figure with a working in brackets after it, as `+6.9% (812.4 against 760.9)`, `70.8% (67.5 of 95.4)` or `$27.9M (= 95.4 - 67.5)`, but that neither it, its heading nor the prose leading into it marks COMPUTED, derived or implied, used to pass unnoticed. `arithmetic` now lists it as unmarked and counts it, and `check` counts it as not recomputed under arithmetic, so a marker left out no longer hides a wrong working. It's a notice, never a failure, even under `--strict`; mark the row and its working is recomputed (#56).

### Fixed

- **A key written on a row replaces its heading's, even when that key has no address.** Under a heading that names S1, a row citing only S2, whose Sources entry gives no address, was judged against S1 and failed against a source it never cited, and `review` showed it beside S1. The row's figures and quotations are now not judged, saying the key has no address, and the failure is the citation's alone; `check`, `figures`, `quotes`, `review` and `trace` all read the row's own key. A word on the row shaped like a key the note could cite, such as an S9 no list names, counts the same way, as `citations` already counted it (#26).
