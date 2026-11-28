"""phone-reboot-unlock, case for case with phone-reboot-unlock.test.sh.

The shell suite this replaced (removed in #143) proved that ``--yes`` reboots,
waits for the new device and for Android to finish booting, and then unlocks;
that a slow boot is waited out rather than checked once; that a missing
confirmation reboots nothing; and that a phone which never finishes booting
times out with an explanation.  ``CASES`` names each numbered section and its
assertion count.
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
  reboot)
    printf 'reboot\n' >>"$LOG/actions"
    printf 'new-boot-id\n' >"$LOG/boot_id"
    : >"$LOG/online"
    if [ ! -f "$LOG/no_boot" ]; then
      ( sleep "$(cat "$LOG/boot_delay" 2>/dev/null || echo 1)"; : >"$LOG/booted" ) &
    fi
    ;;
  get-state)
    if [ -f "$LOG/online" ]; then
      printf 'device\n'
    else
      printf 'unknown\n'
      exit 1
    fi
    ;;
  shell)
    args=("${args[@]:1}")
    case "${args[0]:-}" in
      getprop)
        if [ "${args[1]:-}" = sys.boot_completed ] && [ -f "$LOG/booted" ]; then
          printf '1\n'
        else
          printf '0\n'
        fi
        ;;
      cat) cat "$LOG/boot_id" ;;
    esac
    ;;
esac
"""

UNLOCK = r"""
printf 'unlock\n' >>"$LOG/actions"
"""


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_reboot_unlock", 5),
    ShellCase("2", "test_case_02_slow_boot", 2),
    ShellCase("3", "test_case_03_no_confirmation", 3),
    ShellCase("4", "test_case_04_boot_timeout", 2),
    ShellCase("5", "test_case_05_no_phone", 2),
    ShellCase("6", "test_case_06_help", 1),
)

SHELL_ASSERTIONS = 15


class RebootUnlockCase(Case):
    """The reboot-unlock sandbox: adb whose boot completes and phone-unlock."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.install_answers(self.sandbox, "adb")
        self.sandbox.answer("adb", ADB)
        self.sandbox.stub("phone-unlock")
        self.sandbox.answer("phone-unlock", UNLOCK)
        self.sandbox.env.update({"PHONE_ADB_MDNS": "0", "PHONE_REBOOT_POLL": "1"})

    def run_command(
        self, *args: str, timeout: str = "3", new_session: bool = False
    ) -> Run:
        return self.sandbox.run_command(
            "phone-reboot-unlock",
            *args,
            env={"PHONE_REBOOT_TIMEOUT": timeout},
            new_session=new_session,
        )

    def fresh_state(self) -> None:
        self.sandbox.write_log(
            "devices", "List of devices attached\nXPLO2EEA0001541\tdevice\n"
        )
        self.sandbox.write_log("boot_id", "old-boot-id\n")
        for name in ("actions", "online", "booted", "no_boot", "boot_delay"):
            self.sandbox.remove_log(name)

    # -- 1 -------------------------------------------------------------
    def test_case_01_reboot_unlock(self) -> None:
        self.fresh_state()
        run = self.run_command("--yes")
        actions = self.sandbox.read_log("actions")
        self.assert_exit(run, 0, "reboot exits 0")
        self.assert_text_contains(actions, "reboot", "phone rebooted")
        self.assert_text_contains(actions, "unlock", "phone unlocked")
        self.assert_contains(run, "rebooting XPLO2EEA0001541", "reports the reboot")
        self.assert_contains(run, "phone rebooted and unlocked", "reports completion")

    # -- 2 -------------------------------------------------------------
    def test_case_02_slow_boot(self) -> None:
        self.fresh_state()
        self.sandbox.write_log("boot_delay", "2\n")
        run = self.run_command("--yes", timeout="10")
        self.assert_exit(run, 0, "waits for a slow boot")
        self.assert_text_contains(
            self.sandbox.read_log("actions"), "unlock", "slow boot still unlocks"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_no_confirmation(self) -> None:
        self.fresh_state()
        run = self.run_command(new_session=True)
        self.assert_exit(run, 1, "no confirmation exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "no confirmation reboots nothing"
        )
        self.assert_contains(run, "aborted", "abort is explained")

    # -- 4 -------------------------------------------------------------
    def test_case_04_boot_timeout(self) -> None:
        self.fresh_state()
        self.sandbox.touch_log("no_boot")
        run = self.run_command("--yes", timeout="2")
        self.assert_exit(run, 1, "boot timeout exits 1")
        self.assert_contains(run, "did not finish booting", "timeout is explained")

    # -- 5 -------------------------------------------------------------
    def test_case_05_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command("--yes")
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "no phone message")

    # -- 6 -------------------------------------------------------------
    def test_case_06_help(self) -> None:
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
        self.assertEqual(len(CASES), 6)
        self.assertEqual(len({case.section for case in CASES}), 6)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
