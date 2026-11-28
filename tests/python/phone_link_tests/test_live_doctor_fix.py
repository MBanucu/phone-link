"""The live repair harness's safety guards, without a phone or root.

The shell harness had no hermetic suite; these cases pin the refusals that keep
a bad invocation from touching the daily app or an AP the adb route depends on.
The harness itself still needs a maintenance window.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

from .harness import BIN, BASH, ROOT, Case, Run

sys.path.insert(0, str(ROOT / "lib" / "python"))

SCRIPT = ROOT / "tests" / "live" / "doctor-fix-proxy.sh"

DOCTOR_STUB = """\
printf 'argv: %s\\n' "$*" >>"{log}"
case " $* " in
  *" --analyze "*)
    printf 'fail ap_address no AP profile (run phone-ap-create)\\n'
    printf 'fail proxy_app the app is not installed\\n'
    printf 'fail proxy_request the proxy does not answer\\n'
    printf 'warn ap_channel passive only\\n'
    ;;
  *)
    printf 'FAIL  ap_address          no AP profile (run phone-ap-create)\\n'
    printf 'FAIL  proxy_app           the app is not installed\\n'
    printf 'FAIL  proxy_request       the proxy does not answer\\n'
    printf '0 ok, 3 failed, 1 warning\\n'
    printf 'verdict: setup is not ready (3 required condition(s) failed)\\n'
    ;;
esac
exit 1
"""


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


class DoctorReportArgv(Case):
    """``doctor_report`` must ask for the ``fail <id>`` view (#179).

    ``_measured_run`` greps ``fail <id> `` against this report, so the stub
    answers the human report without ``--analyze`` and only failure lines with
    it.  The shell original ran ``"$doctor" --analyze``; the port dropped it,
    and the live run failed three assertions despite a correctly broken setup.
    """

    def test_doctor_report_passes_analyze(self) -> None:
        from tests.live.phone_live.doctor_fix import DoctorFix, names_failure
        from tests.live.phone_live.settings import Settings

        doctor = self.sandbox.stub_path / "doctor-stub"
        self.sandbox.write_script(
            doctor,
            f"#!{BASH}\n"
            + DOCTOR_STUB.format(log=self.sandbox.log / "doctor-argv.log"),
        )

        with mock.patch.dict(
            os.environ,
            {
                "PHONE_CONFIG_FILE": str(self.sandbox.root / "no-env"),
                "PHONE_DOCTOR": str(doctor),
            },
        ):
            driver = DoctorFix(Settings.load())

        human = self.sandbox.execute([str(doctor)])
        self.assert_equal(human.code, 1, "the stub's human report exits 1")
        self.assert_false(
            names_failure(human.output, "ap_address"),
            "a human FAIL row is not a fail <id> line",
        )

        self.sandbox.remove_log("doctor-argv.log")
        code, report = driver.doctor_report()
        self.assert_equal(code, 1, "doctor_report returns the doctor's status")
        self.assert_equal(
            self.sandbox.read_log("doctor-argv.log"),
            "argv: --analyze\n",
            "doctor_report runs the doctor with --analyze, as the shell did",
        )
        for identifier in ("ap_address", "proxy_app", "proxy_request"):
            self.assert_true(
                names_failure(report, identifier),
                f"the analyze report names {identifier}",
            )
        self.assert_false(
            names_failure(report, "ap_channel"),
            "a warn line is not counted as a failure",
        )


if __name__ == "__main__":
    unittest.main()
