"""The doctor's stream suite, ported from phone-doctor-stream.test.sh.

The check modules are stubbed in-process, so the event order is fixed and no
phone, network or root is involved. The cases keep the one-flushed-line-per-
event property and the ``--jobs`` pass-through.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from .harness import PYTHONPATH, Case, Run
from .test_doctor import ShellCase

CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_stream_01_order", 3),
    ShellCase("2", "test_stream_02_equals_json", 1),
    ShellCase("3", "test_stream_03_flushed", 1),
    ShellCase("4", "test_stream_04_jobs", 1),
)

SHELL_ASSERTIONS = 6

STUB = """\
import os
import sys
import time

from phone_doctor import cli
from phone_doctor.model import fail, ok, skip, warn
from phone_doctor.status import Section


class Module:
    def __init__(self, section, results, delay=0.0):
        self.SECTION = section
        self._results = results
        self._delay = delay

    def check(self, _ctx):
        if self._delay:
            time.sleep(self._delay)
        return list(self._results)


MODULES = [
    Module("[zeta]", [warn("z1", "zeta one", "first"), ok("z2", "zeta two", "second")]),
    Module("[alpha]", [fail("a1", "alpha one", "third"), skip("a2", "alpha two", "fourth")], 0.7),
]


def fake_collect(_ctx, *, jobs, modules=None, on_section=None, on_result=None):
    # The real engine is tested in test_doctor_parallel.py. Here the stub only
    # has to keep the contract: section, then its results, in order.
    target = os.environ.get("STUB_JOBS_FILE")
    if target:
        with open(target, "w") as handle:
            handle.write(str(jobs))
    sections = []
    for module in MODULES:
        if on_section is not None:
            on_section(module.SECTION)
        results = tuple(module.check(_ctx))
        sections.append(Section(module.SECTION, results))
        if on_result is not None:
            for result in results:
                on_result(module.SECTION, result)
    return sections


cli.collect_parallel = fake_collect

sys.exit(cli.main(sys.argv[1:]))
"""


class DoctorStreamCase(Case):
    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.stub = self.sandbox.root / "stub.py"
        self.stub.write_text(STUB, encoding="utf-8")

    def stream(self, *args: str, env: dict[str, str] | None = None) -> Run:
        merged = {"PYTHONPATH": PYTHONPATH}
        if env:
            merged.update(env)
        return self.sandbox.execute(
            [sys.executable or "python3", str(self.stub), *args],
            env=merged,
        )

    @staticmethod
    def events(run: Run) -> list[dict]:
        return [json.loads(line) for line in run.stdout.splitlines()]

    # -- 1 -------------------------------------------------------------
    def test_stream_01_order(self) -> None:
        run = self.stream("--json-stream")
        self.assert_exit(run, 1, "--json-stream exits 1 when a check fails")
        self.assert_equal(run.stderr, "", "the stream writes no stderr")

        expected = [
            {"event": "section", "name": "[zeta]"},
            {
                "event": "result",
                "section": "[zeta]",
                "result": {
                    "status": "warn",
                    "id": "z1",
                    "label": "zeta one",
                    "detail": "first",
                },
            },
            {
                "event": "result",
                "section": "[zeta]",
                "result": {
                    "status": "ok",
                    "id": "z2",
                    "label": "zeta two",
                    "detail": "second",
                },
            },
            {"event": "section", "name": "[alpha]"},
            {
                "event": "result",
                "section": "[alpha]",
                "result": {
                    "status": "fail",
                    "id": "a1",
                    "label": "alpha one",
                    "detail": "third",
                },
            },
            {
                "event": "result",
                "section": "[alpha]",
                "result": {
                    "status": "skip",
                    "id": "a2",
                    "label": "alpha two",
                    "detail": "fourth",
                },
            },
            {
                "event": "done",
                "ready": False,
                "counts": {"ok": 1, "warn": 1, "fail": 1, "skip": 1},
            },
        ]
        self.assert_true(
            self.events(run) == expected,
            "emits section/result/done in report order\n"
            f"  expected: {expected!r}\n"
            f"  actual:   {self.events(run)!r}",
        )

    # -- 2 -------------------------------------------------------------
    def test_stream_02_equals_json(self) -> None:
        streamed = self.stream("--json-stream")
        report = self.stream("--json")
        events = self.events(streamed)
        expected = json.loads(report.stdout)

        sections = []
        by_name = {}
        rebuilt: dict | None = None
        for event in events:
            if event["event"] == "section":
                section = {"name": event["name"], "results": []}
                sections.append(section)
                by_name[event["name"]] = section
            elif event["event"] == "result":
                by_name[event["section"]]["results"].append(event["result"])
            elif event["event"] == "done":
                rebuilt = {
                    "ready": event["ready"],
                    "counts": event["counts"],
                    "sections": sections,
                }
        self.assert_true(
            rebuilt == expected,
            "reconstructed stream equals --json\n"
            f"  expected: {expected!r}\n"
            f"  actual:   {rebuilt!r}",
        )

    # -- 3 -------------------------------------------------------------
    def test_stream_03_flushed(self) -> None:
        env = dict(self.sandbox.env, PYTHONPATH=PYTHONPATH)
        proc = subprocess.Popen(
            [sys.executable or "python3", str(self.stub), "--json-stream"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        try:
            stdout = proc.stdout
            assert stdout is not None
            first = stdout.readline()
            second = stdout.readline()
            condition = (
                bool(first)
                and bool(second)
                and json.loads(first) == {"event": "section", "name": "[zeta]"}
                and json.loads(second)["event"] == "result"
                and proc.poll() is None
            )
            self.assert_true(
                condition,
                "flushes each event before the run ends\n"
                f"  first:  {first.rstrip() or '<empty>'}\n"
                f"  second: {second.rstrip() or '<empty>'}\n"
                f"  poll:   {proc.poll()}",
            )
        finally:
            proc.communicate(timeout=10)

    # -- 4 -------------------------------------------------------------
    def test_stream_04_jobs(self) -> None:
        jobs = self.sandbox.log / "jobs"
        self.stream(
            "--json-stream",
            "--jobs",
            "3",
            env={"STUB_JOBS_FILE": str(jobs)},
        )
        self.assert_equal(
            self.sandbox.read_file(jobs),
            "3",
            "--json-stream forwards --jobs",
        )

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        names = {name for name in dir(type(self)) if name.startswith("test_stream_")}
        self.assertEqual(
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 4)
        self.assertEqual(len({case.section for case in CASES}), 4)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
