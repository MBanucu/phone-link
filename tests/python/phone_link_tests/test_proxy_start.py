"""``phone-proxy-start``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-start.test.sh`` (26 assertions),
removed in #137. It keeps the #113/#129/#131 regressions: a stopped service
with a saved index still starts, and the suite never reads the host config.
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
    ShellCase("1", "test_case_01_check_stopped", 3),
    ShellCase("2", "test_case_02_check_listening", 2),
    ShellCase("3", "test_case_03_start_sends_intent", 3),
    ShellCase("3b", "test_case_03b_fresh_install", 4),
    ShellCase("3c", "test_case_03c_saved_index", 3),
    ShellCase("3d", "test_case_03d_empty_index", 3),
    ShellCase("4", "test_case_04_already_running", 2),
    ShellCase("5", "test_case_05_ssid_gate", 2),
    ShellCase("6", "test_case_06_missing_app", 2),
    ShellCase("7", "test_case_07_arguments", 2),
)

SHELL_ASSERTIONS = 26

SAVED = (
    '  saved       "laptop" — port 1081 · SSID PhoneLink · user proxy · '
    "auto-start on · wireless debugging off\n"
)
LISTENING = '  state       "laptop" listening on 0.0.0.0:1081 · 2 clients\n'
INDEX = (
    "auto_start true\n"
    "saved_index_version 1\n"
    "saved_index_count 1\n"
    "saved_index UGhvbmVMaW5r 1081 cHJveHk= 0 1 UGhvbmVMaW5r 0\n"
)


class StartCase(fixtures.ProxyCase):
    """The app's START intent and the dump it writes back."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def phone(self, *, dump: str = "", state: str = "", installed: bool = True) -> None:
        fixtures.proxy_app(self.sandbox, installed=installed, dump=dump, state=state)
        self.sandbox.write_log("actions", "")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_stopped(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-start", "--check")
        self.assert_exit(run, 1, "--check on a stopped proxy exits 1")
        self.assert_contains(
            run, "proxy is not listening (stopped)", "says it is not listening"
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(), "--check sends nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_listening(self) -> None:
        self.phone(dump=LISTENING)
        run = self.run_proxy("phone-proxy-start", "--check")
        self.assert_exit(run, 0, "--check on a listening proxy exits 0")
        self.assert_contains(
            run,
            'already listening ("laptop" listening on 0.0.0.0:1081',
            "quotes what the service says",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_start_sends_intent(self) -> None:
        self.phone(dump=SAVED)
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 0, "start exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "am start-foreground-service -n org.phonelink.proxy/"
            "org.phonelink.proxy.ProxyService -a org.phonelink.proxy.action.START\n",
            "sends START to the app's service",
        )
        self.assert_contains(
            run, 'proxy started ("laptop" listening', "says it started"
        )

    # -- 3b ------------------------------------------------------------
    def test_case_03b_fresh_install(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 1, "a fresh start exits 1")
        self.assert_contains(
            run,
            "no saved proxy configuration",
            "a fresh install names the missing configuration",
        )
        self.assert_contains(
            run, "phone-proxy-setup", "a fresh install points at phone-proxy-setup"
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "a fresh install sends no bare START",
        )

    # -- 3c ------------------------------------------------------------
    def test_case_03c_saved_index(self) -> None:
        self.phone(state=INDEX)
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 0, "a stopped app with a saved index starts")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "am start-foreground-service -n org.phonelink.proxy/"
            "org.phonelink.proxy.ProxyService -a org.phonelink.proxy.action.START\n",
            "a stopped app gets the bare START",
        )
        self.assert_contains(
            run,
            'proxy started ("laptop" listening',
            "the stopped app reports it started",
        )

    # -- 3d ------------------------------------------------------------
    def test_case_03d_empty_index(self) -> None:
        self.phone(
            state=("saved_index_version 1\nsaved_index_count 0\nsaved_index none\n")
        )
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 1, "an empty index exits 1")
        self.assert_contains(
            run,
            "no saved proxy configuration",
            "an empty index names the missing configuration",
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "an empty index sends no bare START",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_already_running(self) -> None:
        self.phone(dump=LISTENING)
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 0, "starting a running proxy exits 0")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "a running proxy is not restarted",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_ssid_gate(self) -> None:
        self.phone(dump=SAVED)
        self.sandbox.touch_log("gated")
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 1, "a gated start exits 1")
        self.assert_contains(run, "SSID gate does not match", "names the SSID gate")

    # -- 6 -------------------------------------------------------------
    def test_case_06_missing_app(self) -> None:
        self.phone(installed=False)
        run = self.run_proxy("phone-proxy-start")
        self.assert_exit(run, 1, "a missing app exits 1")
        self.assert_contains(
            run,
            "org.phonelink.proxy is not installed; run phone-proxy-install first",
            "says which app and how to install it",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_arguments(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-start", "--help")
        self.assert_exit(run, 0, "--help exits 0")
        run = self.run_proxy("phone-proxy-start", "--bogus")
        self.assert_exit(run, 1, "unknown argument exits 1")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 10)
        self.assertEqual(len({case.section for case in CASES}), 10)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
