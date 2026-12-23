"""Runs the tests against mutated copies. The working tree itself is never written."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from queue import Queue

from .config import Config, Mutation, SetupError, mutate

CAUGHT, SURVIVED, TIMEOUT, UNCLEAR = "caught", "SURVIVED", "timeout", "UNCLEAR"


@dataclass(frozen=True)
class Verdict:
    mutation: Mutation
    outcome: str
    seconds: float


def tracked_files(root: Path) -> list[str]:
    """Everything git knows or would add, without ignored files."""
    run = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root, capture_output=True, check=False,
    )
    if run.returncode != 0:
        raise SetupError("git ls-files failed. The project must be a git repository.")
    names = run.stdout.decode("utf-8").split("\0")
    return sorted({name for name in names if name and (root / name).is_file()})


class Workspace:
    """One throwaway copy of the project."""

    def __init__(self, root: Path, config: Config) -> None:
        self.root = root
        self.config = config
        self.env = dict(os.environ)
        self.env["PYTHONPATH"] = os.pathsep.join(str(root / part) for part in config.python_path)
        # Cached bytecode is matched by time and size. A mutant of the same length written within
        # the same second would run the old code and wrongly count as a survivor.
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"

    def check_imports(self) -> None:
        """An editable install can redirect imports to the original tree. Then every mutant survives."""
        for module in self.config.modules:
            run = subprocess.run(
                [sys.executable, "-c", f"import {module}; print({module}.__file__)"],
                cwd=self.root, env=self.env, capture_output=True, text=True, check=False,
            )
            if run.returncode != 0:
                raise SetupError(f"Module {module} cannot be imported from the copy.")
            if not Path(run.stdout.strip()).resolve().is_relative_to(self.root.resolve()):
                raise SetupError(
                    f"Module {module} is loaded from outside the copy, probably by an editable "
                    "install. The mutants would never be tested."
                )

    def pytest(self, tests: tuple[str, ...], timeout: float | None = None) -> tuple[int | None, float]:
        """pytest's own exit code, or None after a timeout."""
        begin = time.perf_counter()
        try:
            code: int | None = subprocess.run(
                [sys.executable, "-m", "pytest", *tests, "-q", "--tb=no", "-p", "no:cacheprovider"],
                cwd=self.root, env=self.env, capture_output=True, timeout=timeout, check=False,
            ).returncode
        except subprocess.TimeoutExpired:
            code = None
        return code, time.perf_counter() - begin

    def judge(self, mutation: Mutation, timeout: float) -> Verdict:
        path = self.root / mutation.file
        original = path.read_bytes()
        path.write_bytes(mutate(mutation, original.decode("utf-8")).encode("utf-8"))
        try:
            code, seconds = self.pytest(self.config.groups[mutation.group], timeout)
        finally:
            path.write_bytes(original)
        outcome = {0: SURVIVED, 1: CAUGHT, None: TIMEOUT}.get(code, UNCLEAR)
        return Verdict(mutation, outcome, seconds)


@contextmanager
def workspaces(root: Path, config: Config, count: int) -> Iterator[list[Workspace]]:
    files = tracked_files(root)
    with tempfile.TemporaryDirectory(prefix="mutation-ratchet-") as folder:
        copies = []
        for number in range(count):
            target = Path(folder) / f"copy{number}"
            for name in files:
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / name, target / name)
            copies.append(Workspace(target, config))
        yield copies


def run(
    root: Path, config: Config, mutations: tuple[Mutation, ...], parallel: int,
    report: Callable[[str], None],
) -> list[Verdict]:
    """First the control runs, then one run per mutation. Verdicts keep the order of the file."""
    for mutation in mutations:
        path = root / mutation.file
        if not path.is_file():
            raise SetupError(f"{mutation.file} does not exist.")
        mutate(mutation, path.read_bytes().decode("utf-8"))

    with workspaces(root, config, parallel) as copies:
        free: Queue[Workspace] = Queue()
        for copy in copies:
            copy.check_imports()
            free.put(copy)

        def control(group: str) -> float:
            copy = free.get()
            try:
                code, seconds = copy.pytest(config.groups[group])
            finally:
                free.put(copy)
            if code != 0:
                raise SetupError(
                    f"Control run of group {group!r} is not green (exit code {code}). Tests that "
                    "already fail would report every mutant as caught."
                )
            report(f"control  {group}: green in {seconds:.1f} s")
            return seconds

        def one(mutation: Mutation, limit: float) -> Verdict:
            copy = free.get()
            try:
                verdict = copy.judge(mutation, limit)
            finally:
                free.put(copy)
            report(f"{verdict.outcome:<8} {mutation.id}  {mutation.file}  {verdict.seconds:.1f} s  {mutation.why}")
            return verdict

        pool = ThreadPoolExecutor(max_workers=parallel)
        try:
            groups = sorted({mutation.group for mutation in mutations})
            seconds = dict(zip(groups, pool.map(control, groups)))
            return list(pool.map(lambda m: one(m, 30 + 10 * seconds[m.group]), mutations))
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
