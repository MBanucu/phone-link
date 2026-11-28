"""phone-wifi-reconnect, case for case with phone-wifi-reconnect.test.sh.

The shell suite this replaced (removed in #139) proved that the two Android
globals are only reported under ``--check`` (which writes nothing), that a
plain run writes and reads both back, and that a missing phone writes nothing.
``CASES`` names each numbered section and its assertions.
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
    ShellCase("1", "test_case_01_check_clean", 4),
    ShellCase("2", "test_case_02_check_mismatch", 4),
    ShellCase("3", "test_case_03_apply", 5),
    ShellCase("4", "test_case_04_idempotent", 2),
    ShellCase("5", "test_case_05_no_phone", 3),
    ShellCase("6", "test_case_06_help_and_unknown", 2),
)

SHELL_ASSERTIONS = 20


class WifiReconnectCase(Case):
    """The phone-wifi-reconnect sandbox: adb and the two global settings."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.wifi_reconnect(self.sandbox)

    def run_command(self, *args: str) -> Run:
        return self.sandbox.run_command("phone-wifi-reconnect", *args)

    def adb_log(self) -> str:
        return self.sandbox.read_log("adb.log")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_clean(self) -> None:
        run = self.run_command("--check")
        self.assert_exit(run, 0, "--check on recommended values exits 0")
        self.assert_contains(
            run,
            "network_avoid_bad_wifi: 0 (recommended)",
            "reports network_avoid_bad_wifi",
        )
        self.assert_contains(
            run,
            "wifi_always_requested: 1 (recommended)",
            "reports wifi_always_requested",
        )
        self.assert_text_absent(
            self.adb_log(), " settings put ", "--check writes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_mismatch(self) -> None:
        self.sandbox.write_log("avoid", "1\n")
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check on a mismatch exits 1")
        self.assert_contains(
            run,
            "network_avoid_bad_wifi: 1 (want 0)",
            "names the mismatched value",
        )
        self.assert_contains(
            run,
            "not applied (run phone-wifi-reconnect",
            "says nothing was applied",
        )
        self.assert_text_absent(
            self.adb_log(), " settings put ", "a mismatch check writes nothing"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_apply(self) -> None:
        self.sandbox.write_log("avoid", "1\n")
        self.sandbox.write_log("always", "0\n")
        run = self.run_command()
        self.assert_exit(run, 0, "apply exits 0")
        self.assert_text_contains(
            self.adb_log(),
            "settings put global network_avoid_bad_wifi 0",
            "writes network_avoid_bad_wifi=0",
        )
        self.assert_text_contains(
            self.adb_log(),
            "settings put global wifi_always_requested 1",
            "writes wifi_always_requested=1",
        )
        values = (
            self.sandbox.read_log("avoid").strip()
            + ","
            + self.sandbox.read_log("always").strip()
        )
        self.assert_equal(values, "0,1", "both values are read back")
        self.assert_contains(
            run,
            "network_avoid_bad_wifi: 0 (recommended)",
            "reports the applied value",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_idempotent(self) -> None:
        run = self.run_command()
        self.assert_exit(run, 0, "a second apply exits 0")
        values = (
            self.sandbox.read_log("avoid").strip()
            + ","
            + self.sandbox.read_log("always").strip()
        )
        self.assert_equal(values, "0,1", "the second apply is idempotent")

    # -- 5 -------------------------------------------------------------
    def test_case_05_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command()
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "explains the missing phone")
        self.assert_text_absent(
            self.adb_log(), " settings put ", "no phone writes nothing"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_help_and_unknown(self) -> None:
        run = self.run_command("--help")
        self.assert_exit(run, 0, "--help exits 0")
        run = self.run_command("--bogus")
        self.assert_exit(run, 1, "unknown argument exits 1")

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
        self.assertEqual(len(CASES), 6)
        self.assertEqual(len({case.section for case in CASES}), 6)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
