"""The doctor's repair suite, ported from phone-doctor-fix.test.sh.

``bin/phone-doctor-fix`` reads problems from a stub doctor and runs the fix
scripts a test puts on PATH, so no phone, systemd, network or root is involved.
The stubs and their answers live here: the doctor, the fix scripts that append
their name, and the installer that records its APK argument.
"""

from __future__ import annotations

import re
import unittest

from .harness import ROOT, Case, Run
from .test_doctor import ShellCase

CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_fix_01_clean", 2),
    ShellCase("2", "test_fix_02_dry_run", 5),
    ShellCase("3", "test_fix_03_order", 3),
    ShellCase("4", "test_fix_04_link_dependent_order", 2),
    ShellCase("5", "test_fix_05_manual_only", 4),
    ShellCase("6", "test_fix_06_failed_fix", 3),
    ShellCase("7", "test_fix_07_required", 6),
    ShellCase("8", "test_fix_08_proxy_request", 2),
    ShellCase("9", "test_fix_09_cached_apk", 2),
    ShellCase("10", "test_fix_10_missing_apk", 3),
    ShellCase("11", "test_fix_11_proxy_reinstall", 3),
    ShellCase("12", "test_fix_12_ap_profile", 2),
    ShellCase("13", "test_fix_13_doctor_selection", 3),
    ShellCase("14", "test_fix_14_help", 2),
)

SHELL_ASSERTIONS = 42

# The doctor stub prints the queued problems once, then reports clean.
DOCTOR = """\
[ "${1:-}" = "--analyze" ] || exit 2
if [ -s "$LOG/problems" ]; then
  cat "$LOG/problems"
  rm -f "$LOG/problems"
  exit 1
fi
exit 0
"""

PROXY_INSTALL = """\
printf 'phone-proxy-install %s\\n' "$*" >>"$LOG/actions"
"""


class DoctorFixCase(Case):
    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        # The sandbox names a stand-in APK for the doctor's own check; this
        # suite says which APK the fixer holds, as the shell suite did.
        self.sandbox.env.pop("PHONE_PROXY_APK", None)
        self.doctor = self.sandbox.bin / "phone-doctor"
        self.sandbox.stub("phone-doctor")
        self.sandbox.answer("phone-doctor", DOCTOR)
        self.sandbox.env["PHONE_DOCTOR"] = str(self.doctor)
        for name in (
            "phone-fix-forwarding",
            "phone-adb-wifi",
            "phone-unlock",
            "phone-proxy-start",
            "phone-proxy-setup",
            "phone-fix-apk",
            "phone-ap-create",
            "phone-ap-up",
            "phone-wifi-connect",
        ):
            self.make_stub(name)
        self.sandbox.stub("phone-proxy-install")
        self.sandbox.answer("phone-proxy-install", PROXY_INSTALL)
        self.sandbox.env["PHONE_APK_CACHE"] = str(self.sandbox.cache)
        (self.sandbox.cache / "com.tokyoxpa3.androidproxy-test.apk").write_text(
            "", encoding="utf-8"
        )

    def make_stub(self, name: str) -> None:
        """A fix script that records the name the fixer ran."""
        self.sandbox.stub(name)
        self.sandbox.answer(name, f'printf "%s\\n" {name} >>"$LOG/actions"')

    def fix(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command("phone-doctor-fix", *args, env=env)

    def problems(self, text: str) -> None:
        self.sandbox.write_log("problems", text)
        self.sandbox.remove_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_fix_01_clean(self) -> None:
        self.problems("")
        run = self.fix()
        self.assert_exit(run, 0, "clean setup exits 0")
        self.assert_contains(run, "nothing to fix", "says there is nothing to fix")

    # -- 2 -------------------------------------------------------------
    def test_fix_02_dry_run(self) -> None:
        self.problems("fail ip_forward 0\nwarn network_transport USB only\n")
        run = self.fix("--dry-run")
        self.assert_exit(run, 0, "dry run exits 0")
        self.assert_contains(run, "phone-fix-forwarding", "lists the forwarding fix")
        self.assert_contains(run, "phone-adb-wifi", "lists the adb over wi-fi fix")
        self.assert_equal(self.sandbox.read_log("actions"), "", "dry run runs nothing")
        self.assert_contains(
            run, "dry run: nothing applied", "says nothing was applied"
        )

    # -- 3 -------------------------------------------------------------
    def test_fix_03_order(self) -> None:
        self.problems("fail ip_forward 0\nwarn network_transport USB only\n")
        run = self.fix("--yes")
        self.assert_exit(run, 0, "applying fixes exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "phone-fix-forwarding\nphone-adb-wifi\n",
            "runs the fixes in order",
        )
        self.assert_contains(
            run, "all reported problems are fixed", "re-checks and reports clean"
        )

    # -- 4 -------------------------------------------------------------
    def test_fix_04_link_dependent_order(self) -> None:
        self.problems(
            "fail proxy_app x\n"
            "fail ap_address x\n"
            "fail phone_address x\n"
            "fail proxy_request x\n"
        )
        run = self.fix("--yes")
        self.assert_exit(run, 0, "applying link-dependent fixes exits 0")
        first_words = [
            line.split()[0]
            for line in self.sandbox.read_log("actions").splitlines()
            if line.split()
        ]
        self.assert_equal(
            " ".join(first_words) + " ",
            "phone-proxy-install phone-ap-up phone-wifi-connect phone-proxy-setup ",
            "starts the proxy after the AP and the link",
        )

    # -- 5 -------------------------------------------------------------
    def test_fix_05_manual_only(self) -> None:
        self.problems(
            "fail secrets /etc/phone-socks-secrets not readable (run with sudo)\n"
        )
        run = self.fix("--yes")
        self.assert_exit(run, 1, "manual-only problem exits 1")
        self.assert_contains(run, "manual:", "shows the manual section")
        self.assert_contains(run, "PHONE_SOCKS_PASS", "explains the secrets step")
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "manual-only runs no fix"
        )

    # -- 6 -------------------------------------------------------------
    def test_fix_06_failed_fix(self) -> None:
        self.problems("fail ip_forward 0\nwarn network_transport USB only\n")
        self.sandbox.answer("phone-fix-forwarding", "exit 1")
        run = self.fix("--yes")
        self.assert_exit(run, 0, "continues after a failed fix")
        self.assert_contains(
            run, "warning: the ip_forward fix failed", "warns about the failed fix"
        )
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "phone-adb-wifi",
            "still runs the next fix",
        )

    # -- 7 -------------------------------------------------------------
    def test_fix_07_required(self) -> None:
        self.problems("fail ip_forward 0\nwarn network_transport USB only\n")
        run = self.fix("--yes", "--required")
        self.assert_exit(run, 0, "--required exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "phone-fix-forwarding\n",
            "--required skips the warning",
        )
        self.assert_absent(
            run, r"no required problems to fix", "--required still had a fix"
        )

        self.problems("warn network_transport USB only\n")
        run = self.fix("--yes", "--required")
        self.assert_exit(run, 0, "warnings-only --required exits 0")
        self.assert_contains(
            run, "no required problems to fix", "warnings-only --required says so"
        )
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "warnings-only --required runs nothing",
        )

    # -- 8 -------------------------------------------------------------
    def test_fix_08_proxy_request(self) -> None:
        self.problems("fail proxy_request 192.168.77.232:1080 -> 000\n")
        run = self.fix("--yes", "--required")
        self.assert_exit(run, 0, "proxy_request fix exits 0")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "phone-proxy-setup",
            "uses phone-proxy-setup",
        )

    # -- 9 -------------------------------------------------------------
    def test_fix_09_cached_apk(self) -> None:
        self.problems("fail proxy_app com.tokyoxpa3.androidproxy not installed\n")
        fake = self.sandbox.root / "fake.apk"
        fake.write_text("", encoding="utf-8")
        run = self.fix("--yes", "--required", env={"PHONE_PROXY_APK": str(fake)})
        self.assert_exit(run, 0, "cached APK install exits 0")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            f"phone-proxy-install {fake}",
            "installs the cached APK",
        )

    # -- 10 ------------------------------------------------------------
    def test_fix_10_missing_apk(self) -> None:
        self.problems("fail apk_cache not downloaded (phone-proxy-install --release)\n")
        run = self.fix("--yes", "--required")
        self.assert_exit(run, 1, "a missing APK is not fixed by a script")
        self.assert_matches(
            run,
            r"apk_cache .*phone-proxy-install --release",
            "prints how to fetch it",
        )
        self.assert_equal(
            self.sandbox.read_log("actions"), "", "a manual step runs nothing"
        )

    # -- 11 ------------------------------------------------------------
    def test_fix_11_proxy_reinstall(self) -> None:
        self.problems("fail proxy_app org.phonelink.proxy not installed\n")
        run = self.fix("--yes", "--required")
        self.assert_exit(run, 0, "proxy reinstall exits 0")
        actions = self.sandbox.read_log("actions")
        self.assert_true(
            re.search(
                rf"^phone-proxy-install {re.escape(str(self.sandbox.cache))}/.*\.apk$",
                actions,
                re.MULTILINE,
            )
            is not None,
            "installs the APK the cache names\n"
            f"  expected an install from: {self.sandbox.cache}\n"
            f"  actions:\n{actions.rstrip() or '<empty>'}",
        )
        self.assert_text_absent(actions, "--fdroid", "does not download to repair")

    # -- 12 ------------------------------------------------------------
    def test_fix_12_ap_profile(self) -> None:
        self.problems("warn ap_profile phonelink missing (run phone-ap-create)\n")
        run = self.fix("--yes")
        self.assert_exit(run, 0, "ap_profile fix exits 0")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "phone-ap-create",
            "runs phone-ap-create",
        )

    # -- 13 ------------------------------------------------------------
    def test_fix_13_doctor_selection(self) -> None:
        run = self.fix("--which-doctor", env={"PHONE_DOCTOR": ""})
        self.assert_log_line(
            run.output,
            str(ROOT / "bin" / "phone-doctor"),
            "the checkout's doctor is chosen over the one on PATH",
        )

        run = self.fix("--which-doctor")
        self.assert_log_line(
            run.output,
            str(self.doctor),
            "PHONE_DOCTOR overrides it",
        )

        self.problems("")
        run = self.fix()
        self.assert_contains(run, f"doctor: {self.doctor}", "a run names its doctor")

    # -- 14 ------------------------------------------------------------
    def test_fix_14_help(self) -> None:
        run = self.fix("--help")
        self.assert_exit(run, 0, "--help exits 0")
        run = self.fix("--bogus")
        self.assert_exit(run, 1, "unknown argument exits 1")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        names = {name for name in dir(type(self)) if name.startswith("test_fix_")}
        self.assertEqual(
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 14)
        self.assertEqual(len({case.section for case in CASES}), 14)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
