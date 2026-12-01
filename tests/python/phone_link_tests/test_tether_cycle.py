"""phone-tether-cycle, case for case with phone-tether-cycle.test.sh.

The shell suite this replaced (removed in #143) proved that the cycle switches
USB to MTP, runs the internet health check, then locks, unlocks and verifies the
tether in that order; that a surviving route and an expected outage are reported
differently; that an aborted adb client is retried; that an already-off tether
is left off; and that a restore which never becomes healthy is an error.
``CASES`` names each numbered section and its assertion count.

The adb answer is local because the command reads ``sys.usb.config`` and writes
the ``svc usb`` functions; the helpers are stubbed beside it, as the shell
suite stubbed them, so the cycle is tested without net-check, phone-state,
phone-unlock or phone-usb-tether-check.
"""

from __future__ import annotations

import re
import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import BASH, Case, Run
from .stubs import PHONE_STATE

ADB = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
case "${args[0]:-}" in
  devices) cat "$LOG/devices" ;;
  shell)
    args=("${args[@]:1}")
    case "${args[*]}" in
      "getprop sys.usb.config") cat "$LOG/usb" ;;
      "input keyevent KEYCODE_SLEEP") printf 'sleep\n' >>"$LOG/actions" ;;
      "svc usb setScreenUnlockedFunctions rndis,adb")
        printf 'screen rndis,adb\n' >>"$LOG/actions"
        ;;
      "svc usb setFunctions")
        printf 'charging\n' >>"$LOG/actions"
        printf 'adb\n' >"$LOG/usb"
        ;;
      "svc usb setFunctions mtp")
        printf 'setFunctions mtp\n' >>"$LOG/actions"
        if [ -f "$LOG/fail_once" ]; then
          rm -f "$LOG/fail_once"
          exit 137
        fi
        printf 'mtp,adb\n' >"$LOG/usb"
        ;;
    esac
    ;;
esac
"""

NET_CHECK = r"""
printf 'net-check\n' >>"$LOG/actions"
printf 'curl:    https://example.com = %s\n' "$(cat "$LOG/health_text")"
exit "$(cat "$LOG/health_rc")"
"""

UNLOCK = r"""
printf 'unlock\n' >>"$LOG/actions"
# Unlocking is what makes the phone apply the screen-unlocked functions.
printf 'rndis,adb\n' >"$LOG/usb"
"""

TETHER_CHECK = r"""
printf 'tether-check\n' >>"$LOG/actions"
grep -q rndis "$LOG/usb"
"""

BROKEN_CHECK = """printf 'tether-check\\n' >>"$LOG/actions"
exit 1
"""


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_full_cycle", 7),
    ShellCase("2", "test_case_02_health_passes", 2),
    ShellCase("3", "test_case_03_retry_after_abort", 4),
    ShellCase("4", "test_case_04_already_off", 4),
    ShellCase("5", "test_case_05_unhealthy_restore", 2),
    ShellCase("6", "test_case_06_no_confirmation", 3),
    ShellCase("7", "test_case_07_no_phone", 2),
    ShellCase("8", "test_case_08_help", 1),
)

SHELL_ASSERTIONS = 25


class TetherCycleCase(Case):
    """The tether-cycle sandbox: adb, net-check, phone-unlock and tether-check."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.install_answers(self.sandbox, "adb")
        self.sandbox.answer("adb", ADB)
        for name, answer in (
            ("net-check", NET_CHECK),
            ("phone-state", PHONE_STATE),
            ("phone-unlock", UNLOCK),
            ("phone-usb-tether-check", TETHER_CHECK),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)
        self.broken_check = self.sandbox.root / "broken-check"
        self.sandbox.write_script(self.broken_check, f"#!{BASH}\n{BROKEN_CHECK}")
        self.sandbox.env.update(
            {
                "PHONE_ADB_MDNS": "0",
                "PHONE_NET_CHECK": str(self.sandbox.stub_path / "net-check"),
                "PHONE_UNLOCK": str(self.sandbox.stub_path / "phone-unlock"),
                "PHONE_TETHER_CHECK": str(
                    self.sandbox.stub_path / "phone-usb-tether-check"
                ),
                "PHONE_DISABLE_TRIES": "5",
                "PHONE_RESTORE_TRIES": "1",
                "PHONE_RESTORE_WAIT": "0",
            }
        )

    def run_command(self, *args: str, new_session: bool = False) -> Run:
        return self.sandbox.run_command(
            "phone-tether-cycle", *args, new_session=new_session
        )

    def fresh_state(self) -> None:
        self.sandbox.write_log(
            "devices", "List of devices attached\nXPLO2EEA0001541\tdevice\n"
        )
        self.sandbox.write_log("usb", "rndis,adb\n")
        self.sandbox.write_log("keyguard", "true\n")
        self.sandbox.write_log("health_text", "200")
        self.sandbox.write_log("health_rc", "0")
        for name in ("actions", "fail_once"):
            self.sandbox.remove_log(name)
        self.sandbox.env["PHONE_TETHER_CHECK"] = str(
            self.sandbox.stub_path / "phone-usb-tether-check"
        )

    def assert_at_least(self, actual: int, minimum: int, description: str) -> None:
        """The shell suite's ``grep -c … -ge N``."""
        self.checks += 1
        if actual < minimum:
            self.fail(
                f"{description}\n  expected at least {minimum}\n  actual: {actual}"
            )

    # -- 1 -------------------------------------------------------------
    def test_case_01_full_cycle(self) -> None:
        self.fresh_state()
        self.sandbox.write_log("health_text", "000")
        self.sandbox.write_log("health_rc", "1")
        run = self.run_command("--yes")
        actions = self.sandbox.read_log("actions")
        self.assert_exit(run, 0, "cycle exits 0 when restored")
        order = [
            line
            for line in actions.splitlines()
            if re.search(
                r"setFunctions mtp|net-check|screen rndis,adb|charging|sleep|unlock|"
                r"tether-check",
                line,
            )
        ]
        self.assert_equal(
            " ".join(order) + " ",
            "setFunctions mtp net-check screen rndis,adb charging sleep unlock "
            "tether-check ",
            "disables, checks, then locks, unlocks and verifies in that order",
        )
        self.assert_contains(run, "disabling USB tethering", "reports the disable")
        self.assert_contains(
            run,
            "curl:    https://example.com = 000",
            "shows the health check output",
        )
        self.assert_contains(run, "health check exit 1", "reports the failed health")
        self.assert_contains(
            run,
            "had no internet while tethering was off",
            "explains the expected outage",
        )
        self.assert_contains(run, "route healthy", "reports a healthy route")

    # -- 2 -------------------------------------------------------------
    def test_case_02_health_passes(self) -> None:
        self.fresh_state()
        run = self.run_command("--yes")
        self.assert_exit(run, 0, "cycle exits 0 when health passes")
        self.assert_contains(
            run,
            "kept internet while tethering was off",
            "reports the surviving route",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_retry_after_abort(self) -> None:
        self.fresh_state()
        self.sandbox.touch_log("fail_once")
        run = self.run_command("--yes")
        actions = self.sandbox.read_log("actions")
        self.assert_exit(run, 0, "survives an adb abort during disable")
        self.assert_at_least(
            actions.count("setFunctions mtp"), 2, "reissues the setter"
        )
        self.assert_text_contains(actions, "net-check", "health check still runs")
        self.assert_contains(run, "route healthy", "tether is healthy afterwards")

    # -- 4 -------------------------------------------------------------
    def test_case_04_already_off(self) -> None:
        self.fresh_state()
        self.sandbox.write_log("usb", "mtp,adb\n")
        run = self.run_command("--yes")
        actions = self.sandbox.read_log("actions")
        self.assert_exit(run, 0, "cycle exits 0 when already off")
        self.assert_text_absent(
            actions, "setFunctions mtp", "does not disable an already-off tether"
        )
        self.assert_text_contains(actions, "unlock", "still restores the tether")
        self.assert_text_contains(actions, "tether-check", "still verifies the tether")

    # -- 5 -------------------------------------------------------------
    def test_case_05_unhealthy_restore(self) -> None:
        self.fresh_state()
        self.sandbox.env["PHONE_TETHER_CHECK"] = str(self.broken_check)
        run = self.run_command("--yes")
        self.assert_exit(run, 1, "unhealthy restore exits 1")
        self.assert_contains(
            run, "could not restore USB tethering", "explains the failed restore"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_no_confirmation(self) -> None:
        self.fresh_state()
        run = self.run_command(new_session=True)
        self.assert_exit(run, 1, "no confirmation exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "no confirmation changes nothing"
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
