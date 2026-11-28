"""``phone-proxy-uninstall``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-uninstall.test.sh`` (17
assertions), removed in #137.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from . import fixtures


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("check", "test_case_01_check", 3),
    ShellCase("refuse", "test_case_02_refuses_without_yes", 2),
    ShellCase("yes", "test_case_03_yes_uninstalls", 3),
    ShellCase("keep-data", "test_case_04_keep_data", 2),
    ShellCase("vendored", "test_case_05_vendored_app", 2),
    ShellCase("absent", "test_case_06_absent_app", 3),
    ShellCase("args", "test_case_07_arguments", 2),
)

SHELL_ASSERTIONS = 17


class UninstallCase(fixtures.ProxyCase):
    """One installed app, one marker that the uninstall removes."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def phone(self, *, installed: bool = True) -> None:
        fixtures.proxy_app(
            self.sandbox,
            devices=fixtures.TEST_DEVICES,
            installed=installed,
            pm=False,
            version="1.7.4",
        )
        self.sandbox.touch_log("adb.log")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-uninstall", "--check")
        self.assert_exit(run, 0, "--check exits 0")
        self.assert_contains(
            run,
            "would run: adb -s TESTPHONE uninstall org.phonelink.proxy",
            "--check shows the uninstall command",
        )
        self.assert_true(
            " uninstall " not in self.sandbox.read_log("adb.log"),
            "--check does not uninstall",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_refuses_without_yes(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-uninstall")
        self.assert_exit(run, 1, "non-interactive run without --yes fails")
        self.assert_contains(
            run, "without --yes", "failure explains the --yes requirement"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_yes_uninstalls(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-uninstall", "--yes")
        self.assert_exit(run, 0, "--yes uninstalls")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "-s TESTPHONE uninstall org.phonelink.proxy",
            "uninstall argv is -s SERIAL uninstall PKG",
        )
        self.assert_true(
            not (self.sandbox.log / "installed").exists(),
            "state changed: app is gone",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_keep_data(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-uninstall", "--keep-data", "--yes")
        self.assert_exit(run, 0, "--keep-data --yes keeps data")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "-s TESTPHONE shell cmd package uninstall -k org.phonelink.proxy",
            "keep-data argv is -s SERIAL shell cmd package uninstall -k PKG",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_vendored_app(self) -> None:
        self.phone()
        run = self.run_proxy(
            "phone-proxy-uninstall",
            "--yes",
            env={"PHONE_PROXY_PKG": "com.tokyoxpa3.androidproxy"},
        )
        self.assert_exit(run, 0, "the vendored app is still removable")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "-s TESTPHONE uninstall com.tokyoxpa3.androidproxy",
            "names the vendored package",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_absent_app(self) -> None:
        self.phone(installed=False)
        run = self.run_proxy("phone-proxy-uninstall", "--yes")
        self.assert_exit(run, 0, "absent app exits 0")
        self.assert_contains(run, "not installed, nothing to do", "absent app says so")
        self.assert_true(
            " uninstall " not in self.sandbox.read_log("adb.log"),
            "absent app runs no uninstall",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_arguments(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-uninstall", "--bogus")
        self.assert_exit(run, 1, "unknown argument is rejected")
        run = self.run_proxy("phone-proxy-uninstall", "--help")
        self.assert_exit(run, 0, "--help exits 0")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 7)
        self.assertEqual(len({case.section for case in CASES}), 7)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
