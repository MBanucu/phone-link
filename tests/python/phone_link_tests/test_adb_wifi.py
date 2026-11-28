"""phone-adb-wifi, case for case with phone-adb-wifi.test.sh.

The shell suite this replaced (removed in #139) proved that the command enables
the wireless-debugging setting and the legacy ``adb tcpip`` listener in the
right order, connects to one advertised TLS service, and changes nothing under
``--check``.  ``CASES`` names each numbered section and its assertion count.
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
    ShellCase("1", "test_case_01_check", 5),
    ShellCase("2", "test_case_02_tls", 5),
    ShellCase("3", "test_case_03_legacy", 5),
    ShellCase("4", "test_case_04_default", 2),
    ShellCase("5", "test_case_05_already_enabled", 4),
    ShellCase("6", "test_case_06_missing_tls", 2),
    ShellCase("7", "test_case_07_no_phone", 2),
    ShellCase("8", "test_case_08_help", 1),
)

SHELL_ASSERTIONS = 26
DEFAULT_ORDER = (
    "settings put adb_wifi_enabled tcpip 5555 "
    "connect 192.0.2.10:5555 connect 192.0.2.10:43571 "
)


class AdbWifiCase(Case):
    """The phone-adb-wifi sandbox: adb, avahi and the adbd state files."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.adb_wifi(self.sandbox)

    def run_command(self, *args: str) -> Run:
        return self.sandbox.run_command("phone-adb-wifi", *args)

    # -- 1 -------------------------------------------------------------
    def test_case_01_check(self) -> None:
        self.sandbox.write_log("tcp_port", "")
        self.sandbox.remove_log("tls_port")
        run = self.run_command("--check")
        self.assert_exit(run, 0, "--check exits 0")
        self.assert_contains(run, "wireless debugging: 0", "reports the wireless flag")
        self.assert_contains(
            run, "legacy tcp port:  not set", "reports the legacy port"
        )
        self.assert_contains(
            run, "tls endpoint:     not advertised", "reports the missing TLS port"
        )
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_tls(self) -> None:
        run = self.run_command("--tls")
        self.assert_exit(run, 0, "--tls exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "settings put adb_wifi_enabled",
            "enables wireless debugging",
        )
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "connect 192.0.2.10:43571",
            "connects to the TLS port",
        )
        self.assert_text_absent(
            self.sandbox.read_log("actions"),
            "tcpip",
            "--tls does not touch the legacy port",
        )
        self.assert_contains(
            run,
            "wireless debugging on 192.0.2.10:43571",
            "reports the TLS endpoint",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_legacy(self) -> None:
        self.sandbox.write_log("tcp_port", "")
        run = self.run_command("--legacy")
        self.assert_exit(run, 0, "--legacy exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"), "tcpip 5555", "sets the legacy port"
        )
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "connect 192.0.2.10:5555",
            "connects to the legacy port",
        )
        self.assert_text_absent(
            self.sandbox.read_log("actions"),
            "settings put",
            "--legacy does not enable wireless debugging",
        )
        self.assert_contains(
            run, "legacy adb on 192.0.2.10:5555", "reports the legacy endpoint"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_default(self) -> None:
        self.sandbox.write_log("tcp_port", "")
        run = self.run_command()
        self.assert_exit(run, 0, "default exits 0")
        order = [
            line
            for line in self.sandbox.read_log("actions").splitlines()
            if "settings put" in line or "tcpip" in line or "connect" in line
        ]
        # The exact sequence also proves the TLS connect: the shell checked
        # the order and "connects to both ports" with two greps, and the
        # sequence already contains both connects.
        self.assert_equal(
            " ".join(order) + " ",
            DEFAULT_ORDER,
            "enables then connects to both",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_already_enabled(self) -> None:
        self.sandbox.write_log("wifi_enabled", "1\n")
        self.sandbox.write_log("tcp_port", "5555")
        run = self.run_command()
        self.assert_exit(run, 0, "second run exits 0")
        self.assert_text_absent(
            self.sandbox.read_log("actions"),
            "settings put",
            "does not toggle again",
        )
        self.assert_text_absent(
            self.sandbox.read_log("actions"),
            "tcpip",
            "does not restart adbd again",
        )
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "connect 192.0.2.10:5555",
            "still connects to the legacy port",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_missing_tls(self) -> None:
        self.sandbox.remove_log("tls_port")
        run = self.run_command("--tls")
        self.assert_exit(run, 1, "missing TLS port exits 1")
        self.assert_contains(
            run, "did not become reachable", "explains the missing port"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command("--check")
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "no phone message")

    # -- 8 -------------------------------------------------------------
    def test_case_08_help(self) -> None:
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
        self.assertEqual(len(CASES), 8)
        self.assertEqual(len({case.section for case in CASES}), 8)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
