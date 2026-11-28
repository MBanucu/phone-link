"""phone-link-cli, case for case with tests/phone-link-cli.test.sh.

The shell suite this replaced proved that the shared registry covers every
script, that check-registry catches a missing entry, that unknown ids and an
unsupported --check are refused with a message, that run streams a command's
output and keeps its exit status and flags, that root actions escalate while
user actions do not, and that status is the doctor's JSON unchanged.
"""

from __future__ import annotations

import builtins
import contextlib
import gc
import importlib
import io
import json
import sys
import unittest
import warnings
from dataclasses import dataclass
from typing import Any

from .harness import PYTHONPATH, ROOT, Case, Run

sys.path.insert(0, PYTHONPATH)
config = importlib.import_module("phone_link.config")
phone = importlib.import_module("phone_link.phone")


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_list_matches_bin", 3),
    ShellCase("2", "test_case_02_check_registry", 3),
    ShellCase("3", "test_case_03_refusals", 4),
    ShellCase("4", "test_case_04_run_streams_and_passes_flags", 6),
    ShellCase("5", "test_case_05_root_actions_escalate", 1),
    ShellCase("6", "test_case_06_status_is_json", 2),
    ShellCase("7", "test_case_07_help", 2),
)

SHELL_ASSERTIONS = 21

SKIP = ("phone-link", "phone-link-gui", "phone-link-gui-screenshots")

MOBILE = r"""
printf 'argv:%s\n' "$*"
printf 'mobile data done\n'
exit 7
"""

FORGET = r"""
printf 'argv:%s\n' "$*"
exit 0
"""

DOCTOR = r"""
printf '{"ready": true, "counts": {"ok": 1}, "sections": []}\n'
"""

SUDO = r"""
exit 0
"""


class CliCase(Case):
    """The CLI sandbox: stubs for the actions it runs, no phone or GTK."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env["XDG_CACHE_HOME"] = str(self.sandbox.cache)
        for name, body in (
            ("phone-fix-mobile-data", MOBILE),
            ("phone-wifi-forget", FORGET),
            ("phone-doctor", DOCTOR),
            ("sudo", SUDO),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, body)
        # The doctor stub beside the checkout wins over PATH by design, so the
        # CLI is pointed at the stub this suite installed.
        self.sandbox.env["PHONE_DOCTOR"] = str(self.sandbox.bin / "phone-doctor")

    def run_cli(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command("phone-link", *args, env=env)

    def expected(self) -> list[str]:
        return sorted(
            path.name
            for path in (ROOT / "bin").iterdir()
            if path.is_file() and path.name not in SKIP
        )

    def parse_json(self, run: Run) -> Any:
        self.checks += 1
        try:
            return json.loads(run.stdout)
        except ValueError as exc:
            self.fail(
                f"output is not JSON: {exc}\n"
                f"  command: {run.argv}\n"
                f"  output:\n{run.output}"
            )

    # -- 1 -------------------------------------------------------------
    def test_case_01_list_matches_bin(self) -> None:
        run = self.run_cli("list", "--json")
        self.assert_exit(run, 0, "list --json exits 0")
        data = self.parse_json(run)
        self.assert_equal(
            sorted(item["id"] for item in data),
            self.expected(),
            "the registry covers every script",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_registry(self) -> None:
        expected = self.expected()
        run = self.run_cli("check-registry", *expected)
        self.assert_exit(run, 0, "check-registry accepts bin/")
        run = self.run_cli("check-registry", *expected, "extra-script")
        self.assert_equal(
            run.code != 0, True, "check-registry rejects a missing action"
        )
        self.assert_contains(
            run, "no action for: extra-script", "names the missing action"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_refusals(self) -> None:
        run = self.run_cli("run", "nope")
        self.assert_exit(run, 2, "unknown action exits 2")
        self.assert_contains(run, "unknown action: nope", "unknown action is explained")
        run = self.run_cli("run", "phone-net-status", "--check")
        self.assert_exit(run, 2, "--check on a read-only action fails")
        self.assert_contains(run, "has no --check", "--check refusal is explained")

    # -- 4 -------------------------------------------------------------
    def test_case_04_run_streams_and_passes_flags(self) -> None:
        run = self.run_cli("run", "phone-fix-mobile-data", "--check")
        self.assert_exit(run, 7, "run keeps the exit status")
        self.assert_log_line(run.stdout, "argv:--check", "run passes --check")
        self.assert_log_line(run.stdout, "mobile data done", "run streams the output")
        run = self.run_cli("run", "phone-wifi-forget", "--yes")
        self.assert_exit(run, 0, "confirmed destructive run exits 0")
        self.assert_log_line(run.stdout, "argv:--yes", "run passes --yes")
        run = self.run_cli("run", "phone-fix-mobile-data", "--yes")
        self.assert_equal(
            "--yes" in run.stdout,
            False,
            "no --yes for an action without it",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_root_actions_escalate(self) -> None:
        code = """
import shutil

from phone_link import actions

root = actions.plan(actions.BY_ID["phone-ap-up"])
user = actions.plan(actions.BY_ID["phone-fix-mobile-data"])
assert user[-1].endswith("phone-fix-mobile-data"), user
assert "pkexec" not in user, user
if __import__("os").geteuid() != 0 and (
    shutil.which("sudo") or shutil.which("pkexec")
):
    assert root[0].endswith(("sudo", "pkexec")), root
    assert "phone-ap-up" in root[-1], root
print("ok")
"""
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(
            run.stdout.strip(), "ok", "root actions escalate, user actions do not"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_status_is_json(self) -> None:
        run = self.run_cli("status")
        self.assert_exit(run, 0, "status exits 0 when ready")
        self.parse_json(run)

    # -- 7 -------------------------------------------------------------
    def test_case_07_help(self) -> None:
        run = self.run_cli("--help")
        self.assert_exit(run, 0, "--help exits 0")
        self.assert_contains(run, "check-registry", "--help lists the commands")

    # -- config --------------------------------------------------------
    def test_read_env_file_closes_the_handle(self) -> None:
        """The env file is closed, so no ResourceWarning escapes (#160)."""
        path = self.sandbox.root / "phone-link-env"
        path.write_text("PHONE_FOO='bar baz'\nexport PHONE_BAR=2\n", encoding="utf-8")
        real_open = builtins.open
        handles: list[Any] = []

        def tracking_open(*args: Any, **kwargs: Any) -> Any:
            handle = real_open(*args, **kwargs)
            handles.append(handle)
            return handle

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            builtins.open = tracking_open
            try:
                values = config.read_env_file(str(path))
                missing = config.read_env_file(str(path.with_name("missing")))
            finally:
                builtins.open = real_open
            unclosed = [handle for handle in handles if not handle.closed]
            del handles[:]
            gc.collect()

        self.assertEqual(
            values,
            {"PHONE_FOO": "bar baz", "PHONE_BAR": "2"},
            "read_env_file still parses the file",
        )
        self.assertEqual(missing, {}, "a missing file is still an empty mapping")
        self.assertEqual(unclosed, [], "read_env_file leaves no handle open")
        self.assertEqual(
            [
                warning
                for warning in caught
                if issubclass(warning.category, ResourceWarning)
            ],
            [],
            "read_env_file emits no ResourceWarning",
        )

    def test_read_secrets_closes_the_handle(self) -> None:
        """The secrets file is closed, so no ResourceWarning escapes (#169)."""
        path = self.sandbox.root / "secrets"
        path.write_text("PHONE_FOO='bar baz'\nexport PHONE_BAR=2\n", encoding="utf-8")
        path.chmod(0o600)
        real_open = builtins.open
        handles: list[Any] = []
        configured = phone.settings.PHONE_SECRETS

        def tracking_open(*args: Any, **kwargs: Any) -> Any:
            handle = real_open(*args, **kwargs)
            handles.append(handle)
            return handle

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            builtins.open = tracking_open
            phone.settings.PHONE_SECRETS = str(path)
            try:
                values = phone.read_secrets()
                phone.settings.PHONE_SECRETS = str(path.with_name("missing"))
                with contextlib.redirect_stderr(io.StringIO()) as errors:
                    with self.assertRaises(SystemExit):
                        phone.read_secrets()
            finally:
                phone.settings.PHONE_SECRETS = configured
                builtins.open = real_open
            unclosed = [handle for handle in handles if not handle.closed]
            del handles[:]
            gc.collect()

        self.assertEqual(
            values,
            {"PHONE_FOO": "bar baz", "PHONE_BAR": "2"},
            "read_secrets still parses the file",
        )
        self.assertEqual(unclosed, [], "read_secrets leaves no handle open")
        self.assertIn(
            f"cannot read {path.with_name('missing')} (run with sudo)",
            errors.getvalue(),
            "a missing file still dies with the run-with-sudo message",
        )
        self.assertEqual(
            [
                warning
                for warning in caught
                if issubclass(warning.category, ResourceWarning)
            ],
            [],
            "read_secrets emits no ResourceWarning",
        )

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual(
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 7)
        self.assertEqual(len({case.section for case in CASES}), 7)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
