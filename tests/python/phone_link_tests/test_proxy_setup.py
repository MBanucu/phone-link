"""``phone-proxy-setup``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-setup.test.sh`` (51 assertions),
removed in #137. The app takes the extras of its START intent and prints them
back, exactly like ProxyService.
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
    ShellCase("1", "test_case_01_setup_verifies", 6),
    ShellCase("2", "test_case_02_no_auto_start", 2),
    ShellCase("3", "test_case_03_custom_port_and_user", 3),
    ShellCase("4", "test_case_04_unanswered", 2),
    ShellCase("5", "test_case_05_check_match", 7),
    ShellCase("6", "test_case_06_check_mismatch", 1),
    ShellCase("7", "test_case_07_missing_password", 3),
    ShellCase("8", "test_case_08_bad_port", 4),
    ShellCase("9", "test_case_09_arguments", 2),
    ShellCase("10", "test_case_10_max_connections", 3),
    ShellCase("11", "test_case_11_no_ceiling", 3),
    ShellCase("12", "test_case_12_check_ceiling", 7),
    ShellCase("13", "test_case_13_bad_ceiling", 8),
)

SHELL_ASSERTIONS = 51

CHECK_DUMP = (
    '  state       "laptop" listening on 0.0.0.0:1081 · 0 clients\n'
    "  using       port 1081 · SSID PhoneLink · user proxy\n"
    "  auto-start  true\n"
)


class SetupCase(fixtures.ProxyCase):
    """The configuration in the intent, proved by one request through it."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env.update(
            {"PHONE_PROXY_PORT": "1081", "PHONE_PROXY_USER": "proxy"}
        )

    def fresh(self, *, code: str = "200", dump: str = "") -> None:
        fixtures.proxy_app(self.sandbox, dump=dump)
        self.sandbox.write_log("actions", "")
        self.sandbox.write_log("code", code)

    # -- 1 -------------------------------------------------------------
    def test_case_01_setup_verifies(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup")
        self.assert_exit(run, 0, "setup exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "-a org.phonelink.proxy.action.START --ei port 1081 --es user proxy "
            "--es password s3cret --ez anonymous false --ez auto_start true\n",
            "sends the configuration as extras",
        )
        self.assert_absent(run, "no LAN address", "reports a verified request")
        self.assert_contains(
            run,
            "configured and verified through 192.168.77.232",
            "says which address answered",
        )
        self.assert_contains(
            run, "password 6 chars", "counts the password instead of printing it"
        )
        self.assert_absent(run, "s3cret", "keeps the password out of the log")

    # -- 2 -------------------------------------------------------------
    def test_case_02_no_auto_start(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup", "--no-auto-start")
        self.assert_exit(run, 0, "--no-auto-start exits 0")
        self.assert_true(
            self.sandbox.read_log("actions").rstrip().endswith("--ez auto_start false"),
            "sends auto_start false",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_custom_port_and_user(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup", "--port", "18080", "--user", "who")
        self.assert_exit(run, 0, "custom port exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "--ei port 18080 --es user who ",
            "sends the custom port and user",
        )
        self.assert_contains(
            run,
            "192.168.77.232:18080 -> https://example.com = 200",
            "verifies through the port it chose",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_unanswered(self) -> None:
        self.fresh(code="000")
        run = self.run_proxy("phone-proxy-setup")
        self.assert_exit(run, 1, "an unanswered request exits 1")
        self.assert_contains(
            run, "no LAN address answered with 200", "says the request failed"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_check_match(self) -> None:
        self.fresh(dump=CHECK_DUMP)
        run = self.run_proxy("phone-proxy-setup", "--check")
        self.assert_exit(run, 0, "--check on a match exits 0")
        self.assert_contains(run, "port       1081 (want 1081)", "prints the port")
        self.assert_contains(run, "username   proxy (want proxy)", "prints the user")
        self.assert_contains(run, "auto-start true (want true)", "prints auto-start")
        self.assert_contains(
            run, "max-connections <unknown>", "says an old app has no ceiling"
        )
        self.assert_contains(run, "request    200 (want 200)", "checks a request")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(), "--check sends nothing"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_check_mismatch(self) -> None:
        self.fresh(dump=CHECK_DUMP)
        run = self.run_proxy("phone-proxy-setup", "--check", "--port", "1080")
        self.assert_exit(run, 1, "--check on a mismatch exits 1")

    # -- 7 -------------------------------------------------------------
    def test_case_07_missing_password(self) -> None:
        self.fresh()
        empty = self.sandbox.root / "empty"
        empty.write_text("OTHER=1\n", encoding="utf-8")
        run = self.run_proxy("phone-proxy-setup", env={"PHONE_SECRETS": str(empty)})
        self.assert_exit(run, 1, "a missing password exits 1")
        self.assert_contains(run, "PHONE_SOCKS_PASS", "names the missing key")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "nothing is sent without a password",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_bad_port(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup", "--port", "http")
        self.assert_exit(run, 1, "a non-numeric port exits 1")
        self.assert_contains(run, "port must be numeric: http", "says why")
        run = self.run_proxy("phone-proxy-setup", "--port", "70000")
        self.assert_exit(run, 1, "an out-of-range port exits 1")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "nothing is sent for a bad port",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_arguments(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup", "--help")
        self.assert_exit(run, 0, "--help exits 0")
        run = self.run_proxy("phone-proxy-setup", "--bogus")
        self.assert_exit(run, 1, "unknown argument exits 1")

    # -- 10 ------------------------------------------------------------
    def test_case_10_max_connections(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup", "--max-connections", "512")
        self.assert_exit(run, 0, "a ceiling exits 0")
        self.assert_true(
            self.sandbox.read_log("actions")
            .rstrip()
            .endswith("--ez auto_start true --ei max_connections 512"),
            "sends max_connections after the other extras",
        )
        self.assert_contains(run, "max-connections 512", "reports the ceiling it set")

    # -- 11 ------------------------------------------------------------
    def test_case_11_no_ceiling(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup")
        self.assert_exit(run, 0, "a setup without a ceiling exits 0")
        self.assert_false(
            "max_connections" in self.sandbox.read_log("actions"),
            "a setup without the flag sends no ceiling",
        )
        self.assert_false(
            "max_connections" in self.sandbox.read_log("dump"),
            "an old app's dump carries no ceiling line",
        )

    # -- 12 ------------------------------------------------------------
    def test_case_12_check_ceiling(self) -> None:
        self.fresh(
            dump=(
                '  state       "laptop" listening on 0.0.0.0:1081 · 0 clients\n'
                "  using       port 1081 · SSID PhoneLink · user proxy\n"
                "  max_connections 512\n"
                "  auto-start  true\n"
            )
        )
        run = self.run_proxy("phone-proxy-setup", "--check", "--max-connections", "512")
        self.assert_exit(run, 0, "--check on a matching ceiling exits 0")
        self.assert_contains(
            run,
            "max-connections 512 (want 512)",
            "prints the ceiling and what was asked for",
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "--check with a ceiling sends nothing",
        )
        self.fresh(
            dump=(
                '  state       "laptop" listening on 0.0.0.0:1081 · 0 clients\n'
                "  using       port 1081 · SSID PhoneLink · user proxy\n"
                "  max_connections 256\n"
                "  auto-start  true\n"
            )
        )
        run = self.run_proxy("phone-proxy-setup", "--check", "--max-connections", "512")
        self.assert_exit(run, 1, "--check on a different ceiling exits 1")
        self.assert_contains(
            run, "max-connections 256 (want 512)", "says which ceiling the phone has"
        )
        self.fresh(
            dump=CHECK_DUMP.replace(
                "  auto-start", "  max_connections 512\n  auto-start"
            )
        )
        run = self.run_proxy("phone-proxy-setup", "--check")
        self.assert_exit(run, 0, "--check without a ceiling ignores the value")
        self.assert_matches(
            run, r"max-connections 512$", "reports the ceiling informationally"
        )

    # -- 13 ------------------------------------------------------------
    def test_case_13_bad_ceiling(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-setup", "--max-connections", "abc")
        self.assert_exit(run, 1, "a non-numeric ceiling exits 1")
        self.assert_contains(
            run,
            "max_connections must be numeric: abc",
            "says why a ceiling is not numeric",
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "nothing is sent for a bad ceiling",
        )
        run = self.run_proxy("phone-proxy-setup", "--max-connections", "15")
        self.assert_exit(run, 1, "a ceiling below 16 exits 1")
        self.assert_contains(
            run, "max_connections must be 16..1024, got 15", "names the range for 15"
        )
        run = self.run_proxy("phone-proxy-setup", "--max-connections", "1025")
        self.assert_exit(run, 1, "a ceiling above 1024 exits 1")
        self.assert_contains(
            run,
            "max_connections must be 16..1024, got 1025",
            "names the range for 1025",
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "nothing is sent for an out-of-range ceiling",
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
        self.assertEqual(len(CASES), 13)
        self.assertEqual(len({case.section for case in CASES}), 13)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
