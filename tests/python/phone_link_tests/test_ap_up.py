"""phone-ap-up, case for case with phone-ap-up.test.sh.

The shell suite this replaced proved that the link-only AP comes up with
forwarding off and without reading ``ip_forward``, clears the rejoin throttle
and starts the rejoin unit once (or survives a missing unit), refuses a driver
without AP mode, preflights the regulatory domain and refuses a passive-only
channel before nmcli, hints at the stale supplicant when an allowed channel
still fails, uses the one-shot 2.4 GHz fallback, and keeps the precise refusal
when the fallback fails.  ``CASES`` names each numbered section and its
assertion count (there is no section 5: it described the retired hotspot join).

iw, nmcli, ip, systemctl, sysctl, id and sudo are local answers; ``iw``'s
answer reads the fixture files a case writes, exactly as the shell suite did.
"""

from __future__ import annotations

import re
import unittest
from dataclasses import dataclass
from pathlib import Path

from .harness import BASH, ROOT, Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_forwarding_off", 6),
    ShellCase("2", "test_case_02_missing_rejoin_unit", 4),
    ShellCase("3", "test_case_03_no_ap_mode", 2),
    ShellCase("4", "test_case_04_passive_channel", 8),
    ShellCase("6", "test_case_06_allowed_channel_hint", 8),
    ShellCase("7", "test_case_07_help", 1),
    ShellCase("8", "test_case_08_fallback_blocked", 4),
    ShellCase("9", "test_case_09_fallback_activation", 3),
    ShellCase("10", "test_case_10_fallback_fails", 2),
)

SHELL_ASSERTIONS = 38

IW = r"""
case "$*" in
  list) printf '\t* AP\n\t* managed\n' ;;
  "dev wlp110s0 station dump") : ;;
  "reg get") cat "$LOG/iw_reg" 2>/dev/null ;;
  "dev wlp110s0 info") cat "$LOG/iw_info" 2>/dev/null ;;
  "phy "*) cat "$LOG/iw_phy" 2>/dev/null ;;
esac
"""

NMCLI = r"""
case "$*" in
  "-g wifi.backend") printf 'wpa_supplicant\n' ;;
  "-t -f NAME con show") printf 'phonelink\n' ;;
  "connection up "*)
    printf '%s\n' "$*" >>"$LOG/actions"
    if [ -f "$LOG/nmcli_fail" ]; then
      if [ "$(cat "$LOG/nmcli_fail")" = start-ap ]; then
        printf 'Error: Connection activation failed: Failed to start AP functionality\n' >&2
      else
        printf 'Error: Connection activation failed: 802.1X supplicant took too long to authenticate\n' >&2
      fi
      exit 4
    fi
    ;;
esac
"""

IP = r"""
case "$*" in
  "-4 -br addr show wlp110s0") printf 'wlp110s0 UP 192.168.77.1/24\n' ;;
esac
"""

SYSTEMCTL_OK = """
exit 0
"""

SYSTEMCTL_FAIL = """
exit 1
"""

SYSCTL = """
printf '0\\n'
"""

FALLBACK = r"""
printf '%s\n' "$*" >>"$LOG/fallback"
exit "${FALLBACK_EXIT:-0}"
"""


class ApUpCase(Case):
    """The up-command sandbox: iw, nmcli, ip, systemctl, sysctl, id and sudo."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        for name, answer in (
            ("iw", IW),
            ("nmcli", NMCLI),
            ("ip", IP),
            ("systemctl", SYSTEMCTL_OK),
            ("sysctl", SYSCTL),
            ("id", "printf '0\\n'\n"),
            ("sudo", 'exec "$@"\n'),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)
        self.sandbox.env["PHONE_AP_REJOIN_STATE"] = str(
            self.sandbox.root / "ap-rejoin.last"
        )
        self.sandbox.env["PHONE_AP_FALLBACK_TOOL"] = str(
            self.sandbox.root / "ap-fallback"
        )
        self.sandbox.write_script(
            self.sandbox.root / "ap-fallback", f"#!{BASH}\n{FALLBACK}"
        )

    def run_up(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command("phone-ap-up", *args, env=env)

    def fixture(self, name: str) -> str:
        return (ROOT / "tests" / "fixtures" / name).read_text(encoding="utf-8")

    def iw_answer(self, body: str) -> None:
        self.sandbox.answer("iw", body)

    def rejoin_state(self) -> Path:
        return Path(self.sandbox.env["PHONE_AP_REJOIN_STATE"])

    def actions(self) -> str:
        return self.sandbox.read_log("actions")

    def systemctl(self) -> str:
        return self.sandbox.read_log("systemctl.log")

    # -- 1 -------------------------------------------------------------
    def test_case_01_forwarding_off(self) -> None:
        self.rejoin_state().write_text("1700000000\n", encoding="utf-8")
        run = self.run_up()
        self.assert_exit(run, 0, "forwarding off still brings the AP up")
        self.assert_log_line(
            self.actions(), "connection up phonelink", "activates the profile"
        )
        self.assert_contains(run, "AP up", "reports the AP up")
        self.assert_false(
            (self.sandbox.log / "sysctl.log").exists(),
            "never reads ip_forward",
        )
        self.assert_false(
            self.rejoin_state().exists(), "clears the rejoin throttle file"
        )
        starts = [
            line
            for line in self.systemctl().splitlines()
            if line == "start --no-block phone-link-ap-rejoin.service"
        ]
        self.assert_equal(str(len(starts)), "1", "starts the rejoin unit once")

    # -- 2 -------------------------------------------------------------
    def test_case_02_missing_rejoin_unit(self) -> None:
        self.sandbox.answer("systemctl", SYSTEMCTL_FAIL)
        self.rejoin_state().write_text("1700000000\n", encoding="utf-8")
        run = self.run_up()
        self.assert_exit(run, 0, "a missing rejoin unit does not fail the switch")
        self.assert_log_line(
            self.actions(), "connection up phonelink", "still activates the profile"
        )
        self.assert_log_line(
            self.systemctl(),
            "start --no-block phone-link-ap-rejoin.service",
            "still asks for the rejoin",
        )
        self.assert_false(
            self.rejoin_state().exists(), "clears the throttle with no unit"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_no_ap_mode(self) -> None:
        self.iw_answer("printf 'no AP here\\n'\n")
        run = self.run_up()
        self.assert_true(run.code != 0, "a driver without AP mode exits non-zero")
        self.assert_contains(run, "no AP mode", "names the missing AP mode")

    # -- 4 -------------------------------------------------------------
    def test_case_04_passive_channel(self) -> None:
        self.sandbox.write_log("iw_reg", self.fixture("iw-reg-country-00.txt"))
        run = self.run_up()
        self.assert_true(run.code != 0, "a passive-only channel exits non-zero")
        self.assert_equal(
            self.actions(), "", "passive-only never activates the profile"
        )
        self.assert_contains(
            run,
            "channel 149 (5 GHz, band a) is passive-only",
            "names the channel, band and state",
        )
        self.assert_contains(run, "regulatory domain 00", "names the country")
        self.assert_contains(
            run, 'phoneLink.ap.country = "DE"', "names the declarative fix"
        )
        self.assert_contains(run, "iw reg set DE", "names the runtime fix")
        self.assert_contains(run, "2.4 GHz", "names the 2.4 GHz alternative")
        self.assert_contains(
            run,
            "Not waiting for the supplicant timeout",
            "says it did not wait for the timeout",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_allowed_channel_hint(self) -> None:
        self.sandbox.write_log("iw_reg", self.fixture("iw-reg-country-de.txt"))
        run = self.run_up()
        self.assert_exit(run, 0, "an allowed channel activates the profile")
        self.assert_log_line(
            self.actions(),
            "connection up phonelink",
            "the allowed channel reaches nmcli",
        )
        self.sandbox.write_log("nmcli_fail", "802.1x\n")
        run = self.run_up()
        self.assert_true(run.code != 0, "a failing activation stays non-zero")
        self.assert_matches(
            run,
            r"hint:.*channel 149.*allowed.*regulatory domain DE",
            "the hint says the domain allows the channel",
        )
        self.assert_contains(
            run, "wpa_supplicant", "the hint names the stale supplicant"
        )
        self.assert_contains(
            run,
            "systemctl restart NetworkManager",
            "the hint names the recovery",
        )
        self.sandbox.write_log("nmcli_fail", "start-ap\n")
        run = self.run_up()
        self.assert_true(
            run.code != 0, "Failed to start AP functionality stays non-zero"
        )
        self.assert_contains(run, "hint:", "the second observed message gets the hint")

    # -- 7 -------------------------------------------------------------
    def test_case_07_help(self) -> None:
        self.iw_answer("printf '\\t* AP\\n'\n")
        run = self.run_up("--help")
        self.assert_exit(run, 0, "--help exits 0")

    # -- 8 -------------------------------------------------------------
    def test_case_08_fallback_blocked(self) -> None:
        self.sandbox.write_log("iw_reg", self.fixture("iw-reg-country-00.txt"))
        run = self.run_up(
            env={
                "PHONE_AP_FALLBACK": "1",
                "PHONE_AP_FALLBACK_STATE": str(self.sandbox.root / "fallback.state"),
                "PHONE_AP_FALLBACK_CHANNEL": "1",
            }
        )
        self.assert_exit(run, 0, "a blocked 5 GHz channel falls back instead of dying")
        self.assert_true(
            re.search(
                r"--now --reason .*channel 149.*passive-only",
                self.sandbox.read_log("fallback"),
            )
            is not None,
            "the fallback gets the measured reason",
        )
        self.assert_equal(
            self.actions(), "", "the blocked channel never reaches nmcli up"
        )
        self.assert_contains(
            run, "AP up on the 2.4 GHz fallback", "reports the 2.4 GHz fallback"
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_fallback_activation(self) -> None:
        self.sandbox.write_log("iw_reg", self.fixture("iw-reg-country-de.txt"))
        self.sandbox.write_log("nmcli_fail", "802.1x\n")
        run = self.run_up(
            env={
                "PHONE_AP_FALLBACK": "1",
                "PHONE_AP_FALLBACK_STATE": str(self.sandbox.root / "fallback.state"),
                "PHONE_AP_FALLBACK_CHANNEL": "1",
            }
        )
        self.assert_exit(run, 0, "a failed activation falls back")
        self.assert_true(
            re.search(r"--now --reason", self.sandbox.read_log("fallback")) is not None,
            "a failed activation calls the fallback",
        )
        self.assert_log_line(
            self.actions(),
            "connection up phonelink",
            "the 5 GHz attempt still ran first",
        )

    # -- 10 ------------------------------------------------------------
    def test_case_10_fallback_fails(self) -> None:
        self.sandbox.write_log("iw_reg", self.fixture("iw-reg-country-00.txt"))
        run = self.run_up(
            env={
                "PHONE_AP_FALLBACK": "1",
                "PHONE_AP_FALLBACK_STATE": str(self.sandbox.root / "fallback.state"),
                "PHONE_AP_FALLBACK_CHANNEL": "1",
                "FALLBACK_EXIT": "1",
            }
        )
        self.assert_true(run.code != 0, "a failed fallback maps back to the refusal")
        self.assert_contains(
            run,
            "channel 149 (5 GHz, band a) is passive-only",
            "the failed fallback keeps the channel diagnosis",
        )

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
        self.assertEqual(len(CASES), 9)
        self.assertEqual(len({case.section for case in CASES}), 9)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
