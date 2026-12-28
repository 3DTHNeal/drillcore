### 2026-12-28 Figures read in new forms blocked true lines

- **Symptom:** review of the forms "x8", "2/3" and "7-figure" found true lines newly blocked ("by 3/4 of an inch", "layer 2/3 of the network", "x8 GPUs", "available by 2/3") and evidence that gave the figure not holding it ("fell two thirds", "a 2M USD deal").
- **Cause:** a form was read as a figure unless a list of exceptions named its context, and the look-alikes tested were ones the lists already held.
- **Rule:** Phrase family, not phrase. A new form counts only where the words beside it say so, and a held-out set of lines, written after the code, measures it.

### 2026-12-28 A guard no test held

- **Symptom:** eight guards in the new readers could be taken out one at a time with the suite still green.
- **Cause:** the look-alikes in the test passed for another reason, such as having no word of change beside them.
- **Rule:** Proposed: a guard is kept only with a line that fails without it, shown by taking the guard out.

### 2026-12-28 A mirror's stamp left behind

- **Symptom:** `tools/mirror_assay.py --check` said both copies matched while the tool's stamp named an older assay.
- **Cause:** two readers of the stamp compared one of its lines, and not the one that names the other package.
- **Rule:** Say it once, decide it once.
