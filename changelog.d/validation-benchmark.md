### Added

- **A validation benchmark**, in `validation/`. It plants errors of known kinds, one at a time, in fictional notes and drafts that are otherwise right, then runs `check`, `figures` and `assay` on them as a user would. It reports how often each kind of error is caught or flagged, and how often a right claim is flagged, each with a 95% interval, and lists every miss and false alarm. `python tools/validate.py` reruns it, and a test fails when the published results no longer match what the code gives.
