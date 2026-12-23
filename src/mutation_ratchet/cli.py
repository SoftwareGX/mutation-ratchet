"""Command line: exit code 0 holds, 1 is a new blind spot, 2 is a broken setup."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import SetupError, load
from .engine import CAUGHT, SURVIVED, TIMEOUT, UNCLEAR, run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mutation-ratchet", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("mutations.toml"))
    parser.add_argument("--group", help="run only this group")
    parser.add_argument("--parallel", type=int, default=1, metavar="N", help="number of project copies")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    try:
        if args.parallel < 1:
            raise SetupError("--parallel must be at least 1.")
        path = args.config.resolve()
        config = load(path)
        chosen = tuple(m for m in config.mutations if args.group in (None, m.group))
        if not chosen:
            raise SetupError(f"No mutation in group {args.group!r}.")
        verdicts = run(path.parent, config, chosen, args.parallel, lambda line: print(line, flush=True))
    except SetupError as error:
        print(f"Setup error: {error}", file=sys.stderr)
        return 2

    unclear = [v.mutation for v in verdicts if v.outcome == UNCLEAR]
    survivors = {v.mutation.id: v.mutation for v in verdicts if v.outcome == SURVIVED}
    caught = {v.mutation.id for v in verdicts if v.outcome in (CAUGHT, TIMEOUT)}
    print(f"\n{len(caught)} of {len(verdicts)} caught", flush=True)

    if closed := sorted(config.allowed_survivors & caught):
        print("Now caught, remove from allowed_survivors: " + ", ".join(closed))
    if unclear:
        for mutation in unclear:
            print(f"Unclear, pytest neither passed nor failed: {mutation.id} {mutation.file}", file=sys.stderr)
        return 2
    if new := sorted(survivors.keys() - config.allowed_survivors):
        print("New blind spots, no test notices these changes:", file=sys.stderr)
        for key in new:
            print(f"  {key}  {survivors[key].file}  {survivors[key].why}", file=sys.stderr)
        return 1
    print("Ratchet holds: no new blind spot.")
    return 0
