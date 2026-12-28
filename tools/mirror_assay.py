"""Copies the assay, tools/assay, and the rest of this tool, its package in tools/, into a clone of Pyrite, which keeps
a mirror of each.

This repository is where both are kept and changed. Pyrite carries a copy of each, so it can use them without a second
install, and this is the only way those copies should change. technosig carries a copy of each too, which a script of its
own makes: this one knows only Pyrite. For each package it replaces every file in the clone's
copy with this one's and writes mirror.txt beside them: the package's version and a digest of its files, and for this
tool's package the digest of the assay it was mirrored with. A test in Pyrite recomputes each digest, so an edit made to
a copy there fails until it's carried here and mirrored back.

    python tools/mirror_assay.py PATH/TO/PYRITE           mirror both packages into that clone
    python tools/mirror_assay.py PATH/TO/PYRITE --check   only say whether the clone's copies match these

Only the files git keeps here are copied, so nothing it ignores, such as a database or a .env left in a package's
folder, can reach Pyrite. It won't mirror changes not yet committed here, so every copy in Pyrite is one this repository can name, and it won't
overwrite a copy that was edited in Pyrite, which would lose that edit. Either refusal stops both packages, so the two
copies always come from one commit. `--force` mirrors anyway.

The script keeps the name it had when it mirrored only the assay, which is what the notes that mention it say.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from drillcore import identity

ROOT = Path(__file__).resolve().parents[1]
STAMP = "mirror.txt"
VERSION = re.compile(r'^__version__ = "([^"]+)"$', re.M)


@dataclass(frozen=True)
class Package:
    name: str               # its folder under tools/, here and in Pyrite
    what: str               # what its stamp says it is
    needs: str | None = None    # another package it imports, whose digest its stamp records

    @property
    def source(self) -> Path:
        return ROOT / "tools" / self.name

    def header(self) -> str:
        said = (f"# tools/{self.name} is a mirror of {self.what}, which is kept and changed upstream and copied here whole "
                "by a script there.\n# A test checks that the files still match the digest below, so an edit made here "
                "fails: carry it upstream instead.\n")
        if self.needs:
            said += f"# It was mirrored with the tools/{self.needs} beside it, whose digest is on the {self.needs} line.\n"
        return said


PACKAGES = (Package("assay", "the assay"), Package(identity.SLUG, f"{identity.NAME}'s own package", needs="assay"))


def inside(folder: Path, path: Path) -> str:
    """A file's place in its package, with / between folders on every system."""
    return path.relative_to(folder).as_posix()


def kept(folder: Path) -> list[Path] | None:
    """The files git keeps in a folder of this checkout, or would keep once added: never one it ignores, such as a
    database or a .env left beside the modules. None when git can't say, as outside a checkout."""
    try:
        done = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                               "--", inside(ROOT, folder)], capture_output=True, check=False, stdin=subprocess.DEVNULL)
    except OSError:
        return None
    if done.returncode:
        return None
    return [ROOT / name for name in done.stdout.decode("utf-8", "surrogateescape").split("\0") if name]


def files(folder: Path) -> list[Path]:
    """The package's files, in folders too, in order of their place in it. Caches and the stamp aren't part of it.
    For a package here, only what git keeps or would keep: a file it ignores is never mirrored into Pyrite, which is
    public, nor counted in the digest. A clone's copy is read whole, so a file added there shows as an edit."""
    source = folder.resolve() in {package.source.resolve() for package in PACKAGES}
    listed = kept(folder) if source else None
    candidates = folder.rglob("*") if listed is None else listed
    found = [path for path in candidates if path.is_file() and "__pycache__" not in path.relative_to(folder).parts
             and path.suffix != ".pyc" and inside(folder, path) != STAMP]
    return sorted(found, key=lambda path: inside(folder, path))


def digest(folder: Path) -> str:
    """One hash over every file's place and text. Line endings are read as \\n, so a checkout that writes \\r\\n on
    Windows gets the same digest as one on Linux. A package with no folders, as the assay is, hashes each module by
    its name, which is what Pyrite's older test for the assay recomputes."""
    whole = hashlib.sha256()
    for path in files(folder):
        whole.update(inside(folder, path).encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return whole.hexdigest()


def version(folder: Path) -> str:
    found = VERSION.search((folder / "__init__.py").read_text(encoding="utf-8"))
    if not found:
        raise SystemExit(f"{folder / '__init__.py'} doesn't set __version__.")
    return found.group(1)


def stamp(package: Package) -> str:
    said = f"{package.header()}version {version(package.source)}\nsha256 {digest(package.source)}\n"
    if package.needs:
        said += f"{package.needs} {digest(ROOT / 'tools' / package.needs)}\n"
    return said


def recorded(folder: Path) -> str | None:
    """The digest the clone's mirror.txt records, or None when it has none."""
    path = folder / STAMP
    if not path.is_file():
        return None
    found = re.search(r"^sha256 ([0-9a-f]{64})$", path.read_text(encoding="utf-8"), re.M)
    return found.group(1) if found else None


def as_stamped(package: Package, folder: Path) -> bool:
    """Whether the clone's mirror.txt is the one this package would get now, line for line. A package's own files may be the
    same while the assay its stamp names isn't."""
    path = folder / STAMP
    return path.is_file() and path.read_text(encoding="utf-8") == stamp(package)


def uncommitted() -> list[str]:
    """Changes to the mirrored packages here that aren't committed, as git status lists them."""
    done = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *(f"tools/{p.name}" for p in PACKAGES)],
                          capture_output=True, text=True, check=True)
    return [line for line in done.stdout.splitlines() if not line.endswith("__pycache__/")]


def mirror(package: Package, target: Path) -> None:
    """Make the clone's copy this package, file for file, and stamp it. A folder left empty is taken away."""
    target.mkdir(exist_ok=True)
    wanted = {inside(package.source, path) for path in files(package.source)}
    for path in files(target):
        if inside(target, path) not in wanted:
            path.unlink()
    for folder in sorted((path for path in target.rglob("*") if path.is_dir()), key=lambda path: -len(path.parts)):
        if not any(folder.iterdir()):
            folder.rmdir()
    for path in files(package.source):
        copy = target / inside(package.source, path)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(path.read_bytes())
    (target / STAMP).write_text(stamp(package), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mirror tools/assay and this tool's package into a clone of Pyrite.")
    parser.add_argument("pyrite", type=Path, help="the Pyrite clone or worktree to copy the packages into")
    parser.add_argument("--check", action="store_true", help="only say whether the clone's copies match these")
    parser.add_argument("--force", action="store_true", help="mirror uncommitted changes, or over an edited copy")
    args = parser.parse_args(argv)
    clone = args.pyrite.resolve()
    if not (clone / "tools" / "pyrite").is_dir():
        print(f"{clone} isn't a clone of Pyrite: it has no tools/pyrite.", file=sys.stderr)
        return 2
    states = []
    for package in PACKAGES:
        target = clone / "tools" / package.name
        ours, theirs = digest(package.source), digest(target) if target.is_dir() else None
        states.append((package, target, theirs == ours and as_stamped(package, target), theirs, recorded(target)))
    if args.check:
        differ = False
        for package, _target, matches, _theirs, _stamped in states:
            if matches:
                print(f"Pyrite's tools/{package.name} matches this one, version {version(package.source)}.")
            else:
                differ = True
                print(f"Pyrite's tools/{package.name} differs from this one.", file=sys.stderr)
        if differ:
            print(f"Run `python tools/mirror_assay.py {args.pyrite}`.", file=sys.stderr)
        return 1 if differ else 0
    if not args.force:
        if changes := uncommitted():
            print("The packages have changes not committed here, so the mirror couldn't name what it copied:\n  "
                  + "\n  ".join(changes) + "\nCommit them first, or pass --force.", file=sys.stderr)
            return 1
        problems = []
        # Each copy is named by its place in the clone, as git names it there, so a message reads the same anywhere.
        for package, _target, _matches, theirs, stamped in states:
            if theirs is not None and stamped is None:
                problems.append(f"Pyrite's tools/{package.name} has never been mirrored, so nothing says whether it was "
                                f"changed in Pyrite. Compare it with tools/{package.name} here, then pass --force to "
                                "mirror over it.")
            elif theirs is not None and theirs != stamped:
                problems.append(f"tools/{package.name} was changed in Pyrite since it was last mirrored. Carry that "
                                f"change into tools/{package.name} here first, or pass --force to overwrite it.")
        if problems:
            print("\n".join(problems) + "\nNothing was mirrored.", file=sys.stderr)
            return 1
    copied = False
    for package, target, matches, _theirs, _stamped in states:
        if matches:
            print(f"Pyrite's tools/{package.name} already matches this one, version {version(package.source)}.")
            continue
        mirror(package, target)
        copied = True
        print(f"Mirrored tools/{package.name}, version {version(package.source)}, into {target}.")
    if copied:
        print("In that clone: run its tests, add a changelog.d note if a verdict could change, and commit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
