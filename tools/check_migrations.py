"""Refuse a change that rewrites migration history (spec section 2, Migrations).

    python3 tools/check_migrations.py                    # names only
    python3 tools/check_migrations.py --base origin/main

Supabase applies every file in supabase/migrations once, in the order of the
timestamps that start their names, and never again: locally on `supabase db
reset`, in production through its GitHub integration when a change reaches
main. So, against BASE - the branch or commit a change goes onto:

  * a migration BASE already has may not be edited, renamed or deleted:
    production has run it, so a fix is a new migration;
  * a new migration must be named <YYYYMMDDHHMMSS>_<name>.sql, which is what
    `supabase migration new <name>` writes;
  * a new migration's timestamp must be later than every migration BASE has,
    or it would run out of order. The usual cause is a branch that main moved
    past while it was open.

The working tree is what is checked, uncommitted changes included, so the same
command works before a commit and in CI. Without --base, or with GitHub's
all-zero "before" commit on a branch's first push, only the names are checked.
Standard library only: it runs before anything is installed.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

FOLDER = "supabase/migrations"
NAME = re.compile(r"^(\d{14})_[a-z0-9_]+\.sql$")


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout


def _names_at(ref: str, root: Path) -> set[str]:
    listed = git("ls-tree", "-r", "--name-only", ref, "--", FOLDER, cwd=root)
    return {PurePosixPath(p).name for p in listed.splitlines() if p.endswith(".sql")}


def problems(base: str | None, root: Path) -> list[str]:
    """Every reason the migrations in root's working tree may not go onto base."""
    folder = root / FOLDER
    current = {p.name for p in folder.glob("*.sql")} if folder.is_dir() else set()
    found = [f"{FOLDER}/{name}: name it <YYYYMMDDHHMMSS>_<name>.sql, in lower case "
             "(supabase migration new <name> does)"
             for name in sorted(current) if not NAME.match(name)]
    if base is None:
        return found

    # What this change did to the migrations that existed where it branched off.
    fork = git("merge-base", base, "HEAD", cwd=root).strip()
    for line in git("diff", "--name-status", "--no-renames", fork, "--", FOLDER,
                    cwd=root).splitlines():
        status, path = line.split("\t", 1)
        if status == "A":
            continue
        what = {"M": "edited", "D": "deleted or renamed"}.get(status[0], "changed")
        found.append(f"{path}: {what}. Migrations on {base} have run in production and are "
                     "history; put the change in a new migration instead.")

    # New migrations must sort after everything base has, including what base
    # gained after this change branched off.
    on_base = _names_at(base, root)
    newest = max((n[:14] for n in on_base if NAME.match(n)), default="")
    for name in sorted(current - on_base):
        if NAME.match(name) and name[:14] <= newest:
            found.append(f"{FOLDER}/{name}: its timestamp is not later than {newest}, the newest "
                         f"migration on {base}, so it would run out of order. Make a new one with "
                         "supabase migration new <name> and move the SQL into it.")
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="check_migrations",
                                 description="Refuse a change that rewrites migration history.")
    ap.add_argument("--base", default="",
                    help="the branch or commit this change goes onto, e.g. origin/main")
    ap.add_argument("--root", default=".", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = Path(args.root)
    base = args.base.strip() or None
    if base and re.fullmatch(r"0+", base):
        base = None
    if base:
        try:
            git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}", cwd=root)
        except subprocess.CalledProcessError:
            print(f"check_migrations: {base} is not a commit in this checkout. Fetch it first "
                  "(in CI: actions/checkout with fetch-depth: 0).", file=sys.stderr)
            return 2
    found = problems(base, root)
    for problem in found:
        print(problem, file=sys.stderr)
    if found:
        return 1
    print(f"migrations: fine ({'checked against ' + base if base else 'names only'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
