### 2026-12-24 A typed count went stale

- **Symptom:** `validation/README.md` said 91 labelled claims where `validation/results.json` gives 95. Found while writing a test for the README's rates.
- **Cause:** the count was typed by hand, and four claims were added to the corpus later with nothing holding the page to it.
- **Rule:** Generated figures. `Quoted` in `tools/tests/test_validate.py` now holds it.
