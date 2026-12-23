"""Reads ``mutations.toml`` and finds the line each mutation belongs to."""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SetupError(RuntimeError):
    """The setup is wrong. No result is better than a wrong one."""


@dataclass(frozen=True)
class Mutation:
    group: str
    file: str
    old: str
    new: str
    why: str
    after: str | None = None

    @property
    def id(self) -> str:
        """Stable across moved lines: built from the content, never from a line number."""
        parts = "\0".join((self.file, self.after or "", self.old.strip(), self.new.strip()))
        return hashlib.sha256(parts.encode("utf-8")).hexdigest()[:10]


@dataclass(frozen=True)
class Config:
    groups: dict[str, tuple[str, ...]]
    mutations: tuple[Mutation, ...]
    allowed_survivors: frozenset[str]
    python_path: tuple[str, ...]
    modules: tuple[str, ...]


def _strings(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SetupError(f"{where} must be a list of strings.")
    return tuple(value)


def _mutation(entry: dict[str, Any], number: int) -> Mutation:
    known = {"group", "file", "old", "new", "why", "after"}
    missing = known - {"after"} - entry.keys()
    unknown = entry.keys() - known
    if missing or unknown:
        raise SetupError(f"Mutation {number}: missing {sorted(missing)}, unknown {sorted(unknown)}.")
    if not all(isinstance(value, str) for value in entry.values()):
        raise SetupError(f"Mutation {number}: every value must be a string.")
    mutation = Mutation(**entry)
    if mutation.old.strip() == mutation.new.strip():
        raise SetupError(f"Mutation {number}: old and new are the same.")
    return mutation


def load(path: Path) -> Config:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SetupError(f"{path.name} not found.") from error
    except tomllib.TOMLDecodeError as error:
        raise SetupError(f"{path.name} is not valid TOML: {error}") from error

    groups = {
        name: _strings(group.get("tests"), f"groups.{name}.tests")
        for name, group in data.get("groups", {}).items()
    }
    mutations = tuple(_mutation(entry, i) for i, entry in enumerate(data.get("mutations", []), 1))
    if not mutations:
        raise SetupError(f"{path.name} lists no mutations.")
    for mutation in mutations:
        if not groups.get(mutation.group):
            raise SetupError(f"Group {mutation.group!r} has no tests.")

    ids = [mutation.id for mutation in mutations]
    if len(set(ids)) != len(ids):
        raise SetupError("Two mutations are identical.")
    allowed = frozenset(_strings(data.get("allowed_survivors", []), "allowed_survivors"))
    if stale := sorted(allowed - set(ids)):
        raise SetupError(f"allowed_survivors names unknown mutations: {', '.join(stale)}.")

    return Config(
        groups=groups,
        mutations=mutations,
        allowed_survivors=allowed,
        python_path=_strings(data.get("python_path", ["."]), "python_path"),
        modules=_strings(data.get("modules", []), "modules"),
    )


def find_line(mutation: Mutation, lines: list[str]) -> int:
    """Index of the line to mutate. It must be unambiguous, otherwise nothing is measured."""
    start = 0
    if mutation.after is not None:
        starts = [i for i, line in enumerate(lines) if line.strip() == mutation.after.strip()]
        if len(starts) != 1:
            raise SetupError(f"{mutation.file}: 'after' matches {len(starts)} lines, expected 1.")
        start = starts[0] + 1
    hits = [i for i in range(start, len(lines)) if lines[i].strip() == mutation.old.strip()]
    if not hits:
        raise SetupError(f"{mutation.file}: line not found: {mutation.old.strip()!r}")
    if len(hits) > 1 and mutation.after is None:
        raise SetupError(
            f"{mutation.file}: line occurs {len(hits)} times: {mutation.old.strip()!r}. "
            "Set 'after' to a unique line above it."
        )
    return hits[0]


def mutate(mutation: Mutation, source: str) -> str:
    """The source with exactly one line replaced; indentation and line ending stay."""
    lines = source.splitlines(keepends=True)
    index = find_line(mutation, lines)
    line = lines[index]
    indent = line[: len(line) - len(line.lstrip())]
    ending = line[len(line.rstrip("\r\n")) :]
    lines[index] = indent + mutation.new.strip() + ending
    return "".join(lines)
