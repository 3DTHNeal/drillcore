### Fixed

- **`fetch` no longer counts an earlier failure as had.** A second run said "already had 2" for two addresses that had only failed. It now says `already had 0; 2 failed earlier (--retry-failed tries them again)`, and an address whose text was gathered by hand still counts as had. An answer with nothing in it, which failed as it was fetched, is now one of those failures, and `--retry-failed` tries it again. When no source has been had at all, a line on stderr points to `import-text` for a site that refuses (#19).
- **`check --strict | head` no longer ends in a traceback.** A reader that stops early, as `head` does, ends any command quietly with status 1 (#64).
- **`inventory` lists a 451 as refused**, as the fetch's own record does. Both read one list of the answers by which a site refuses a client (#64).
- **`mirror_assay.py` names Pyrite's copy by its place in the clone**, as `tools/assay`, with / on every system, when it refuses to mirror over an edit made there or over a copy never mirrored. It printed the clone's full path, with \ on Windows (#69).
