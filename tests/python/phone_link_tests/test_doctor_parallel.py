"""The doctor's parallel suite, ported from phone-doctor-parallel.test.sh.

The cases run ``phone_doctor.parallel`` and the ``--json`` path with stub
modules defined in the snippets: fast/slow completion order, canonical report
order, a raised check, and the ``--jobs`` parser. No phone or network is
involved.
"""

from __future__ import annotations

import sys
import textwrap
import unittest

from .harness import PYTHONPATH, Case, Run
from .test_doctor import ShellCase

CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_parallel_01_fast_first", 1),
    ShellCase("2", "test_parallel_02_same_json", 1),
    ShellCase("3", "test_parallel_03_raised_check", 1),
    ShellCase("4", "test_parallel_04_jobs_argument", 2),
)

SHELL_ASSERTIONS = 5


class DoctorParallelCase(Case):
    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def py(self, code: str, *args: str, env: dict[str, str] | None = None) -> Run:
        merged = {"PYTHONPATH": PYTHONPATH}
        if env:
            merged.update(env)
        return self.sandbox.run_python(textwrap.dedent(code), *args, env=merged)

    # -- 1 -------------------------------------------------------------
    def test_parallel_01_fast_first(self) -> None:
        run = self.py(
            """\
            import threading

            from phone_doctor.model import ok
            from phone_doctor.parallel import collect_parallel

            release = threading.Event()
            events = []
            lock = threading.Lock()

            class Slow:
                SECTION = "[slow]"

                @staticmethod
                def check(_ctx):
                    release.wait(2)
                    return [ok("slow", "slow", "done")]

            class Fast:
                SECTION = "[fast]"

                @staticmethod
                def check(_ctx):
                    return [ok("fast", "fast", "done")]

            def section(name):
                with lock:
                    events.append(("section", name))

            def result(name, item):
                with lock:
                    events.append(("result", name, item.cid))
                if name == "[fast]":
                    release.set()

            sections = collect_parallel(
                None,
                jobs=2,
                modules=[Slow, Fast],
                on_section=section,
                on_result=result,
            )
            with lock:
                events.append(("return",))

            announced = [
                event for event in events if event[0] in ("section", "result")
            ]
            assert announced == [
                ("section", "[fast]"),
                ("result", "[fast]", "fast"),
                ("section", "[slow]"),
                ("result", "[slow]", "slow"),
            ], events
            assert [item.name for item in sections] == ["[slow]", "[fast]"], sections
            assert events[-1] == ("return",), events
            assert sum(
                1 for event in events if event[:2] == ("section", "[fast]")
            ) == 1
            assert sum(
                1 for event in events if event[:2] == ("result", "[fast]")
            ) == 1
            print("fast-first")
            """
        )
        self.assert_run(
            run,
            run.stdout == "fast-first\n",
            "a fast check streams before a slow one finishes",
        )

    # -- 2 -------------------------------------------------------------
    def test_parallel_02_same_json(self) -> None:
        run = self.py(
            """\
            import contextlib
            import io
            import json
            import time

            from phone_doctor import cli
            from phone_doctor import parallel
            from phone_doctor.model import ok

            real = parallel.collect_parallel

            class Slow:
                SECTION = "[slow]"

                @staticmethod
                def check(_ctx):
                    time.sleep(0.1)
                    return [ok("slow", "slow", "done")]

            class Fast:
                SECTION = "[fast]"

                @staticmethod
                def check(_ctx):
                    return [ok("fast", "fast", "done")]

            class Other:
                SECTION = "[other]"

                @staticmethod
                def check(_ctx):
                    return [ok("other", "other", "done")]

            MODULES = [Slow, Fast, Other]

            def fake(ctx, *, jobs, modules=None, on_section=None, on_result=None):
                return real(
                    ctx,
                    jobs=jobs,
                    modules=MODULES,
                    on_section=on_section,
                    on_result=on_result,
                )

            cli.collect_parallel = fake

            def run(jobs):
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    code = cli.main(["--json", "--jobs", str(jobs)])
                return code, buffer.getvalue()

            code1, text1 = run(1)
            code2, text2 = run(2)
            assert text1 == text2, (text1, text2)
            assert code1 == code2 == 0, (code1, code2)
            payload = json.loads(text1)
            assert [section["name"] for section in payload["sections"]] == [
                "[slow]",
                "[fast]",
                "[other]",
            ], payload
            print("same-payload")
            """
        )
        self.assert_run(
            run,
            run.stdout == "same-payload\n",
            "--jobs 1 and 2 print the same --json document",
        )

    # -- 3 -------------------------------------------------------------
    def test_parallel_03_raised_check(self) -> None:
        run = self.py(
            """\
            from phone_doctor.model import Status, ok
            from phone_doctor.parallel import collect_parallel

            class Before:
                SECTION = "[before]"

                @staticmethod
                def check(_ctx):
                    return [ok("before", "before", "done")]

            class Broken:
                SECTION = "[broken]"

                @staticmethod
                def check(_ctx):
                    raise RuntimeError("kaboom")

            class After:
                SECTION = "[after]"

                @staticmethod
                def check(_ctx):
                    return [ok("after", "after", "done")]

            for jobs in (1, 2):
                sections = collect_parallel(
                    None, jobs=jobs, modules=[Before, Broken, After]
                )
                assert [section.name for section in sections] == [
                    "[before]",
                    "[broken]",
                    "[after]",
                ], sections
                broken = sections[1].results
                assert len(broken) == 1, broken
                assert broken[0].status is Status.FAIL, broken
                assert broken[0].cid == "Broken_error", broken
                assert "kaboom" in broken[0].detail, broken
                assert [result.status for result in sections[0].results] == [
                    Status.OK
                ]
                assert [result.status for result in sections[2].results] == [
                    Status.OK
                ]
            print("survives-raise")
            """
        )
        self.assert_run(
            run,
            run.stdout == "survives-raise\n",
            "a raised check becomes one failure, peers survive",
        )

    # -- 4 -------------------------------------------------------------
    def test_parallel_04_jobs_argument(self) -> None:
        run = self.sandbox.execute(
            [sys.executable or "python3", "-m", "phone_doctor", "--jobs", "0"],
            env={"PYTHONPATH": PYTHONPATH},
        )
        self.assert_true(
            run.code != 0 and "job count must be at least 1" in run.stderr,
            "--jobs 0 is rejected with a clear error\n"
            f"  command: {run.argv}\n"
            f"  exit:    {run.code}\n"
            f"  stderr:\n{textwrap.indent(run.stderr.rstrip() or '<empty>', '    ')}",
        )

        run = self.py(
            """\
            from phone_doctor.checks import MODULES
            from phone_doctor.cli import _jobs

            assert _jobs("auto") == min(8, len(MODULES)), _jobs("auto")
            assert _jobs("3") == 3
            print("jobs-ok")
            """
        )
        self.assert_run(
            run,
            run.stdout == "jobs-ok\n",
            "--jobs auto and an explicit count parse",
        )

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        names = {name for name in dir(type(self)) if name.startswith("test_parallel_")}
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
