"""phone-wifi-connect, case for case with phone-wifi-connect.test.sh.

The shell suite this replaced (removed in #139) proved that a saved network is
joined with the passphrase the phone expects, that the SSID and passphrase are
quoted for the remote shell, and that a wrong or missing passphrase fails
instead of hanging.  ``CASES`` names each numbered section and its assertions.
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
    ShellCase("1", "test_case_01_check_not_connected", 3),
    ShellCase("2", "test_case_02_connect", 3),
    ShellCase("3", "test_case_03_check_connected", 1),
    ShellCase("4", "test_case_04_already_connected", 3),
    ShellCase("5", "test_case_05_spaced_passphrase", 2),
    ShellCase("6", "test_case_06_wrong_passphrase", 2),
    ShellCase("7", "test_case_07_missing_password", 3),
    ShellCase("8", "test_case_08_no_phone", 2),
    ShellCase("9", "test_case_09_help", 1),
)

SHELL_ASSERTIONS = 20


class WifiConnectCase(Case):
    """The phone-wifi-connect sandbox: adb, a stored passphrase, no phone."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.wifi_connect(self.sandbox)

    def run_command(
        self,
        *args: str,
        env: dict[str, str] | None = None,
        new_session: bool = False,
    ) -> Run:
        return self.sandbox.run_command(
            "phone-wifi-connect", *args, env=env, new_session=new_session
        )

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_not_connected(self) -> None:
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check exits 1 when not connected")
        self.assert_contains(run, "not connected to PhoneLink", "reports not connected")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_connect(self) -> None:
        run = self.run_command()
        self.assert_exit(run, 0, "connect exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "connect-network 'PhoneLink' wpa2 'ap-secret'",
            "quotes SSID and passphrase for the remote shell",
        )
        self.assert_contains(run, "connected to PhoneLink", "reports the association")

    # -- 3 -------------------------------------------------------------
    def test_case_03_check_connected(self) -> None:
        fixtures.wifi_connected(self.sandbox)
        run = self.run_command("--check")
        self.assert_exit(run, 0, "--check exits 0 when connected")

    # -- 4 -------------------------------------------------------------
    def test_case_04_already_connected(self) -> None:
        fixtures.wifi_connected(self.sandbox)
        run = self.run_command()
        self.assert_exit(run, 0, "second connect exits 0")
        self.assert_contains(
            run, "already connected to PhoneLink", "says already connected"
        )
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "second connect runs no command"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_spaced_passphrase(self) -> None:
        self.sandbox.env["PHONE_AP_PASS"] = "ap pass"
        self.sandbox.write_log("pass", "ap pass\n")
        run = self.run_command()
        self.assert_exit(run, 0, "spaced passphrase exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "wpa2 'ap pass'",
            "spaced passphrase is quoted",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_wrong_passphrase(self) -> None:
        self.sandbox.env["PHONE_AP_PASS"] = "wrong"
        run = self.run_command(env={"PHONE_WIFI_TRIES": "2", "PHONE_WIFI_POLL": "1"})
        self.assert_exit(run, 1, "wrong passphrase exits 1")
        self.assert_contains(
            run, "could not connect to PhoneLink", "explains the failure"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_missing_password(self) -> None:
        del self.sandbox.env["PHONE_AP_PASS"]
        run = self.run_command()
        self.assert_exit(run, 1, "missing password exits 1")
        self.assert_contains(run, "PHONE_AP_PASS", "points at PHONE_AP_PASS")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "no command without a password"
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command()
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "no phone message")

    # -- 9 -------------------------------------------------------------
    def test_case_09_help(self) -> None:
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
        self.assertEqual(len(CASES), 9)
        self.assertEqual(len({case.section for case in CASES}), 9)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
