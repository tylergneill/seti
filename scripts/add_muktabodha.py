#!/usr/bin/env python3
"""Add a row to the master for every Muktabodha e-text it doesn't have yet.

Muktabodha's catalogue is metadata.json in a checkout of
muktabodha-v2/muktalib-v2-data: one entry per item, keyed by catalogue
number (M00041, I00022, ...). Every item has an e-text in content/IAST/.
This script makes the basic rows mechanically, ready for `make match`; no
Pandit ID is guessed here.

Each new row gets:

- Collection: "Muktabodha". The older "Muktabodha KSTS" rows are renamed to
  it, so the collection is one (their other cells are left as they are).
- Text Name: the Uniform title, with its angle brackets removed but their
  words kept ("Spandakārikā <with> Vivṛti" -> "Spandakārikā with Vivṛti").
- Author Name: the Author names, then any Commentator not already among
  them. '<Unknown>' becomes '—' (no author); other bracketed words are kept
  without their brackets, except '<attributed to>', which is dropped, and
  '<alias> X', whose X goes to Alternative Author Names. Commentator is a
  flawed field (it should eventually be phased out), but what it holds is
  mostly author information, so it's used.
- Author ID: one '...' per author name ('—' for a '—' name). An item that
  names no one (no Author, no Commentator) is taken to be anonymous: its
  Author Name and Author ID are both '—'. A reader who finds an author in
  a colophon can still say so; no slot is kept open in case one does.
- Work ID: one '...' per work the item is known to hold. A title that joins
  works ('<with>', '<with commentary>', '<and>', '<commentary on>', ...)
  or an item with a Commentator holds two; a comma-separated title of
  several works holds as many as it lists (at least as many as its authors).
  Otherwise one.
- File Size (kb): file_size.
- Links: 1 the v2 site (muktabodha-digital-library.org/texts/IAST/<number>),
  2 the e-text file on GitHub, 3 the old muktalib7 text, when there is one.
  The same scheme as the KSTS rows.

New rows go straight after the last Muktabodha row, in catalogue order.
Items already in the master (by the catalogue number in Link 1) are
skipped, so the script can be run again after the catalogue grows. On a
rerun, a Muktabodha row whose Author Name is still empty and whose Author
ID is still a single '...' is set to '—' in both, as a new row would be.

    python3 scripts/add_muktabodha.py ~/muktalib-v2-data --dry-run
    python3 scripts/add_muktabodha.py ~/muktalib-v2-data
"""

import argparse
import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote

from common import AUTHOR_ID, NO_AUTHOR, OPEN, WORK_ID, Master, norm

COLLECTION = "Muktabodha"
OLD_COLLECTION = "Muktabodha KSTS"
SITE = "https://muktabodha-digital-library.org/texts/IAST/{}"
GITHUB = "https://github.com/muktabodha-v2/muktalib-v2-data/blob/main/content/IAST/{}"

BRACKETS = re.compile(r"<([^<>]*)>")
# Bracketed words in a title that mean a second work is in the file.
JOINS = re.compile(r"\b(with|and|commentary)\b", re.I)


def plain(text):
    """Angle brackets removed, their words kept, spacing tidied. Stray
    brackets (the catalogue has a few unbalanced ones) go too."""
    text = BRACKETS.sub(r"\1", text).replace("<", "").replace(">", "")
    return " ".join(text.split())


def person(name):
    """One catalogue person name as SETI's Author Name has it, and any
    alternative name: (name, alternative or '')."""
    name = name.strip()
    if name == "<Unknown>":
        return NO_AUTHOR, ""
    name = name.replace("<attributed to>", "")
    if "<alias>" in name:
        main, alt = name.split("<alias>", 1)
        return plain(main), plain(alt)
    return plain(name), ""


def loose(name):
    """norm(), with diacritics dropped too: only for telling whether two
    catalogue spellings of a name are the same person, never for matching."""
    return "".join(c for c in unicodedata.normalize("NFD", norm(name)) if not unicodedata.combining(c))


def same_person(a, b):
    """Whether two spellings are likely the same name, for not listing a
    commentator who is already an author ('Kṣemarāya' / 'Kṣemarāja',
    'Lakṣmirāma' / 'Rājānaka Lakṣmīrāma', 'Rāmakaṇṭha' / 'Rāmakaṇṭha II')."""
    na, nb = loose(a), loose(b)
    if not na or not nb:
        return False
    return na in nb or nb in na or SequenceMatcher(None, na, nb).ratio() >= 0.85


def authors(item):
    """(names, alternative names) for an item, in order: Author, then Commentator."""
    names, alts = [], []
    for field in ("Author", "Commentator"):
        for raw in (item.get(field) or "").split(","):
            if not raw.strip() or raw.strip() == "--":
                continue
            name, alt = person(raw)
            if field == "Commentator" and any(same_person(name, n) for n in names):
                continue
            names.append(name)
            if alt:
                alts.append(alt)
    return names, alts


def work_count(item, n_authors):
    """How many works the item is known to hold (see the module docstring)."""
    title = item["Uniform title"]
    listed = [t for t in title.split(",") if t.strip()]
    if len(listed) > 1:
        return max(len(listed) - ("etc" in listed[-1]), n_authors)
    joined = any(JOINS.search(b) for b in BRACKETS.findall(title))
    has_commentator = (item.get("Commentator") or "").strip() not in ("", "--")
    return 2 if joined or has_commentator else 1


def row_for(number, item, header):
    names, alts = authors(item)
    names = names or [NO_AUTHOR]  # the catalogue names no one: anonymous
    author_ids = ", ".join(NO_AUTHOR if n == NO_AUTHOR else OPEN for n in names)
    size = item.get("file_size")
    cells = {
        "Collection": COLLECTION,
        "Text Name": plain(item["Uniform title"]),
        "Alternative Text Names": "",
        "Author Name": ", ".join(names),
        "Alternative Author Names": ", ".join(alts),
        "File Size (kb)": "" if size is None else f"{size:g}",
        "Link 1 (main)": SITE.format(number),
        "Link 2 (underlying)": GITHUB.format(quote(item["filename"])),
        "Link 3 (extract)": item.get("E-text IAST URL") or "",
        WORK_ID: ", ".join([OPEN] * work_count(item, len(names))),
        AUTHOR_ID: author_ids,
    }
    return [cells.get(c, "") for c in header]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("data", help="a checkout of muktabodha-v2/muktalib-v2-data")
    ap.add_argument("--dry-run", action="store_true", help="print what would change; write nothing")
    args = ap.parse_args()

    catalogue = json.loads(Path(args.data, "metadata.json").expanduser().read_text(encoding="utf-8"))
    master = Master()
    ours = [r for r in range(len(master.rows)) if master.get(r, "Collection") in (COLLECTION, OLD_COLLECTION)]
    have = {master.get(r, "Link 1 (main)").rstrip("/").rsplit("/", 1)[-1] for r in ours}

    renamed = 0
    for r in ours:
        if master.get(r, "Collection") == OLD_COLLECTION:
            master.set(r, "Collection", COLLECTION)
            renamed += 1

    # Rows made before anonymous items got '—': the same rule, applied now.
    anonymous = 0
    for r in ours:
        if not master.get(r, "Author Name").strip() and master.get(r, AUTHOR_ID).strip() == OPEN:
            master.set(r, "Author Name", NO_AUTHOR)
            master.set(r, AUTHOR_ID, NO_AUTHOR)
            anonymous += 1

    new = [row_for(n, catalogue[n], master.header) for n in sorted(catalogue) if n not in have]
    at = (ours[-1] + 1) if ours else len(master.rows)
    master.rows[at:at] = new

    works = sum(row[master.col[WORK_ID]].count(OPEN) for row in new)
    multi = sum(row[master.col[WORK_ID]].count(OPEN) > 1 for row in new)
    print(f"{len(catalogue)} items in the catalogue, {len(have)} already in the master")
    print(f"renamed {renamed} '{OLD_COLLECTION}' rows to '{COLLECTION}'")
    print(f"{anonymous} rows that name no author set to '—' (Author Name and Author ID)")
    print(f"{len(new)} new rows from spreadsheet row {at + 2}: {works} work slots, {multi} rows with more than one")
    if args.dry_run:
        for row in new:
            print(" | ".join(row[master.col[c]] for c in ("Text Name", "Author Name", WORK_ID, AUTHOR_ID)))
        print("dry run: nothing written")
        return
    master.save()
    print(f"written to {master.path}")


if __name__ == "__main__":
    main()
