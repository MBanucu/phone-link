"""phone-usb-tether-default, case for case with phone-usb-tether-default.test.sh.

The shell suite this replaced (removed in #143) proved that ``--check`` reports
the two USB knobs without changing either, that applying the default sets the
current functions and the screen-unlocked functions, that a charging-only phone
gets both, that an adb abort while re-enumerating the gadget is retried, and
that a setter which never takes effect is an error.  ``CASES`` names each
numbered section and its assertion count.

The adb answer is local because this command reads ``sys.usb.config`` and
``dumpsys usb`` and writes the ``svc usb`` functions: the shared adb answer
handles the Wi-Fi and proxy phones, not this one.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import Case, Run

ADB = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
case "${args[0]:-}" in
  devices) cat "$LOG/devices" ;;
  shell)
    args=("${args[@]:1}")
    case "${args[0]:-}" in
      getprop) cat "$LOG/usbconfig" ;;
      dumpsys) printf '        screen_unlocked_functions=%s\n' "$(cat "$LOG/screen")" ;;
      svc)
        case "${args[2]:-}" in
          getFunctions) cat "$LOG/functions" ;;
          setFunctions)
            printf 'setFunctions %s\n' "${args[3]:-}" >>"$LOG/actions"
            if [ -f "$LOG/fail_once" ]; then
              rm -f "$LOG/fail_once"
              exit 137
            fi
            printf 'rndis,adb\n' >"$LOG/usbconfig"
            ;;
          setScreenUnlockedFunctions)
            printf 'setScreenUnlockedFunctions %s\n' "${args[3]:-}" >>"$LOG/actions"
            printf 'RNDIS\n' >"$LOG/screen"
            ;;
        esac
        ;;
    esac
    ;;
esac
"""

# The setters accept the call and change nothing; the read-back stays charging.
NOOP = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
case "${args[0]:-}" in
  devices) cat "$LOG/devices" ;;
  shell)
    args=("${args[@]:1}")
    case "${args[0]:-}" in
      getprop) cat "$LOG/usbconfig" ;;
      dumpsys) printf '        screen_unlocked_functions=RNDIS\n' ;;
      svc)
        case "${args[2]:-}" in
          getFunctions) cat "$LOG/functions" ;;
        esac
        ;;
    esac
    ;;
esac
"""


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_check_default", 4),
    ShellCase("2", "test_case_02_check_charging", 3),
    ShellCase("3", "test_case_03_apply_charging", 4),
    ShellCase("4", "test_case_04_default_only", 3),
    ShellCase("5b", "test_case_05b_retry_after_abort", 3),
    ShellCase("5", "test_case_05_unapplied_setter", 2),
    ShellCase("6", "test_case_06_no_phone", 2),
    ShellCase("7", "test_case_07_help", 1),
)

SHELL_ASSERTIONS = 22


class UsbTetherDefaultCase(Case):
    """The usb-tether-default sandbox: one adb phone and its USB state files."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.install_answers(self.sandbox, "adb")
        self.sandbox.answer("adb", ADB)
        self.sandbox.env.update({"PHONE_ADB_MDNS": "0", "PHONE_TETHER_TRIES": "1"})

    def run_command(self, *args: str) -> Run:
        return self.sandbox.run_command("phone-usb-tether-default", *args)

    def reset_state(
        self,
        *,
        functions: str = "rndis",
        config: str = "rndis,adb",
        screen: str = "RNDIS",
    ) -> None:
        self.sandbox.write_log(
            "devices", "List of devices attached\nXPLO2EEA0001541\tdevice\n"
        )
        self.sandbox.write_log("functions", f"{functions}\n")
        self.sandbox.write_log("usbconfig", f"{config}\n")
        self.sandbox.write_log("screen", f"{screen}\n")
        self.sandbox.remove_log("actions")

    def assert_at_least(self, actual: int, minimum: int, description: str) -> None:
        """The shell suite's ``grep -c … -ge N``."""
        self.checks += 1
        if actual < minimum:
            self.fail(
                f"{description}\n  expected at least {minimum}\n  actual: {actual}"
            )

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_default(self) -> None:
        self.reset_state()
        run = self.run_command("--check")
        self.assert_exit(run, 0, "--check exits 0 when already default")
        self.assert_contains(run, "current:  rndis,adb", "reports current functions")
        self.assert_contains(run, "default:  RNDIS", "reports the unlocked default")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_charging(self) -> None:
        self.reset_state(functions="none", config="adb")
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check exits 1 when tethering is off")
        self.assert_contains(
            run,
            "verdict:  USB tethering is not the default USB action",
            "verdict says not default",
        )
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "failed --check changes nothing"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_apply_charging(self) -> None:
        self.reset_state(functions="none", config="adb", screen="none")
        run = self.run_command()
        actions = self.sandbox.read_log("actions")
        self.assert_exit(run, 0, "apply exits 0")
        self.assert_text_contains(
            actions, "setFunctions rndis,adb", "sets the functions"
        )
        self.assert_text_contains(
            actions, "setScreenUnlockedFunctions rndis,adb", "sets the default action"
        )
        self.assert_contains(
            run, "USB tethering is now the default USB action", "reports success"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_default_only(self) -> None:
        self.reset_state(functions="maybe", screen="none")
        run = self.run_command()
        actions = self.sandbox.read_log("actions")
        self.assert_exit(run, 0, "apply with tether up exits 0")
        self.assert_text_absent(actions, "setFunctions", "leaves the current functions")
        self.assert_text_contains(
            actions, "setScreenUnlockedFunctions rndis,adb", "sets the default action"
        )

    # -- 5b ------------------------------------------------------------
    def test_case_05b_retry_after_abort(self) -> None:
        self.reset_state(functions="none", config="adb", screen="none")
        self.sandbox.touch_log("fail_once")
        run = self.run_command()
        self.assert_exit(run, 0, "survives an adb abort while setting the tether")
        self.assert_contains(
            run, "USB tethering is now the default USB action", "reports success"
        )
        self.assert_at_least(
            self.sandbox.read_log("actions").count("setFunctions rndis,adb"),
            2,
            "reissues the setter",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_unapplied_setter(self) -> None:
        self.reset_state(functions="none", config="adb")
        self.sandbox.answer("adb", NOOP)
        run = self.run_command()
        self.assert_exit(run, 1, "unapplied setter exits 1")
        self.assert_contains(run, "did not become current", "explains the failure")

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
        self.assertEqual(len(CASES), 8)
        self.assertEqual(len({case.section for case in CASES}), 8)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
