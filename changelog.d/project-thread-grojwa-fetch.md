### Fixed

- **`fetch` no longer counts an earlier failure as had.** A second run said "already had 2" for two addresses that had only failed. It now says `already had 0; 2 failed earlier (--retry-failed tries them again)`, and an address whose text was gathered by hand still counts as had. An answer with nothing in it, which failed as it was fetched, is now one of those failures, and `--retry-failed` tries it again. When no source has been had at all, a line on stderr points to `import-text` for a site that refuses (#19).
