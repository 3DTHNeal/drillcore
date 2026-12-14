"""A reference entry held to the source at its address: does the entry describe what's there?

A reference list written with an assistant's help can name a work that doesn't exist, or put a real address under
the wrong title, authors or year. When the address's text is stored, each part the entry gives is looked for in it:

- the title, the text in single asterisks or quotation marks (as `references.read_entry` reads it), as a run of words
  in the source, read in one case, with accents, punctuation, dashes and line-break hyphens evened out. Found as
  written, it passes. With at least half its words somewhere in the source, it's a warning: a subtitle dropped or words
  reordered. With fewer, it fails, since the entry may name another work, or one that doesn't exist.
- each author's surname, as a whole word. A person is written "Surname, Given" first, and the other authors' surnames
  are the last word of each name after it: "Roe, Jane, Al Poe, and Bo Coe" holds Roe, Poe and Coe. An author with no
  comma, "Northbridge Robotics", is an organisation, held whole as a run of words. Given names and initials aren't
  held, since a source may abbreviate them. A surname missing is a warning.
- the year, its four digits as a word. "n.d." holds none. A year missing is a warning: a page may not print its date.

Nothing is fetched: this reads the stored copies. The source is data, read and compared, never followed.
"""
import re
from dataclasses import dataclass

from assay import text as assay_text

PASS, WARN, FAIL = "pass", "warn", "fail"
# Of a title's words, the share that must stand somewhere in the source for a title not found as written to be a
# warning rather than a failure.
SOME_WORDS = 0.5
WORD = re.compile(r"[^\W_]+")
# A word broken across a line by a hyphen, "Ware-\nhouse", read whole.
BROKEN = re.compile(r"(?<=[^\W\d_])-[ \t]*\r?\n[ \t]*(?=[^\W\d_])")
YEAR = re.compile(r"^((?:1[5-9]|20)\d{2})[a-z]?$")
# What follows a surname's comma in a company's name: "Acme, Inc." names no person.
SUFFIXES = frozenset({"inc", "ltd", "llc", "plc", "co", "corp", "lp", "llp", "sa", "ag", "nv", "se", "gmbh", "limited"})
CONNECTORS = re.compile(r"^(?:and|&)\s+", re.I)


@dataclass(frozen=True)
class Finding:
    """One part of an entry the source doesn't bear out."""
    verdict: str    # WARN or FAIL
    part: str       # title, author or year
    item: str       # the part, as the entry writes it
    detail: str


def words(text: str) -> list[str]:
    """A text's words as they're compared: in one case, accents and look-alike letters folded, line-break hyphens
    joined, everything but letters and digits a gap."""
    return WORD.findall(assay_text.matchable(BROKEN.sub("", text)).casefold())


def _run(needle: list[str], hay: str) -> bool:
    """Whether a run of words stands whole in a text whose words are joined by single spaces, padded with one."""
    return bool(needle) and f" {' '.join(needle)} " in hay


def surnames(author: str) -> list[str]:
    """The surnames an entry's author part names: "Surname, Given, Given Surname, and Given Surname", or "Roe, J., &
    Poe, A." An author with no comma is an organisation, and names none."""
    plain = re.sub(r"\([^)]*\)", " ", author).strip(" .")
    if "," not in plain:
        return []
    parts = [CONNECTORS.sub("", part.strip()) for part in re.split(r",|\s+(?:and|&)\s+", plain)]
    parts = [part for part in parts if part]
    if len(parts) < 2 or parts[1].strip(" .").casefold().replace(".", "") in SUFFIXES:
        return []
    found = [parts[0]]
    rest = parts[2:]
    # "Roe, J., & Poe, A.": surname then initials, pair by pair, when every given part is initials alone.
    if all(re.fullmatch(r"(?:[^\W\d_]\.?\s*){1,3}", part) for part in parts[1::2]) and len(parts) % 2 == 0:
        return [part for part in parts[0::2]]
    for part in rest:
        name = part.split()
        if name and not re.fullmatch(r"[^\W\d_]\.?", name[-1]):
            found.append(name[-1])
    return found


def judge(author: str, year: str, title: str, text: str) -> list[Finding]:
    """What of an entry's author, year and title the source's text doesn't bear out. A part the entry doesn't give,
    or gives as "", isn't judged."""
    hay = " " + " ".join(words(text)) + " "
    found: list[Finding] = []
    wanted = words(title)
    if wanted and not _run(wanted, hay):
        present = sum(f" {word} " in hay for word in dict.fromkeys(wanted))
        share = present / len(dict.fromkeys(wanted))
        if share >= SOME_WORDS:
            found.append(Finding(WARN, "title", title, f"the title isn't in the source as written, though {present} of its "
                                 f"{len(dict.fromkeys(wanted))} words are: check it against the source's own title"))
        else:
            found.append(Finding(FAIL, "title", title, "the title isn't in the source at this address: the entry may name "
                                 "another work, or one that doesn't exist"))
    named = surnames(author)
    if named:
        for surname in named:
            if not _run(words(surname), hay):
                found.append(Finding(WARN, "author", surname, f"{surname}, an author the entry names, isn't in the source"))
    elif author.strip(" ."):
        # A company's suffix is written many ways ("Ltd.", "Limited", none), so the name is held without it.
        organisation = words(re.sub(r"\([^)]*\)", " ", author))
        while len(organisation) > 1 and organisation[-1] in SUFFIXES:
            organisation.pop()
        if organisation and not _run(organisation, hay):
            found.append(Finding(WARN, "author", author.strip(" ."), "the author the entry names isn't in the source"))
    dated = YEAR.match(year.strip().rstrip("."))
    if dated and f" {dated.group(1)} " not in hay:
        found.append(Finding(WARN, "year", dated.group(1), f"the entry's year, {dated.group(1)}, isn't in the source"))
    return found
