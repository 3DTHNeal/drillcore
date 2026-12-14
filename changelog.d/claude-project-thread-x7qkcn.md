### Changed

- **`tools/mirror_assay.py`** mirrors `tools/drillcore` into a Pyrite clone as well as `tools/assay`, folders and the review page's files included, each with its own `mirror.txt` stamp of version and digest; the one for `tools/drillcore` also records the digest of the assay it was mirrored with. `--check` reports on both, and an uncommitted change or an edit made in Pyrite to either copy stops both, so the two copies always come from one commit.
