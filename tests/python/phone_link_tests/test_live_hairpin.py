"""The live hairpin harness's read-only modes, case for case with the shell.

The removed ``tests/hairpin-measure.test.sh`` made thirty assertions across six
numbered sections: the self-test, the dry-run plan and its evidence default, the
read-only check with no tools, the before/after table, the usage on no arguments,
and the captured start timestamp.  They are the same assertions here, with the
same values, and ``ASSERTIONS`` totals 33: the shell's 30 plus three that pin
the summary title to the run mode.
"""

from __future__ import annotations

import sys
import contextlib
import io
import os
import unittest
from unittest import mock

from .harness import BASH, ROOT, Case, Run

sys.path.insert(0, str(ROOT / "lib" / "python"))

SCRIPT = ROOT / "tests" / "live" / "hairpin-measure.sh"
SHELL_ASSERTIONS = 33


class HairpinCases(Case):
    ASSERTIONS = {
        "test_case_01_self_test": 4,
        "test_case_02_dry_run": 9,
        "test_case_02b_evidence_default": 4,
        "test_case_03_check": 5,
        "test_case_04_compare": 4,
        "test_case_05_no_arguments": 2,
        "test_case_06_started_timestamp": 5,
    }

    def run_hairpin(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.execute([BASH, str(SCRIPT), *args], env=env, timeout=120)

    def test_case_01_self_test(self) -> None:
        run = self.run_hairpin("--self-test")
        self.assert_exit(run, 0, "self-test exits 0")
        self.assert_matches(run, r"^PASS ", "self-test makes assertions")
        self.assert_contains(run, "0 failed", "self-test passes every assertion")
        self.assert_contains(
            run,
            "mbps_from_ns 600751000 ns = 111.71 Mbps",
            "self-test covers the nanosecond-to-Mbit/s helper",
        )

    def test_case_02_dry_run(self) -> None:
        run = self.run_hairpin("--dry-run")
        self.assert_exit(run, 0, "dry-run exits 0")
        for needle in (
            "500 sequential",
            "200 at concurrency 40",
            "5 x 8 MB",
            "30 minutes",
            "needs #43/#44",
            "needs #46",
            "nothing is executed",
        ):
            self.assert_contains(run, needle, f"dry-run says: {needle}")
        self.assert_false(
            (self.sandbox.root / "result-live").exists(),
            "dry-run creates no evidence directory",
        )

    def test_case_02b_evidence_default(self) -> None:
        environment = {"PHONE_MEASURE_OUT": str(self.sandbox.root / "env-out")}
        run = self.run_hairpin("--dry-run", env=environment)
        self.assert_exit(run, 0, "dry-run with PHONE_MEASURE_OUT exits 0")
        self.assert_contains(
            run,
            f"evidence: {environment['PHONE_MEASURE_OUT']}",
            "PHONE_MEASURE_OUT is the default evidence directory",
        )
        run = self.run_hairpin(
            "--dry-run", "--out", str(self.sandbox.root / "cli-out"), env=environment
        )
        self.assert_exit(run, 0, "dry-run with --out and PHONE_MEASURE_OUT exits 0")
        self.assert_contains(
            run,
            f"evidence: {self.sandbox.root / 'cli-out'}",
            "--out wins over PHONE_MEASURE_OUT",
        )

    def test_case_03_check(self) -> None:
        missing = self.sandbox.root / "missing"
        environment = {
            "PHONE_MEASURE_ADB": str(missing / "adb"),
            "PHONE_MEASURE_CURL": str(missing / "curl"),
            "PHONE_MEASURE_IW": str(missing / "iw"),
            "PHONE_MEASURE_NFT": str(missing / "nft"),
            "PHONE_MEASURE_SYSTEMCTL": str(missing / "systemctl"),
            "PHONE_MEASURE_TIMEOUT": str(missing / "timeout"),
        }
        run = self.run_hairpin("--check", env=environment)
        self.assert_exit(run, 0, "check exits 0 without a phone or root")
        self.assert_contains(run, "phone: none", "check reports no phone")
        self.assert_contains(run, "UNAVAILABLE (needs #43/#44", "check names #43/#44")
        self.assert_contains(run, "UNAVAILABLE (needs #46)", "check names #46")
        self.assert_contains(
            run,
            "phone HTTPS request: only with a TLS client",
            "check says HTTPS latency needs a client",
        )

    def test_case_04_compare(self) -> None:
        before = self.sandbox.root / "before"
        after = self.sandbox.root / "after"
        rows = (
            "metric,value,state,evidence\n"
            "phone_icmp_median_ms,{value},measured,-\n"
            "laptop_seq_failures,0,measured,-\n"
            "fallback_seconds,n/a,UNAVAILABLE (needs #46),-\n"
        )
        self.sandbox.write_file(before / "results.csv", rows.format(value="18.0"))
        self.sandbox.write_file(after / "results.csv", rows.format(value="31.0"))
        run = self.run_hairpin("--compare", str(before), str(after))
        self.assert_exit(run, 0, "compare exits 0")
        self.assert_contains(
            run,
            "| measurement | before | after |",
            "compare prints a before/after header",
        )
        self.assert_contains(
            run,
            "| phone_icmp_median_ms | 18.0 | 31.0 |",
            "compare puts the before and after numbers side by side",
        )
        self.assert_contains(
            run,
            "fallback_seconds | UNAVAILABLE (needs #46) | UNAVAILABLE (needs #46)",
            "compare keeps an unavailable number unavailable",
        )

    def test_case_05_no_arguments(self) -> None:
        run = self.run_hairpin()
        self.assert_exit(run, 2, "no arguments exits non-zero")
        self.assert_matches(run, r"^usage:", "no arguments prints usage")

    def test_case_06_started_timestamp(self) -> None:
        fixed = "2026-01-02T03:04:05Z"
        with (
            mock.patch.dict(
                os.environ, {"PHONE_CONFIG_FILE": str(self.sandbox.root / "no-env")}
            ),
            mock.patch.dict(os.environ, {"TMPDIR": str(self.sandbox.root)}),
            mock.patch("tests.live.phone_live.hairpin.utc_now_iso", return_value=fixed),
        ):
            from tests.live.phone_live.evidence import Evidence
            from tests.live.phone_live.hairpin import Hairpin
            from tests.live.phone_live.settings import Settings

            driver = Hairpin(Settings.load())

            def written(mode: str) -> list[str]:
                evidence = Evidence(
                    self.sandbox.root / mode,
                    started_at=driver.started_at,
                    started_iso=driver.started_iso,
                    phase="done",
                    host="test",
                    serial="TESTPHONE",
                    ap_if="wlp110s0",
                    proxy_host="192.168.77.232",
                    proxy_port="1080",
                    proxy_pkg="org.phonelink.proxy",
                    mode=mode,
                )
                self.addCleanup(evidence.close)
                evidence.prepare()
                with contextlib.redirect_stderr(io.StringIO()):
                    evidence.write_summary()
                return evidence.lines("summary.md")

            summary = written("before")
            after_summary = written("after")
        self.assert_equal(
            driver.started_iso, fixed, "the start timestamp is captured at startup"
        )
        self.assert_text_contains(
            "\n".join(summary),
            f"Started {fixed}.",
            "the summary prints the captured start",
        )
        self.assert_equal(
            summary[0],
            "# Hairpin measurement — before",
            "the summary is titled by the run mode, not the done phase",
        )
        self.assert_equal(
            after_summary[0],
            "# Hairpin measurement — after",
            "an after run is titled after",
        )
        self.assert_true(
            summary[0] != after_summary[0],
            "before and after runs produce different summary titles",
        )

    def test_case_inventory(self) -> None:
        """Every assertion is mapped: the shell's 30 plus the 3 title pins."""
        self.assertEqual(sum(self.ASSERTIONS.values()), SHELL_ASSERTIONS)
        mapped = {
            name
            for name in dir(self)
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual(set(self.ASSERTIONS), mapped)


if __name__ == "__main__":
    unittest.main()
