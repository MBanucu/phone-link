"""``phone-proxy-switch``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-switch.test.sh`` (58 assertions),
removed in #137. It keeps the #113/#129/#131 regressions: a switch moves from
the port the runtime file names, not the built-in default, and a failed switch
leaves the laptop where it was.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from . import fixtures


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_closed_port", 4),
    ShellCase("2", "test_case_02_switch_listening_port", 8),
    ShellCase("3", "test_case_03_saved_proxy", 4),
    ShellCase("4", "test_case_04_foreign_user", 4),
    ShellCase("5", "test_case_05_failed_start", 5),
    ShellCase("6", "test_case_06_refused_password", 4),
    ShellCase("7", "test_case_07_running_port_fails", 2),
    ShellCase("8", "test_case_08_check", 7),
    ShellCase("9", "test_case_09_runtime_port", 4),
    ShellCase("10", "test_case_10_list", 7),
    ShellCase("11", "test_case_11_no_phone_or_profile", 4),
    ShellCase("12", "test_case_12_arguments", 5),
)

SHELL_ASSERTIONS = 58

DUMP = (
    "  running     port 1080 · ↓ 0 B · ↑ 0 B · 0 clients\n"
    '  saved       "daily" — port 1080 · SSID PhoneLink · user proxy · '
    "auto-start on · wireless debugging off\n"
    '  saved       "fast" — port 2000 · SSID PhoneLink · user proxy · '
    "auto-start off · wireless debugging off\n"
    '  saved       "other" — port 3000 · SSID PhoneLink · user alice · '
    "auto-start off · wireless debugging off\n"
    "  auto-start  true\n"
)
NO_PHONE = "List of devices attached\n"


class SwitchCase(fixtures.ProxyCase):
    """The app's saved proxies, the laptop's port, and the units in between."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    @property
    def runtime_file(self) -> Path:
        return Path(self.sandbox.env["PHONE_RUNTIME_PORT_FILE"])

    def runtime_port(self) -> str:
        return self.sandbox.read_file(self.runtime_file).strip()

    def fresh(self, *, dump: str = DUMP) -> None:
        fixtures.proxy_app(self.sandbox, dump=dump)
        self.sandbox.write_log("actions", "")
        self.sandbox.write_log("code", "200")
        self.sandbox.write_log("tun", "active\n")
        self.sandbox.write_log("relay", "inactive\n")
        self.sandbox.write_log("saved-fast", "2000")
        self.sandbox.write_log("saved-other", "3000")
        self.sandbox.touch_log("track_curl")
        for name in ("start_fails",):
            self.sandbox.remove_log(name)
        if self.runtime_file.exists():
            self.runtime_file.unlink()

    # -- 1 -------------------------------------------------------------
    def test_case_01_closed_port(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-switch", "--port", "1081")
        self.assert_exit(run, 1, "a closed port exits 1")
        self.assert_contains(
            run, "not listening on port 1081", "says nothing listens there"
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(), "a closed port sends nothing"
        )
        self.assert_true(
            not self.runtime_file.exists(), "a closed port writes no runtime port"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_switch_listening_port(self) -> None:
        self.fresh()
        self.sandbox.append_log(
            "dump", "  running     port 1081 · ↓ 0 B · ↑ 0 B · 0 clients\n"
        )
        run = self.run_proxy("phone-proxy-switch", "--port", "1081")
        self.assert_exit(run, 0, "switching to a listening port exits 0")
        self.assert_equal(self.runtime_port(), "1081", "writes the runtime port")
        self.assert_contains(
            run,
            "port 1081 answered through 192.168.77.232",
            "reports the answering address",
        )
        curl_line = self.line_of("actions", r"^curl ")
        restart_line = self.line_of("actions", r"systemctl restart phone-tun.service")
        stop_line = self.line_of("actions", r"STOP --ei port 1080")
        self.assert_true(
            bool(curl_line) and bool(restart_line) and curl_line < restart_line,
            "a request answers before the tunnel is restarted",
        )
        self.assert_true(
            bool(stop_line) and restart_line < stop_line,
            "the old port is dropped after the restart",
        )
        self.assert_false(
            "port 1080 ·" in self.sandbox.read_log("dump"),
            "the old listener is gone from the dump",
        )
        self.assert_false(
            "systemctl restart phone-socks-relay.service"
            in self.sandbox.read_log("actions"),
            "an inactive relay is not restarted",
        )
        self.assert_absent(run, "s3cret", "the password stays out of the log")

    # -- 3 -------------------------------------------------------------
    def test_case_03_saved_proxy(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-switch", "--profile", "fast")
        self.assert_exit(run, 0, "starting a saved proxy exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "-a org.phonelink.proxy.action.START --es profile fast",
            "starts the saved configuration by name",
        )
        self.assert_equal(self.runtime_port(), "2000", "writes the saved proxy's port")
        self.assert_text_contains(
            self.sandbox.read_log("dump"),
            "port 2000 ·",
            "the listener is up on its port",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_foreign_user(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-switch", "--profile", "other")
        self.assert_exit(run, 1, "a foreign user exits 1")
        self.assert_contains(run, "it uses user alice", "names the user it would need")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(),
            "a foreign user starts nothing",
        )
        self.assert_true(
            not self.runtime_file.exists(), "a foreign user writes no runtime port"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_failed_start(self) -> None:
        self.fresh()
        self.sandbox.touch_log("start_fails")
        run = self.run_proxy("phone-proxy-switch", "--profile", "fast")
        self.assert_exit(run, 1, "a failed start exits 1")
        self.assert_contains(
            run, 'could not start "fast" on port 2000', "says the start failed"
        )
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "STOP --ei port 2000",
            "stops what it started",
        )
        self.assert_true(
            not self.runtime_file.exists(), "a failed start writes no runtime port"
        )
        self.assert_false(
            "systemctl restart" in self.sandbox.read_log("actions"),
            "a failed start restarts nothing",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_refused_password(self) -> None:
        self.fresh()
        self.sandbox.write_log("code", "000")
        run = self.run_proxy("phone-proxy-switch", "--profile", "fast")
        self.assert_exit(run, 1, "a refused password exits 1")
        self.assert_contains(
            run, "did not answer through port 2000", "says the request failed"
        )
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "STOP --ei port 2000",
            "stops the proxy it started",
        )
        self.assert_true(
            not self.runtime_file.exists(), "a refused password writes no runtime port"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_running_port_fails(self) -> None:
        self.fresh()
        self.sandbox.append_log("dump", "  running     port 1081 · 0 clients\n")
        self.sandbox.write_log("code", "000")
        run = self.run_proxy("phone-proxy-switch", "--port", "1081")
        self.assert_exit(run, 1, "an unanswered switch exits 1")
        self.assert_false(
            "STOP" in self.sandbox.read_log("actions"),
            "a listener it did not start is not stopped",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_check(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-switch", "--check")
        self.assert_exit(run, 0, "--check on a match exits 0")
        self.assert_contains(run, "laptop port 1080", "prints the laptop's port")
        self.assert_contains(run, "phone ports  1080", "prints the phone's ports")
        self.assert_true(
            not self.sandbox.read_log("actions").strip(), "--check sends nothing"
        )
        self.fresh()
        self.sandbox.write_log(
            "dump",
            "".join(
                line
                for line in DUMP.splitlines(keepends=True)
                if "port 1080 ·" not in line
            ),
        )
        run = self.run_proxy("phone-proxy-switch", "--check")
        self.assert_exit(run, 1, "--check on a mismatch exits 1")
        self.assert_contains(
            run, "the laptop and the phone disagree", "says they disagree"
        )
        self.assert_true(
            not self.runtime_file.exists(), "--check writes no runtime port"
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_runtime_port(self) -> None:
        self.fresh()
        self.runtime_file.parent.mkdir(parents=True, exist_ok=True)
        self.runtime_file.write_text("1081\n", encoding="utf-8")
        self.sandbox.append_log("dump", "  running     port 1081 · 0 clients\n")
        run = self.run_proxy("phone-proxy-switch", "--port", "2000")
        self.assert_exit(run, 1, "an unstarted port is refused")
        self.sandbox.append_log("dump", "  running     port 2000 · 0 clients\n")
        run = self.run_proxy("phone-proxy-switch", "--port", "2000")
        self.assert_exit(run, 0, "switching from a runtime port exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("actions"),
            "STOP --ei port 1081",
            "drops the port that was in use",
        )
        self.assert_equal(self.runtime_port(), "2000", "keeps the runtime file in step")

    # -- 10 ------------------------------------------------------------
    def test_case_10_list(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.json_stdout(run)
        self.assert_exit(run, 0, "--list exits 0")
        self.assert_equal(str(data["active"]), "1080", "lists the active port")
        self.assert_equal(str(data["running"]), "[1080]", "lists the phone's listeners")
        self.assert_equal(
            str([entry["name"] for entry in data["saved"]]),
            "['daily', 'fast', 'other']",
            "lists the saved proxies by name",
        )
        self.assert_equal(
            str(any(not entry["offerable"] for entry in data["saved"])),
            "True",
            "marks a proxy it has no password for",
        )
        self.assert_equal(
            str(any(entry["offerable"] for entry in data["saved"])),
            "True",
            "marks the ones it can use",
        )
        self.assert_true(
            not self.sandbox.read_log("actions").strip(), "--list sends nothing"
        )

    # -- 11 ------------------------------------------------------------
    def test_case_11_no_phone_or_profile(self) -> None:
        self.fresh()
        self.sandbox.write_log("devices", NO_PHONE)
        run = self.run_proxy("phone-proxy-switch", "--port", "1081")
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "says there is no phone")
        self.fresh()
        run = self.run_proxy("phone-proxy-switch", "--profile", "nosuch")
        self.assert_exit(run, 1, "an unknown profile exits 1")
        self.assert_contains(
            run, 'no saved proxy called "nosuch"', "names the saved ones"
        )

    # -- 12 ------------------------------------------------------------
    def test_case_12_arguments(self) -> None:
        self.fresh()
        run = self.run_proxy("phone-proxy-switch")
        self.assert_exit(run, 1, "no target exits 1")
        self.assert_contains(run, "choose a port", "says what to choose")
        run = self.run_proxy("phone-proxy-switch", "--port", "http")
        self.assert_exit(run, 1, "a non-numeric port exits 1")
        run = self.run_proxy("phone-proxy-switch", "--bogus")
        self.assert_exit(run, 1, "an unknown argument exits 1")
        run = self.run_proxy("phone-proxy-switch", "--help")
        self.assert_exit(run, 0, "--help exits 0")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 12)
        self.assertEqual(len({case.section for case in CASES}), 12)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
