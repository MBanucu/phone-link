"""``phone-proxy-stop``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-stop.test.sh`` (16 assertions),
removed in #137.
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
    ShellCase("1", "test_case_01_check_running", 3),
    ShellCase("2", "test_case_02_check_stopped", 2),
    ShellCase("3", "test_case_03_stop_sends_intent", 3),
    ShellCase("4", "test_case_04_stopped_sends_nothing", 2),
    ShellCase("5", "test_case_05_keeps_listening", 2),
    ShellCase("6", "test_case_06_missing_app", 2),
    ShellCase("7", "test_case_07_arguments", 2),
)

SHELL_ASSERTIONS = 16

LISTENING = '  state       "laptop" listening on 0.0.0.0:1081 · 1 client\n'

# An app that accepts the STOP and keeps listening: the command must say so.
STUBBORN = r"""
case "$*" in
  "pm path "*) cat "$LOG/pm" ;;
  "dumpsys activity service "*) cat "$LOG/dump" ;;
  "am start-foreground-service "*) printf '%s\n' "$*" >>"$LOG/actions" ;;
esac
"""


class StopCase(fixtures.ProxyCase):
    """A phone that listens until the STOP intent makes it stop."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def phone(self, *, state: str = LISTENING, installed: bool = True) -> None:
        fixtures.proxy_app(self.sandbox, installed=installed, dump=state)
        self.sandbox.write_log("actions", "")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_running(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-stop", "--check")
        self.assert_exit(run, 1, "--check on a running proxy exits 1")
        self.assert_contains(
            run,
            'proxy is running ("laptop" listening on 0.0.0.0:1081',
            "quotes what the service says",
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(), "--check sends nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_stopped(self) -> None:
        self.phone(state="")
        run = self.run_proxy("phone-proxy-stop", "--check")
        self.assert_exit(run, 0, "--check on a stopped proxy exits 0")
        self.assert_contains(run, "proxy is not running", "says it is not running")

    # -- 3 -------------------------------------------------------------
    def test_case_03_stop_sends_intent(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-stop")
        self.assert_exit(run, 0, "stop exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "am start-foreground-service -n org.phonelink.proxy/"
            "org.phonelink.proxy.ProxyService -a "
            "org.phonelink.proxy.action.STOP\n",
            "sends STOP to the app's service",
        )
        self.assert_contains(run, "proxy stopped", "says it stopped")

    # -- 4 -------------------------------------------------------------
    def test_case_04_stopped_sends_nothing(self) -> None:
        self.phone(state="")
        run = self.run_proxy("phone-proxy-stop")
        self.assert_exit(run, 0, "stopping a stopped proxy exits 0")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "a stopped proxy gets no intent",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_keeps_listening(self) -> None:
        self.phone()
        self.sandbox.write_script(
            self.sandbox.log / "stubborn", f"#!{fixtures.bash()}\n{STUBBORN}"
        )
        run = self.run_proxy(
            "phone-proxy-stop",
            env={"ADB_STUB_SHELL": str(self.sandbox.log / "stubborn")},
        )
        self.assert_exit(run, 1, "a proxy that keeps listening exits 1")
        self.assert_contains(run, "proxy did not stop", "says it did not stop")

    # -- 6 -------------------------------------------------------------
    def test_case_06_missing_app(self) -> None:
        self.phone(installed=False)
        run = self.run_proxy("phone-proxy-stop")
        self.assert_exit(run, 1, "a missing app exits 1")
        self.assert_contains(
            run,
            "org.phonelink.proxy is not installed; run phone-proxy-install first",
            "says which app and how to install it",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_arguments(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-stop", "--help")
        self.assert_exit(run, 0, "--help exits 0")
        run = self.run_proxy("phone-proxy-stop", "--bogus")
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
        self.assertEqual(len(CASES), 7)
        self.assertEqual(len({case.section for case in CASES}), 7)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
