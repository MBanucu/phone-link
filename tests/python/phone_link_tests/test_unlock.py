"""phone-unlock, case for case with phone-unlock.test.sh.

The shell suite this replaced (removed in #143) proved that ``--check`` is
read-only and fails while the phone is locked or asleep, that a wrong PIN is
typed, retried three times and leaves the keyguard up, that the right PIN wakes
the panel, swipes it up, types the PIN and is verified, and that the PIN can
come from the root-only secrets file instead of the environment.  ``CASES``
names each numbered section and its assertion count.

The PIN here is a fake: the suite keeps the shell original's 2468 and 0000 and
never reads a real secret.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import Case, Run

PIN = "2468"
WRONG_PIN = "0000"

ADB = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
screen() { cat "$LOG/screen" 2>/dev/null || printf 'on\n'; }
case "${args[0]:-}" in
  devices) printf 'List of devices attached\nXPLO2EEA0001541\tdevice\n' ;;
  shell)
    args=("${args[@]:1}")
    case "${args[0]:-}" in
      wm)
        printf '%s\n' "${args[*]}" >>"$LOG/wm.log"
        printf 'Physical size: 1440x3200\n'
        ;;
      dumpsys)
        printf '  showing=%s\n' "$(cat "$LOG/keyguard")"
        if [ "$(screen)" = off ]; then
          printf '  screenState=SCREEN_STATE_OFF\n  interactiveState=INTERACTIVE_STATE_SLEEP\n'
        else
          printf '  screenState=SCREEN_STATE_ON\n  interactiveState=INTERACTIVE_STATE_AWAKE\n'
        fi
        ;;
      input)
        args=("${args[@]:1}")
        printf '%s\n' "${args[*]}" >>"$LOG/input.log"
        if [ "${args[0]:-}" = keyevent ] && [ "${args[1]:-}" = KEYCODE_WAKEUP ]; then
          printf 'on\n' >"$LOG/screen"
        fi
        if [ "${args[0]:-}" = text ] && [ "${args[1]:-}" = "2468" ]; then
          printf 'false\n' >"$LOG/keyguard"
        fi
        ;;
      *) : ;;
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
    ShellCase("1", "test_case_01_check_locked", 3),
    ShellCase("2", "test_case_02_wrong_pin", 4),
    ShellCase("3", "test_case_03_right_pin", 7),
    ShellCase("4", "test_case_04_already_unlocked", 2),
    ShellCase("5", "test_case_05_asleep", 6),
    ShellCase("6", "test_case_06_retries_wrong_pin", 2),
    ShellCase("7", "test_case_07_pin_from_secrets", 1),
)

SHELL_ASSERTIONS = 25


class UnlockCase(Case):
    """The unlock sandbox: an adb phone whose keyguard the PIN clears."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.install_answers(self.sandbox, "adb")
        self.sandbox.answer("adb", ADB)
        self.sandbox.secrets("PHONE_SOCKS_PASS=unused\n")
        self.sandbox.env.update({"PHONE_ADB_MDNS": "0", "PHONE_UNLOCK_POLL": "0"})

    def run_command(self, *args: str, pin: str | None = None) -> Run:
        env = {"PHONE_PIN": pin} if pin is not None else None
        return self.sandbox.run_command("phone-unlock", *args, env=env)

    def locked(self, showing: bool) -> None:
        self.sandbox.write_log("keyguard", "true\n" if showing else "false\n")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_locked(self) -> None:
        self.locked(True)
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check exits 1 while locked")
        self.assert_contains(run, "phone is locked", "--check says the phone is locked")
        self.assert_equal(
            self.sandbox.read_log("input.log"), "", "--check sends no input"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_wrong_pin(self) -> None:
        self.locked(True)
        run = self.run_command(pin=WRONG_PIN)
        self.assert_exit(run, 1, "wrong PIN exits 1")
        self.assert_equal(
            self.sandbox.read_log("keyguard").strip(),
            "true",
            "wrong PIN leaves the phone locked",
        )
        self.assert_text_contains(
            self.sandbox.read_log("input.log"),
            f"text {WRONG_PIN}",
            "wrong PIN is typed",
        )
        self.assert_contains(run, "still locked", "wrong PIN reports the failure")

    # -- 3 -------------------------------------------------------------
    def test_case_03_right_pin(self) -> None:
        self.locked(True)
        run = self.run_command(pin=PIN)
        input_log = self.sandbox.read_log("input.log")
        self.assert_exit(run, 0, "correct PIN exits 0")
        self.assert_equal(
            self.sandbox.read_log("keyguard").strip(),
            "false",
            "correct PIN unlocks the phone",
        )
        for want in (
            "KEYCODE_WAKEUP",
            "swipe 720 2496 720 704 250",
            f"text {PIN}",
            "KEYCODE_ENTER",
        ):
            self.assert_text_contains(input_log, want, f"input sequence has: {want}")
        self.assert_contains(run, "unlocked", "unlock is confirmed")

    # -- 4 -------------------------------------------------------------
    def test_case_04_already_unlocked(self) -> None:
        self.locked(False)
        run = self.run_command()
        self.assert_exit(run, 0, "already unlocked exits 0")
        self.assert_equal(
            self.sandbox.read_log("input.log"),
            "",
            "already unlocked sends no input",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_asleep(self) -> None:
        self.locked(False)
        self.sandbox.write_log("screen", "off\n")
        run = self.run_command("--check")
        self.assert_exit(run, 1, "--check exits 1 while asleep")
        self.assert_contains(run, "phone is asleep", "--check says the phone is asleep")
        self.assert_equal(
            self.sandbox.read_log("input.log"),
            "",
            "--check sends no input while asleep",
        )
        run = self.run_command(pin=PIN)
        self.assert_exit(run, 0, "a sleeping phone is woken and unlocked")
        self.assert_equal(
            self.sandbox.read_log("screen").strip(),
            "on",
            "the screen is left awake",
        )
        self.assert_text_contains(
            self.sandbox.read_log("input.log"),
            "KEYCODE_WAKEUP",
            "the wake key is sent",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_retries_wrong_pin(self) -> None:
        self.locked(True)
        self.sandbox.write_log("screen", "on\n")
        run = self.run_command(pin=WRONG_PIN)
        self.assert_exit(run, 1, "repeated wrong PIN exits 1")
        self.assert_equal(
            str(self.sandbox.read_log("input.log").count(f"text {WRONG_PIN}")),
            "3",
            "a wrong PIN is retried three times",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_pin_from_secrets(self) -> None:
        self.sandbox.secrets(f"PHONE_PIN={PIN}\n")
        self.locked(True)
        run = self.run_command()
        self.assert_exit(run, 0, "PIN from PHONE_SECRETS works")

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
