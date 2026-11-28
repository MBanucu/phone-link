"""The small shell vocabulary the scripts share: log, die, have and capture.

`capture` is the read-only counterpart of `runner.stream`: no output to the
terminal, no exception on a missing binary or a non-zero status, because every
caller reports its own verdict. That is what the bash scripts got from
`2>/dev/null` plus `|| true`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Iterator, NoReturn, Sequence

from . import adb

# A command that hangs must not hang the caller: the bash originals wrapped
# every slow probe in `timeout`.
DEFAULT_TIMEOUT = 120.0


def _prepare(argv: Sequence[str]) -> list[str]:
    """Resolve the adb target, turning an ambiguous phone into a clear error."""
    try:
        return adb.prepare(argv)
    except adb.SerialError as exc:
        die(str(exc))


def _attempts(argv: Sequence[str]) -> Iterator[list[str]]:
    """The argv to run, then — after an adb failure — the recovered one.

    A phone that rebooted between two calls leaves its network serial behind;
    rather than repeat the rediscovery in every command, the adb fallback sits
    here, where all of them already pass through. Other commands are yielded
    once, unchanged.
    """
    argv = _prepare(argv)
    yield argv
    recovered = adb.retry(argv)
    if recovered is not None:
        yield recovered


def log(message: str) -> None:
    """Write one report line to stderr, as the live harness's `log` does."""
    print(message, file=sys.stderr)


def die(message: str) -> NoReturn:
    log(f"error: {message}")
    raise SystemExit(1)


def have(name: str) -> bool:
    return shutil.which(name) is not None


def run_text(
    argv: Sequence[str], *, timeout: float = DEFAULT_TIMEOUT
) -> tuple[int, str]:
    """Run a command and return (exit status, stdout) without trailing \\n."""
    status_code, output = 127, ""
    for attempt in _attempts(argv):
        try:
            done = subprocess.run(
                list(attempt),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return 127, ""
        status_code, output = done.returncode, done.stdout.rstrip("\n")
        if status_code == 0:
            break
    return status_code, output


def capture(
    argv: Sequence[str],
    *,
    timeout: float = DEFAULT_TIMEOUT,
    stdin: str | None = None,
) -> str:
    """Run a command and return its stdout, without its trailing newline.

    A missing binary, a timeout or a non-zero exit yields "" rather than an
    error: the callers treat an empty answer as "did not report", exactly like
    `$(cmd 2>/dev/null || true)`.

    ``stdin`` writes that text to the child's standard input instead of
    ``/dev/null``; curl's ``--config -`` reads its credential that way.
    """
    output = ""
    for attempt in _attempts(argv):
        try:
            if stdin is None:
                done = subprocess.run(
                    list(attempt),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            else:
                done = subprocess.run(
                    list(attempt),
                    input=stdin,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        output = done.stdout.rstrip("\n")
        if done.returncode == 0:
            break
    return output


def run(argv: Sequence[str], *, timeout: float | None = None) -> int:
    """Run a command with the caller's stdout and stderr, returning its status."""
    # No retry here: this one writes straight to the terminal, and repeating
    # a noisy command would print its failure twice for a recovery the caller
    # may not want. The transport is still resolved before it runs.
    try:
        return subprocess.run(_prepare(argv), timeout=timeout, check=False).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 127


def run_both(
    argv: Sequence[str], *, timeout: float = DEFAULT_TIMEOUT
) -> tuple[int, str]:
    """Run a command and return (status, stdout and stderr together).

    Unlike `run_text` there is no retry and nothing is dropped: the caller needs
    the failing command's own words, and repeating a command that takes a
    decision (an install) to see them twice is not a kindness.
    """
    try:
        done = subprocess.run(
            _prepare(argv),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return done.returncode, done.stdout.rstrip("\n")


def must(argv: Sequence[str], *, timeout: float | None = None) -> None:
    """Run a command that has to succeed, as `set -e` enforced in bash."""
    code = run(argv, timeout=timeout)
    if code != 0:
        raise SystemExit(code)


def status(argv: Sequence[str], *, timeout: float = DEFAULT_TIMEOUT) -> int:
    """Run a command and return its exit status, 127 when it cannot start."""
    code = 127
    for attempt in _attempts(argv):
        try:
            done = subprocess.run(
                list(attempt),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return 127
        code = done.returncode
        if code == 0:
            break
    return code
