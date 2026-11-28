"""``phone-proxy-battery-whitelist``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-battery-whitelist.test.sh`` (14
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
    ShellCase("1", "test_case_01_check_not_whitelisted", 3),
    ShellCase("2", "test_case_02_add_whitelists", 4),
    ShellCase("3", "test_case_03_second_run_noop", 3),
    ShellCase("4", "test_case_04_check_passes", 1),
    ShellCase("5", "test_case_05_not_installed", 2),
    ShellCase("6", "test_case_06_help", 1),
)

SHELL_ASSERTIONS = 14


class BatteryWhitelistCase(fixtures.ProxyCase):
    """The app, the Doze allowlist, and nothing else."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def phone(self, *, installed: bool = True, whitelisted: bool = False) -> None:
        fixtures.proxy_app(
            self.sandbox,
            installed=installed,
            pm=False,
            whitelisted=whitelisted,
        )
        self.sandbox.remove_log("whitelist.log")
        self.sandbox.touch_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_not_whitelisted(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-battery-whitelist", "--check")
        self.assert_exit(run, 1, "--check exits 1 when not whitelisted")
        self.assert_contains(
            run, "not whitelisted", "--check says it is not whitelisted"
        )
        self.assert_true(
            not (self.sandbox.log / "whitelist.log").exists(),
            "--check changes nothing",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_add_whitelists(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-battery-whitelist")
        self.assert_exit(run, 0, "add exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("whitelist.log"),
            "deviceidle whitelist +org.phonelink.proxy",
            "exact cmd deviceidle argv",
        )
        self.assert_true(
            (self.sandbox.log / "whitelisted").exists(),
            "app is whitelisted afterwards",
        )
        self.assert_contains(run, "Doze will now leave", "effect is explained")

    # -- 3 -------------------------------------------------------------
    def test_case_03_second_run_noop(self) -> None:
        self.phone(whitelisted=True)
        run = self.run_proxy("phone-proxy-battery-whitelist")
        self.assert_exit(run, 0, "second run exits 0")
        self.assert_contains(run, "already", "second run reports already whitelisted")
        self.assert_true(
            not (self.sandbox.log / "whitelist.log").exists(),
            "second run runs no command",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_check_passes(self) -> None:
        self.phone(whitelisted=True)
        run = self.run_proxy("phone-proxy-battery-whitelist", "--check")
        self.assert_exit(run, 0, "--check exits 0 when whitelisted")

    # -- 5 -------------------------------------------------------------
    def test_case_05_not_installed(self) -> None:
        self.phone(installed=False)
        run = self.run_proxy("phone-proxy-battery-whitelist")
        self.assert_exit(run, 1, "not installed exits 1")
        self.assert_contains(
            run, "phone-proxy-install", "not installed points at the installer"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_help(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-battery-whitelist", "--help")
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
        self.assertEqual(len(CASES), 6)
        self.assertEqual(len({case.section for case in CASES}), 6)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
