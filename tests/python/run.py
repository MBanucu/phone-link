"""Run every Python suite module in its own process, several modules at once.

``python3 -m unittest discover -s tests/python -t .`` imports all modules into
one process and runs them serially.  The interpreter-per-case cost belongs to
the harness (#153): each case runs the command under test as a fresh process so
the sandbox stays hermetic.  What this runner removes is the serial wait
*between* modules.  Every module builds its own
:class:`~phone_link_tests.harness.Sandbox` under its own ``mkdtemp`` and writes
nothing outside it, so the modules are independent: nothing under the
repository is written, the one fake adb-forward socket asks for port 0, and no
test mutates the environment it inherited.  This runs the same ``unittest``
modules, with the same assertions, in parallel processes, and prints their
output in discovery order.

    python3 tests/python/run.py             # one worker per CPU
    python3 tests/python/run.py --jobs 8    # a fixed number
    python3 tests/python/run.py --jobs 1    # the old serial order
    python3 tests/python/run.py 'test_proxy_*'  # a selection, like tests/run
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUITE_DIR = ROOT / "tests" / "python"

# unittest's own summary, singular for one case: "Ran 12 tests in 3.4s".
RAN = re.compile(r"^Ran (\d+) tests? in ")


@dataclass(frozen=True)
class Done:
    """One finished module: its process, output and wall time."""

    module: str
    code: int
    output: str
    seconds: float


def cpu_count() -> int:
    """The CPUs this process may use, not every CPU on the host."""
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # pragma: no cover - only non-Linux
        return os.cpu_count() or 1


def discoverable(path: Path) -> bool:
    """The files ``unittest discover`` would import: packages all the way up."""
    for parent in path.parents:
        if parent == SUITE_DIR:
            return True
        if not (parent / "__init__.py").is_file():
            return False
    return False


def modules() -> list[str]:
    """The dotted module names under tests/python, in discovery order."""
    found: list[str] = []
    for path in sorted(SUITE_DIR.rglob("test*.py")):
        if path.is_file() and discoverable(path):
            found.append(".".join(path.relative_to(ROOT).with_suffix("").parts))
    return found


def run(module: str) -> Done:
    """Run one module with the same verbosity the discovery used."""
    started = time.monotonic()
    proc = subprocess.run(
        [sys.executable or "python3", "-m", "unittest", "-v", module],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return Done(
        module,
        proc.returncode,
        proc.stdout + proc.stderr,
        time.monotonic() - started,
    )


def reported_tests(output: str) -> int:
    """The case count from unittest's own ``Ran N tests`` summary."""
    for line in reversed(output.splitlines()):
        match = RAN.match(line)
        if match:
            return int(match.group(1))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--jobs",
        type=int,
        default=int(os.environ.get("PHONE_TEST_JOBS", "0")),
        help="modules in flight; 0 or less means one per CPU (default: 0)",
    )
    parser.add_argument(
        "patterns",
        nargs="*",
        metavar="PATTERN",
        help="shell globs matched against the module name (default: every one)",
    )
    args = parser.parse_args(argv)

    found = modules()
    if args.patterns:
        found = [
            module
            for module in found
            if any(
                fnmatch.fnmatch(module, pattern)
                or fnmatch.fnmatch(module.rsplit(".", 1)[-1], pattern)
                for pattern in args.patterns
            )
        ]
    if not found:
        print(f"no test modules under {SUITE_DIR} match", file=sys.stderr)
        return 1
    cpus = cpu_count()
    jobs = max(1, min(args.jobs if args.jobs > 0 else cpus, len(found)))

    started = time.monotonic()
    done: dict[str, Done] = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(run, module) for module in found]
        for future in as_completed(futures):
            result = future.result()
            done[result.module] = result
            status = "ok" if result.code == 0 else "FAIL"
            print(
                f"--- {result.module}: {status} in {result.seconds:.1f} s",
                file=sys.stderr,
                flush=True,
            )

    failures: list[Done] = []
    for module in found:
        result = done[module]
        print(f"==> {module}")
        print(result.output.rstrip("\n"))
        if result.code != 0:
            failures.append(result)

    elapsed = time.monotonic() - started
    total = sum(reported_tests(result.output) for result in done.values())
    print(
        f"\n{len(found)} modules, {total} tests in {elapsed:.1f} s "
        f"with {jobs} of {cpus} CPUs"
    )
    if failures:
        print(f"FAILED ({len(failures)} modules):", file=sys.stderr)
        for result in failures:
            print(f"  {result.module} (exit {result.code})", file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
