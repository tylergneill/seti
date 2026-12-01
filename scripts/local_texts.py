"""Where a collection's e-texts sit in a local copy of its data.

SETI rows link to e-texts online. When a local copy of a collection's data
is at hand (research_prep.py --local-data DIR, or LOCAL_DATA_PATH in the
Makefile), the research sub-agents read each e-text from disk instead, which
is quicker and needs no network. Collections lay their data out differently,
so each one that supports this has a layout here: a function that takes a
row's links and the local copy's root folder, and returns the path of that
row's e-text, or None when the copy does not have it.

The master keeps its links; local paths only ever go into the research run
under tmp/.

To add a collection, write (or reuse) a layout and add it to LAYOUTS under
the collection's name exactly as the master's Collection column has it.
"""

import re
from pathlib import Path
from urllib.parse import unquote

GITHUB_BLOB = re.compile(r"^https://github\.com/([^/]+/[^/]+)/blob/(.+)$")


def github_blob(repo):
    """A layout for a collection whose rows link each e-text as a GitHub blob
    link into `repo` ('owner/name'), the local copy being a checkout of it.

    https://github.com/<repo>/blob/<ref>/<path> becomes <root>/<path>. The ref
    in a blob link may itself contain slashes (a branch named a/b), so each
    split of '<ref>/<path>' is tried, shortest ref first, and the first path
    that exists wins. The checkout decides which version is read, not the
    ref in the link."""
    repo = repo.lower()

    def find(links, root):
        for link in links:
            m = GITHUB_BLOB.match(link.strip())
            if not m or m.group(1).lower() != repo:
                continue
            parts = unquote(m.group(2)).split("/")
            for i in range(1, len(parts)):
                candidate = root.joinpath(*parts[i:])
                if candidate.is_file() and _inside(candidate, root):
                    return candidate
        return None

    return find


def _inside(path, root):
    """Whether `path` really lies under `root` (a link with '..' in it could
    otherwise point anywhere on the machine)."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


# The master's Collection name -> its layout. Muktabodha appears under both
# its current name and the one it is being renamed to.
LAYOUTS = {
    "Muktabodha KSTS": github_blob("muktabodha-v2/muktalib-v2-data"),
    "Muktabodha": github_blob("muktabodha-v2/muktalib-v2-data"),
}


def layout_for(collection):
    """The layout for `collection`; stops with a message when there is none,
    rather than guessing where its files are."""
    if collection not in LAYOUTS:
        known = ", ".join(sorted(LAYOUTS))
        raise SystemExit(f"no local layout for the collection {collection!r} yet "
                         f"(scripts/local_texts.py knows: {known})")
    return LAYOUTS[collection]


def local_root(folder):
    """The local copy's root folder as a Path, after checking it exists."""
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"--local-data: {root} is not a directory")
    return root
