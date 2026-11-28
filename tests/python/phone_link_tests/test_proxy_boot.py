"""``phone-proxy-boot``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-boot.test.sh`` (41 assertions),
removed in #137. The stub keeps the phone's state in files, so a fix is
visible to the next read exactly as it would be on a device.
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
    ShellCase("1", "test_case_01_full_boot_set", 5),
    ShellCase("2", "test_case_02_denied_grant", 4),
    ShellCase("3", "test_case_03_notifications_target", 3),
    ShellCase("4", "test_case_04_manifest_facts", 9),
    ShellCase("5", "test_case_05_unreadable_auto_start", 2),
    ShellCase("5b", "test_case_05b_likely_blocked", 3),
    ShellCase("5c", "test_case_05c_old_blocked_line", 2),
    ShellCase("6", "test_case_06_not_installed", 3),
    ShellCase("7", "test_case_07_fixer", 4),
    ShellCase("8", "test_case_08_unstartable_build", 4),
    ShellCase("9", "test_case_09_help", 2),
)

SHELL_ASSERTIONS = 41

PERMISSIONS = (
    "ACCESS_COARSE_LOCATION",
    "ACCESS_FINE_LOCATION",
    "ACCESS_BACKGROUND_LOCATION",
    "POST_NOTIFICATIONS",
    "RECEIVE_BOOT_COMPLETED",
)
GRANTED = (
    "pm grant org.phonelink.proxy android.permission.ACCESS_COARSE_LOCATION",
    "pm grant org.phonelink.proxy android.permission.ACCESS_FINE_LOCATION",
    "pm grant org.phonelink.proxy android.permission.ACCESS_BACKGROUND_LOCATION",
    "pm grant org.phonelink.proxy android.permission.POST_NOTIFICATIONS",
    "cmd deviceidle whitelist +org.phonelink.proxy",
    "am start-foreground-service -n org.phonelink.proxy/"
    "org.phonelink.proxy.ProxyService -a org.phonelink.proxy.action.START "
    "--ez auto_start true",
)


class BootCase(fixtures.ProxyCase):
    """The app's boot inputs, from `dumpsys package` and the state file."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env["PHONE_SERIAL"] = "TESTPHONE"
        fixtures.proxy_app(
            self.sandbox, devices=fixtures.TEST_DEVICES, pm=False, installed=True
        )
        self.sandbox.touch_log("boot")

    def reset(self) -> None:
        """The healthy boot set the shell suite wrote before each case."""
        self.sandbox.touch_log("installed")
        self.sandbox.touch_log("whitelisted")
        for name in ("actions", "service_silent", "state_silent", "state_extra"):
            self.sandbox.remove_log(name)
        self.sandbox.write_log("target", "35\n")
        self.sandbox.write_log("direct", "PARTIALLY_DIRECT_BOOT_AWARE\n")
        self.sandbox.write_log("receiver", "yes\n")
        self.sandbox.write_log("auto_start", "true\n")
        for permission in PERMISSIONS:
            self.sandbox.write_file(self.sandbox.log / "grants" / permission, "true\n")

    def grant(self, permission: str, value: str) -> None:
        self.sandbox.write_file(self.sandbox.log / "grants" / permission, f"{value}\n")

    # -- 1 -------------------------------------------------------------
    def test_case_01_full_boot_set(self) -> None:
        self.reset()
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 0, "--check passes with the full boot set")
        self.assert_contains(
            run,
            "every boot input adb can check is present",
            "says every adb input is present",
        )
        self.assert_contains(
            run,
            "DokeOS Auto Start Management is not readable from adb",
            "names the gate adb cannot read",
        )
        self.assert_contains(
            run, "does not promise a restart", "does not promise the restart"
        )
        self.assert_true(
            not (self.sandbox.log / "actions").exists(), "--check changes nothing"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_denied_grant(self) -> None:
        self.reset()
        self.grant("ACCESS_BACKGROUND_LOCATION", "false")
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "a denied grant exits 1")
        self.assert_contains(
            run, "background location is not granted", "names the denied grant"
        )
        self.assert_run(
            run,
            "reinstall" not in run.output,
            "a denied grant is not called a manifest fact",
        )
        self.assert_true(
            not (self.sandbox.log / "actions").exists(),
            "the check still changes nothing",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_notifications_target(self) -> None:
        self.reset()
        self.grant("POST_NOTIFICATIONS", "false")
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "denied notifications at target 35 exits 1")
        self.assert_contains(
            run, "notifications are not granted", "names denied notifications"
        )
        self.reset()
        self.sandbox.write_log("target", "32\n")
        (self.sandbox.log / "grants" / "POST_NOTIFICATIONS").unlink()
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 0, "targetSdk 32 needs no notification grant")

    # -- 4 -------------------------------------------------------------
    def test_case_04_manifest_facts(self) -> None:
        self.reset()
        (self.sandbox.log / "grants" / "ACCESS_FINE_LOCATION").unlink()
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "an undeclared grant exits 1")
        self.assert_contains(
            run,
            "the build does not declare fine location",
            "names the undeclared grant",
        )
        self.assert_contains(run, "reinstall the release", "asks for a reinstall")

        self.reset()
        self.sandbox.write_log("direct", "")
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "no direct-boot flag exits 1")
        self.assert_contains(
            run,
            "this build is not direct-boot aware",
            "names the missing direct-boot flag",
        )

        self.reset()
        self.sandbox.write_log("receiver", "")
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "no locked-boot receiver exits 1")
        self.assert_contains(
            run,
            "no receiver handles LOCKED_BOOT_COMPLETED",
            "names the missing locked-boot receiver",
        )

        self.reset()
        self.grant("RECEIVE_BOOT_COMPLETED", "false")
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "denied boot permission exits 1")
        self.assert_contains(
            run,
            "RECEIVE_BOOT_COMPLETED is not granted",
            "names the denied boot permission",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_unreadable_auto_start(self) -> None:
        self.reset()
        self.sandbox.touch_log("service_silent")
        self.sandbox.touch_log("state_silent")
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "unreadable auto_start exits 1")
        self.assert_contains(
            run, "auto_start could not be read", "names the unreadable switch"
        )

    # -- 5b ------------------------------------------------------------
    def test_case_05b_likely_blocked(self) -> None:
        self.reset()
        self.sandbox.write_log(
            "state_extra",
            "oem_autostart unreadable\nlast_boot no_broadcast 1700000000\n",
        )
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 0, "a likely-blocked boot still exits 0")
        self.assert_contains(
            run,
            "the app reports the last boot as likely blocked",
            "repeats the app's likely-blocked fact",
        )
        self.assert_contains(
            run, "Auto Start Management", "points at the DokeOS screen"
        )

    # -- 5c ------------------------------------------------------------
    def test_case_05c_old_blocked_line(self) -> None:
        self.reset()
        self.sandbox.write_log(
            "state_extra", "oem_autostart unreadable\nlast_boot blocked 1700000000\n"
        )
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 0, "an old-style blocked line still exits 0")
        self.assert_run(
            run,
            "the app reports the last boot as likely blocked" not in run.output,
            "an old blocked line is not proof",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_not_installed(self) -> None:
        self.reset()
        (self.sandbox.log / "installed").unlink()
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 1, "not installed exits 1")
        self.assert_contains(run, "phone-proxy-install", "points at the installer")
        self.assert_true(
            not (self.sandbox.log / "actions").exists(),
            "does not act on a missing app",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_fixer(self) -> None:
        self.reset()
        for permission in (
            "ACCESS_COARSE_LOCATION",
            "ACCESS_FINE_LOCATION",
            "ACCESS_BACKGROUND_LOCATION",
            "POST_NOTIFICATIONS",
        ):
            self.grant(permission, "false")
        (self.sandbox.log / "whitelisted").unlink()
        self.sandbox.write_log("auto_start", "false\n")
        run = self.run_proxy("phone-proxy-boot")
        self.assert_exit(run, 0, "the fixer exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions").rstrip("\n"),
            "\n".join(GRANTED),
            "grants, whitelist and service start in order",
        )
        self.assert_contains(
            run,
            "every boot input adb can change is set",
            "says the adb-side inputs are set",
        )
        run = self.run_proxy("phone-proxy-boot", "--check")
        self.assert_exit(run, 0, "the fixed phone passes --check")

    # -- 8 -------------------------------------------------------------
    def test_case_08_unstartable_build(self) -> None:
        self.reset()
        self.grant("ACCESS_BACKGROUND_LOCATION", "false")
        self.sandbox.write_log("receiver", "")
        run = self.run_proxy("phone-proxy-boot")
        self.assert_exit(run, 1, "the fixer refuses an unstartable build")
        self.assert_contains(
            run,
            "this install cannot start before unlock: "
            "no receiver handles LOCKED_BOOT_COMPLETED",
            "names the fact a reinstall must fix",
        )
        self.assert_contains(run, "reinstall the release", "asks for the reinstall")
        self.assert_true(
            "pm grant org.phonelink.proxy android.permission.ACCESS_BACKGROUND_LOCATION"
            in self.sandbox.read_log("actions").splitlines(),
            "still repaired the grant it could",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_help(self) -> None:
        self.reset()
        run = self.run_proxy("phone-proxy-boot", "--help")
        self.assert_exit(run, 0, "--help exits 0")
        self.assert_contains(
            run, "LOCKED_BOOT_COMPLETED", "--help names the pre-unlock requirement"
        )

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 11)
        self.assertEqual(len({case.section for case in CASES}), 11)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
