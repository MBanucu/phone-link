"""phone-wifi-forget, case for case with phone-wifi-forget.test.sh.

The shell suite this replaced (removed in #139) proved that ``--check`` only
reports, that ``--yes`` forgets exactly the named saved network, that a second
forget is a no-op, and that no terminal means no change.  ``CASES`` names each
numbered section and its assertions.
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
    ShellCase("1", "test_case_01_check_saved", 3),
    ShellCase("2", "test_case_02_forget", 5),
    ShellCase("3", "test_case_03_second_forget", 3),
    ShellCase("4", "test_case_04_check_absent", 1),
    ShellCase("5", "test_case_05_custom_ssid", 2),
    ShellCase("6", "test_case_06_no_confirmation", 3),
    ShellCase("7", "test_case_07_no_phone", 2),
    ShellCase("8", "test_case_08_help", 1),
)

SHELL_ASSERTIONS = 20


class WifiForgetCase(Case):
    """The phone-wifi-forget sandbox: adb and a saved-network table."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.wifi_forget(self.sandbox)

    def run_command(
        self,
        *args: str,
        env: dict[str, str] | None = None,
        new_session: bool = False,
    ) -> Run:
        return self.sandbox.run_command(
            "phone-wifi-forget", *args, env=env, new_session=new_session
        )

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_saved(self) -> None:
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check exits 1 when saved")
        self.assert_contains(run, "PhoneLink is saved (network id 4)", "reports the id")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_forget(self) -> None:
        run = self.run_command("--yes")
        self.assert_exit(run, 0, "forget exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "forget-network 4",
            "forgets the right id",
        )
        self.assert_text_absent(
            self.sandbox.read_log("networks"), "PhoneLink", "PhoneLink is gone"
        )
        self.assert_text_contains(
            self.sandbox.read_log("networks"), "FRITZ", "other networks survive"
        )
        self.assert_contains(run, "PhoneLink forgotten", "reports success")

    # -- 3 -------------------------------------------------------------
    def test_case_03_second_forget(self) -> None:
        # The shell case ran on the table case 2 left behind and counted the
        # one action still in its log.  Here the sandbox is new, so the same
        # "no new command" is an empty action log.
        fixtures.wifi_networks(self.sandbox, fixtures.NETWORKS_AFTER_FORGET)
        run = self.run_command("--yes")
        self.assert_exit(run, 0, "second forget exits 0")
        self.assert_contains(run, "PhoneLink is not saved", "says it is not saved")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "second forget runs no command"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_check_absent(self) -> None:
        fixtures.wifi_networks(self.sandbox, fixtures.NETWORKS_AFTER_FORGET)
        run = self.run_command("--check")
        self.assert_exit(run, 0, "--check exits 0 when not saved")

    # -- 5 -------------------------------------------------------------
    def test_case_05_custom_ssid(self) -> None:
        # The table case 2 left, with only the FRITZ!Box entries still in it.
        fixtures.wifi_networks(self.sandbox, fixtures.NETWORKS_AFTER_FORGET)
        run = self.run_command("--yes", "FRITZ!Box 7530 XJ")
        self.assert_exit(run, 0, "custom SSID exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "forget-network 0",
            "custom SSID forgets its id",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_no_confirmation(self) -> None:
        run = self.run_command(new_session=True)
        self.assert_exit(run, 1, "no confirmation exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "no confirmation forgets nothing"
        )
        self.assert_contains(run, "aborted", "abort is explained")

    # -- 7 -------------------------------------------------------------
    def test_case_07_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command("--yes")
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
