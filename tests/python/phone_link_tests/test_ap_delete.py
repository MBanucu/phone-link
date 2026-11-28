"""phone-ap-delete, case for case with phone-ap-delete.test.sh.

The shell suite this replaced proved that ``--check`` is read-only and names an
active profile, ``--yes`` downs then deletes it, an inactive profile is deleted
without a down, a missing profile is a no-op, a non-interactive run without
``--yes`` refuses, a declarative profile is reported, and ``--help`` exits 0.
``CASES`` names each numbered section and its assertion count.

nmcli, id and sudo are local answers: the command reads the saved names, the
active device and then mutates only the one profile.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from .harness import Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_check_active", 3),
    ShellCase("2", "test_case_02_yes_active", 4),
    ShellCase("3", "test_case_03_inactive", 3),
    ShellCase("4", "test_case_04_missing", 2),
    ShellCase("5", "test_case_05_without_yes", 2),
    ShellCase("6", "test_case_06_declarative_check", 3),
    ShellCase("7", "test_case_07_help", 1),
)

SHELL_ASSERTIONS = 18

NMCLI = r"""
case "$*" in
  "-t -f NAME con show") cat "$LOG/names" ;;
  "-t -f NAME,DEVICE con show --active") cat "$LOG/active" ;;
  "connection down "*) printf '%s\n' "$*" >>"$LOG/actions" ;;
  "connection delete "*)
    printf '%s\n' "$*" >>"$LOG/actions"
    : >"$LOG/names"
    ;;
esac
"""


class ApDeleteCase(Case):
    """The delete-command sandbox: nmcli, id and sudo."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.stub("nmcli")
        self.sandbox.answer("nmcli", NMCLI)
        self.sandbox.stub("id")
        self.sandbox.answer("id", "printf '0\\n'\n")
        self.sandbox.stub("sudo")
        self.sandbox.answer("sudo", 'exec "$@"\n')

    def run_delete(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command("phone-ap-delete", *args, env=env)

    def state(self, names: str, active: str = "") -> None:
        self.sandbox.write_log("names", names)
        self.sandbox.write_log("active", active)
        self.sandbox.remove_log("actions")

    def actions(self) -> str:
        return self.sandbox.read_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_active(self) -> None:
        self.state("phonelink\nother\n", "phonelink:wlp110s0\n")
        run = self.run_delete("--check")
        self.assert_exit(run, 0, "--check exits 0")
        self.assert_contains(
            run,
            "phonelink exists and is active on wlp110s0",
            "reports the active profile",
        )
        self.assert_equal(self.actions(), "", "--check changes nothing")

    # -- 2 -------------------------------------------------------------
    def test_case_02_yes_active(self) -> None:
        self.state("phonelink\nother\n", "phonelink:wlp110s0\n")
        run = self.run_delete("--yes")
        self.assert_exit(run, 0, "delete exits 0")
        self.assert_log_line(
            self.actions(), "connection down phonelink", "brings the AP down"
        )
        self.assert_log_line(
            self.actions(), "connection delete phonelink", "deletes the profile"
        )
        self.assert_equal(
            self.sandbox.read_log("names"), "", "profile is gone afterwards"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_inactive(self) -> None:
        self.state("phonelink\n")
        run = self.run_delete("--yes")
        self.assert_exit(run, 0, "inactive delete exits 0")
        self.assert_text_absent(
            self.actions(), "connection down", "inactive profile is not downed"
        )
        self.assert_log_line(
            self.actions(), "connection delete phonelink", "inactive profile is deleted"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_missing(self) -> None:
        self.state("")
        run = self.run_delete()
        self.assert_exit(run, 0, "missing profile exits 0")
        self.assert_equal(self.actions(), "", "missing profile runs nothing")

    # -- 5 -------------------------------------------------------------
    def test_case_05_without_yes(self) -> None:
        self.state("phonelink\n")
        run = self.run_delete()
        self.assert_exit(run, 1, "no --yes exits 1")
        self.assert_equal(self.actions(), "", "no --yes deletes nothing")

    # -- 6 -------------------------------------------------------------
    def test_case_06_declarative_check(self) -> None:
        self.sandbox.write_file(
            Path(self.sandbox.env["PHONE_AP_DECLARATIVE"]), "phonelink\n"
        )
        self.state("phonelink\n")
        run = self.run_delete("--check")
        self.assert_exit(run, 0, "declarative --check exits 0")
        self.assert_contains(
            run, "declared by phoneLink.ap", "reports the declarative owner"
        )
        self.assert_equal(self.actions(), "", "declarative --check changes nothing")

    # -- 7 -------------------------------------------------------------
    def test_case_07_help(self) -> None:
        run = self.run_delete("--help")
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
            {case.test for case in CASES}, names, "CASES and the test methods disagree"
        )
        self.assertEqual(len(CASES), 7)
        self.assertEqual(len({case.section for case in CASES}), 7)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
