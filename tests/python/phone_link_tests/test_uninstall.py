"""phone-link-uninstall, case for case with phone-link-uninstall.test.sh.

The shell suite this replaced proved that --check only reports, that a profile
still declared in configuration is refused, that a confirmed run stops the
units, brings the AP down, deletes the profile and clears the cache while
keeping the secrets, and that --keep-cache and the missing-profile path do
nothing extra.  nmcli, systemctl, id and sudo are local stubs; no phone, no
root and no NetworkManager are involved.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from .harness import BASH, BIN, Case


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_check_reports_only", 5),
    ShellCase("2", "test_case_02_declared_profile_refused", 3),
    ShellCase("3", "test_case_03_confirmed_uninstall", 11),
    ShellCase("4", "test_case_04_keep_cache", 2),
    ShellCase("5", "test_case_05_missing_profile", 2),
    ShellCase("6", "test_case_06_without_yes_refuses", 2),
    ShellCase("7", "test_case_07_help", 1),
)

SHELL_ASSERTIONS = 26

NMCLI = r"""
case "$*" in
  "-t -f NAME con show") cat "$LOG/names" ;;
  "-t -f NAME,DEVICE con show --active") cat "$LOG/active" ;;
  "connection down "*)
    printf '%s\n' "$*" >>"$LOG/actions"
    : >"$LOG/active"
    ;;
  "connection delete "*)
    printf '%s\n' "$*" >>"$LOG/actions"
    : >"$LOG/names"
    ;;
  "connection reload") printf '%s\n' "$*" >>"$LOG/actions" ;;
esac
"""

SYSTEMCTL = r"""
printf '%s\n' "$*" >>"$LOG/actions"
"""

ID = r"""
printf '0\n'
"""

SUDO = r"""
exec "$@"
"""


class UninstallCase(Case):
    """The uninstall sandbox: nmcli/systemctl stubs, a cache and secrets."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env["PHONE_NM_SYSTEM_CONNECTIONS"] = str(
            self.sandbox.root / "etc-connections"
        )
        self.sandbox.env["PHONE_NM_RUN_CONNECTIONS"] = str(
            self.sandbox.root / "run-connections"
        )
        self.sandbox.env["PHONE_APK_CACHE"] = str(self.sandbox.cache)
        self.sandbox.env["PHONE_AP_DECLARATIVE"] = str(self.sandbox.log / "ap-profile")
        for path in (
            Path(self.sandbox.env["PHONE_APK_CACHE"]),
            Path(self.sandbox.env["PHONE_NM_SYSTEM_CONNECTIONS"]),
            Path(self.sandbox.env["PHONE_NM_RUN_CONNECTIONS"]),
        ):
            path.mkdir(parents=True, exist_ok=True)
        self.sandbox.secrets(
            "PHONE_SOCKS_PASS=pass\nPHONE_PIN=1234\nPHONE_AP_PASS=ap-secret\n"
        )
        (Path(self.sandbox.env["PHONE_APK_CACHE"]) / "proxy.apk").write_text(
            "apk\n", encoding="utf-8"
        )
        for name, body in (
            ("nmcli", NMCLI),
            ("systemctl", SYSTEMCTL),
            ("id", ID),
            ("sudo", SUDO),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, body)

    def apk(self) -> Path:
        return Path(self.sandbox.env["PHONE_APK_CACHE"]) / "proxy.apk"

    def run_uninstall(self, *args: str):
        # An empty stdin makes the confirmation path see no terminal, which is
        # the non-interactive refusal the shell suite tested.
        return self.sandbox.execute(
            [BASH, str(BIN / "phone-link-uninstall"), *args], stdin=""
        )

    # -- 1 -------------------------------------------------------------
    def test_case_01_check_reports_only(self) -> None:
        self.sandbox.write_log("names", "phonelink\nother\n")
        self.sandbox.write_log("active", "phonelink:wlp110s0\n")
        self.sandbox.write_log("ap-profile", "phonelink\n")
        self.sandbox.remove_log("actions")
        run = self.run_uninstall("--check")
        self.assert_exit(run, 0, "--check exits 0")
        self.assert_contains(
            run,
            "phonelink exists and is active on wlp110s0",
            "reports the active profile",
        )
        self.assert_contains(run, "still declares", "reports the declaration")
        self.assert_equal(
            ("cache " in run.output, self.apk().is_file()),
            (True, True),
            "reports the cache",
        )
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_declared_profile_refused(self) -> None:
        self.sandbox.write_log("names", "phonelink\nother\n")
        self.sandbox.write_log("active", "phonelink:wlp110s0\n")
        self.sandbox.write_log("ap-profile", "phonelink\n")
        self.sandbox.remove_log("actions")
        run = self.run_uninstall("--yes")
        self.assert_exit(run, 1, "declared uninstall exits 1")
        self.assert_contains(
            run,
            "remove it from configuration.nix",
            "explains the declarative guard",
        )
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "declared uninstall changes nothing",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_confirmed_uninstall(self) -> None:
        self.sandbox.remove_log("ap-profile")
        self.sandbox.write_log("names", "phonelink\nother\n")
        self.sandbox.write_log("active", "phonelink:wlp110s0\n")
        self.sandbox.remove_log("actions")
        run = self.run_uninstall("--yes")
        self.assert_exit(run, 0, "uninstall exits 0")
        actions = self.sandbox.read_log("actions")
        for unit in (
            "phone-tun-toggle.timer",
            "phone-tun-toggle.service",
            "phone-tun.service",
        ):
            self.assert_log_line(actions, f"stop {unit}", f"stops {unit}")
        self.assert_log_line(actions, "connection down phonelink", "brings the AP down")
        self.assert_log_line(
            actions, "connection delete phonelink", "deletes the profile"
        )
        self.assert_equal(
            self.sandbox.read_log("names"), "", "profile is gone afterwards"
        )
        self.assert_equal(
            Path(self.sandbox.env["PHONE_APK_CACHE"]).exists(),
            False,
            "cache is gone",
        )
        self.assert_equal(
            Path(self.sandbox.env["PHONE_SECRETS"]).is_file(),
            True,
            "keeps the secrets file",
        )
        self.assert_contains(run, "kept ", "prints the kept secrets")
        self.assert_contains(run, "phone-wifi-forget", "prints the phone-side steps")

    # -- 4 -------------------------------------------------------------
    def test_case_04_keep_cache(self) -> None:
        Path(self.sandbox.env["PHONE_APK_CACHE"]).mkdir(parents=True, exist_ok=True)
        self.apk().write_text("apk\n", encoding="utf-8")
        self.sandbox.write_log("names", "phonelink\n")
        self.sandbox.write_log("active", "")
        self.sandbox.remove_log("actions")
        run = self.run_uninstall("--yes", "--keep-cache")
        self.assert_exit(run, 0, "--keep-cache exits 0")
        self.assert_equal(self.apk().is_file(), True, "keeps the cache")

    # -- 5 -------------------------------------------------------------
    def test_case_05_missing_profile(self) -> None:
        self.sandbox.write_log("names", "")
        self.sandbox.remove_log("actions")
        run = self.run_uninstall("--yes")
        self.assert_exit(run, 0, "missing profile exits 0")
        self.assert_equal(
            "connection delete" in self.sandbox.read_log("actions"),
            False,
            "missing profile deletes nothing",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_without_yes_refuses(self) -> None:
        self.sandbox.write_log("names", "phonelink\n")
        self.sandbox.remove_log("actions")
        run = self.run_uninstall()
        self.assert_exit(run, 1, "no --yes exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "no --yes changes nothing"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_help(self) -> None:
        run = self.run_uninstall("--help")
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
        self.assertEqual(len(CASES), 7)
        self.assertEqual(len({case.section for case in CASES}), 7)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
