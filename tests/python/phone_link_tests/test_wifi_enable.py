"""phone-wifi-enable, case for case with phone-wifi-enable.test.sh.

The shell suite this replaced (removed in #139) proved that ``--check`` never
writes, that enabling sets the radio and waits for Android to report it on,
that a second enable changes nothing, and that a radio that never comes up is
an error.  ``CASES`` names each numbered section and its assertions.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_check_enabled", 2),
    ShellCase("2", "test_case_02_check_disabled", 3),
    ShellCase("3", "test_case_03_enable", 4),
    ShellCase("4", "test_case_04_idempotent", 2),
    ShellCase("5", "test_case_05_radio_stays_off", 2),
    ShellCase("6", "test_case_06_no_phone", 2),
    ShellCase("7", "test_case_07_help", 1),
)

SHELL_ASSERTIONS = 16


class WifiEnableCase(Case):
    """The phone-wifi-enable sandbox: adb and the radio's on/off state."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.wifi_enable(self.sandbox)

    def run_command(
        self,
        *args: str,
        env: dict[str, str] | None = None,
        new_session: bool = False,
    ) -> Run:
        return self.sandbox.run_command(
            "phone-wifi-enable", *args, env=env, new_session=new_session
        )

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_enabled(self) -> None:
        run = self.run_command("--check")
        self.assert_exit(run, 0, "--check exits 0 when enabled")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_disabled(self) -> None:
        self.sandbox.write_log("wifi_on", "0\n")
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check exits 1 when disabled")
        self.assert_contains(run, "Wi-Fi is disabled", "--check says disabled")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "failed --check changes nothing",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_enable(self) -> None:
        self.sandbox.write_log("wifi_on", "0\n")
        run = self.run_command()
        self.assert_exit(run, 0, "enable exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "set-wifi-enabled enabled",
            "radio is enabled",
        )
        self.assert_contains(run, "Wi-Fi enabled", "reports success")
        self.assert_equal(
            self.sandbox.read_log("wifi_on").strip(), "1", "state is on afterwards"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_idempotent(self) -> None:
        run = self.run_command()
        self.assert_exit(run, 0, "second enable exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "second enable sets nothing"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_radio_stays_off(self) -> None:
        self.sandbox.write_log("wifi_on", "0\n")
        self.sandbox.touch_log("wifi_stuck")
        run = self.run_command(env={"PHONE_WIFI_TRIES": "2", "PHONE_WIFI_POLL": "1"})
        self.assert_exit(run, 1, "radio that stays off exits 1")
        self.assert_contains(run, "Wi-Fi did not come up", "explains the failure")

    # -- 6 -------------------------------------------------------------
    def test_case_06_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command()
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "no phone message")

    # -- 7 -------------------------------------------------------------
    def test_case_07_help(self) -> None:
        run = self.run_command("--help")
        self.assert_exit(run, 0, "--help exits 0")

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
