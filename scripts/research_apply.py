#!/usr/bin/env python3
"""Apply a research run: gather the sub-agents' proposals into the master.

Reads every batch's proposals.json for the run. Identifications at or
above the threshold are written into the master in place; the rest, and
every 'not in Pandit' finding, go to reports/<date>-research-notes.csv.
A run prepared with --scope all may replace IDs already in the master; a
run prepared with --scope open only fills '...' slots.

In a reading pass (research_prep.py --read), a sub-agent may also report
further works it found in a row's e-text ("Contained work" entries).
Confident ones are added to the row as new Work ID slots, with their
authors; the rest go to the notes.

A sub-agent may answer '—' (no author) for an author slot. On an open slot
whose Author Name is empty (the catalogue names no one), a confident '—'
fills it, and the name with it; it's counted on its own line, apart from
IDs filled. On a slot with an ID, or one the catalogue gives a name for, it
is only noted.

An ID a sub-agent gives that is not a Pandit work or person of the right
kind is never written. It is reported instead.

  research_apply.py --run 2026-10-09-open [--threshold 0.9] [--dry-run]
"""

import argparse
import json

from common import (AUTHOR_ID, CONTAINED, DEFAULT_THRESHOLD, NO_AUTHOR, OPEN, ROOT, WORK_ID, Master, Pandit, apply_proposals,
                    contained, note_row, print_summary, proposal, split_cell)

RESEARCH = ROOT / "tmp" / "research"


def author_name_at(master, r, position):
    """The row's Author Name in place `position` ('' when there is none)."""
    names, _ = split_cell(master.get(r, "Author Name"))
    return names[position].strip() if position < len(names) else ""


def read_contained(f, items, master, pandit, batch, problems, extra):
    """Check one "Contained work" entry; return it as a contained() finding,
    or None after recording why not.

    Only items of a reading pass may report contained works. A work the
    agent could not find in Pandit, or an ID that is not a Pandit work, is
    noted rather than applied; an author ID that is not a Pandit person is
    dropped, and the work kept."""
    try:
        r = int(f["row"])
        confidence = float(f.get("confidence") or 0)
        reasoning = str(f.get("reasoning", "")).strip()
        name = str(f.get("name") or "").strip()
    except (KeyError, TypeError, ValueError):
        problems.append(f"{batch}: unreadable entry {f!r}")
        return None
    if r not in items or not items[r].get("read"):
        problems.append(f"{batch}: contained work for a row that is not in a reading pass: {f!r}")
        return None
    if master.key(r) != items[r]["key"]:
        problems.append(f"{batch}: master row {master.sheet_row(r)} has changed since the run was prepared; skipped")
        return None
    position = len(split_cell(master.get(r, WORK_ID))[0])
    work_id = f.get("id")
    if work_id in (None, "", "null"):
        extra.append(note_row(master, r, WORK_ID, position,
                              f"contained work not found in Pandit: {name or '(unnamed)'}", reasoning))
        return None
    work_id = str(work_id).strip()
    if work_id not in pandit.works:
        extra.append(note_row(master, r, WORK_ID, position,
                              f"sub-agent gave {work_id} for contained work {name or '(unnamed)'}, which is not a Pandit work",
                              reasoning))
        return None
    author_id = f.get("author_id")
    author_id = None if author_id in (None, "", "null") else str(author_id).strip()
    if author_id and author_id not in pandit.persons:
        problems.append(f"{batch}: row {master.sheet_row(r)} contained work {work_id}: "
                        f"author {author_id} is not a Pandit person; work kept without it")
        author_id = None
    return contained(r, work_id, confidence, reasoning, name or pandit.name_of(work_id),
                     author_id, str(f.get("author_name") or "").strip())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--pandit", help="cleaned Pandit extract (default: data/pandit/, for the date in VERSION)")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    ap.add_argument("--dry-run", action="store_true", help="report what would change; write nothing")
    args = ap.parse_args()

    run_dir = RESEARCH / args.run
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    master = Master(meta["master"])
    pandit = Pandit(args.pandit)

    proposals, found_contained, extra, problems = [], [], [], []
    done = missing = 0
    for batch in sorted(run_dir.glob("batch-*")):
        items = {item["row"]: item for item in json.loads((batch / "items.json").read_text(encoding="utf-8"))}
        try:
            found = json.loads((batch / "proposals.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            missing += 1
            continue
        done += 1
        for f in found:
            if isinstance(f, dict) and f.get("field") == CONTAINED:
                entry = read_contained(f, items, master, pandit, batch.name, problems, extra)
                if entry:
                    found_contained.append(entry)
                continue
            try:
                r, field, position = int(f["row"]), f["field"], int(f["slot"]) - 1
                confidence = float(f.get("confidence") or 0)
                reasoning = str(f.get("reasoning", "")).strip()
            except (KeyError, TypeError, ValueError):
                problems.append(f"{batch.name}: unreadable entry {f!r}")
                continue
            if r not in items or field not in (WORK_ID, AUTHOR_ID):
                problems.append(f"{batch.name}: entry for a row or field it was not given: {f!r}")
                continue
            if master.key(r) != items[r]["key"]:
                problems.append(f"{batch.name}: master row {master.sheet_row(r)} has changed since the run was prepared; skipped")
                continue
            slots = items[r]["work_slots" if field == WORK_ID else "author_slots"]
            if not 0 <= position < len(slots) or slots[position] != "?":
                problems.append(f"{batch.name}: row {master.sheet_row(r)} {field} slot {position + 1} was not asked for")
                continue
            parts, _ = split_cell(master.get(r, field))
            current = parts[position].strip() if position < len(parts) else ""

            suggested = f.get("id")
            if suggested == NO_AUTHOR:
                # "No author": confirms a '—' slot; never written over an ID.
                if field != AUTHOR_ID:
                    problems.append(f"{batch.name}: row {master.sheet_row(r)} gave '{NO_AUTHOR}' for a work slot")
                elif current == NO_AUTHOR:
                    proposals.append(proposal(r, field, position, NO_AUTHOR, confidence, reasoning, "no author"))
                elif current == OPEN and author_name_at(master, r, position) in ("", NO_AUTHOR):
                    # An open slot the catalogue names no one for: a confident
                    # "no author" fills it with '—' (and its name in step).
                    proposals.append(proposal(r, field, position, NO_AUTHOR, confidence, reasoning, NO_AUTHOR))
                else:
                    extra.append(note_row(master, r, field, position, "sub-agent says no author", reasoning, current))
                continue
            if suggested in (None, "", "null"):
                extra.append(note_row(master, r, field, position, "not found in Pandit", reasoning, current))
                continue
            suggested = str(suggested).strip()
            known = pandit.works if field == WORK_ID else pandit.persons
            if suggested not in known:
                extra.append(note_row(master, r, field, position,
                                      f"sub-agent gave {suggested}, which is not a Pandit {'work' if field == WORK_ID else 'person'}",
                                      reasoning, current))
                continue
            proposals.append(proposal(r, field, position, suggested, confidence, reasoning, pandit.name_of(suggested)))

    print(f"run {args.run} ({meta['scope']}): {done} batches read" + (f", {missing} still pending" if missing else ""))
    counts, paths = apply_proposals(master, proposals, "research", args.threshold,
                                    overwrite=meta["scope"] == "all", dry_run=args.dry_run, extra_notes=extra, pandit=pandit,
                                    contained_works=found_contained)
    print_summary(counts, paths, args.threshold)
    not_found = sum(1 for e in extra if e["Status"].startswith(("not found in Pandit", "contained work not found")))
    no_author = sum(1 for e in extra if e["Status"].startswith("sub-agent says no author"))
    print(f"{not_found} slots reported as not in Pandit; {no_author} 'no author' answers on slots with an ID or a name; "
          f"{len(extra) - not_found - no_author} invalid IDs set aside")
    for line in problems:
        print("  problem:", line)
    if args.dry_run:
        print("dry run: nothing written")


if __name__ == "__main__":
    main()
