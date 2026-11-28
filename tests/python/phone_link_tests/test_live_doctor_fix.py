"""The live repair harness's safety guards, without a phone or root.

The shell harness had no hermetic suite; these cases pin the refusals that keep
a bad invocation from touching the daily app or an AP the adb route depends on.
The harness itself still needs a maintenance window.
"""

from __future__ import annotations

import sys
import unittest

from .harness import BIN, BASH, ROOT, Case, Run

sys.path.insert(0, str(ROOT / "lib" / "python"))

SCRIPT = ROOT / "tests" / "live" / "doctor-fix-proxy.sh"


class DoctorFixGuards(Case):
    def run_harness(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.execute([BASH, str(SCRIPT), *args], env=env, timeout=60)

    def stub_root(self) -> None:
        self.sandbox.write_script(self.sandbox.bin / "id", f"#!{BASH}\nprintf '0\\n'\n")

    def test_help_needs_no_root(self) -> None:
        run = self.run_harness("--help")
        self.assert_exit(run, 0, "--help exits 0 without root")
        self.assert_contains(run, "usage: sudo", "--help prints the usage")
        self.assert_contains(
            run,
            "org.phonelink.proxy.test",
            "--help names the test package it runs",
        )

    def test_root_guard(self) -> None:
        run = self.run_harness()
        self.assert_exit(run, 2, "a non-root run is refused")
        self.assert_contains(
            run, "run this with sudo:", "the refusal says why it needs root"
        )

    def test_daily_package_is_refused(self) -> None:
        run = self.run_harness(env={"PHONE_LIVE_PKG": "org.phonelink.proxy"})
        self.assert_exit(run, 2, "the daily package is refused")
        self.assert_contains(
            run,
            "refusing to break the daily app",
            "the refusal names the daily app",
        )

    def test_missing_doctor_is_refused(self) -> None:
        self.stub_root()
        run = self.run_harness(env={"PHONE_DOCTOR": "/nonexistent/doctor"})
        self.assert_exit(run, 2, "a run without phone-doctor is refused")
        self.assert_contains(
            run,
            "phone-doctor not found at /nonexistent/doctor",
            "the refusal names the missing doctor",
        )

    def test_missing_fixer_is_refused(self) -> None:
        self.stub_root()
        run = self.run_harness(
            env={
                "PHONE_DOCTOR": str(BIN / "phone-doctor"),
                "PHONE_DOCTOR_FIX": "/nonexistent/fixer",
            }
        )
        self.assert_exit(run, 2, "a run without phone-doctor-fix is refused")
        self.assert_contains(
            run,
            "phone-doctor-fix not found at /nonexistent/fixer",
            "the refusal names the missing fixer",
        )

    def test_no_phone_is_refused(self) -> None:
        self.stub_root()
        self.sandbox.stub("adb")
        run = self.run_harness(
            env={
                "PHONE_DOCTOR": str(BIN / "phone-doctor"),
                "PHONE_DOCTOR_FIX": str(BIN / "phone-doctor-fix"),
            }
        )
        self.assert_exit(run, 2, "a run without a phone is refused")
        self.assert_contains(
            run, "no phone attached", "the refusal says no phone is attached"
        )

    def test_route_check_is_pure(self) -> None:
        from tests.live.phone_live.doctor_fix import route_survives

        self.assertTrue(route_survives("USB123", "192.168.77.0/24"))
        self.assertFalse(route_survives("192.168.77.232:5555", "192.168.77.0/24"))
        self.assertTrue(route_survives("192.0.2.10:5555", "192.168.77.0/24"))


if __name__ == "__main__":
    unittest.main()
