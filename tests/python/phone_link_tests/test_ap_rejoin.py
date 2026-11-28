"""phone-ap-rejoin, case for case with phone-ap-rejoin.test.sh.

The shell suite this replaced proved that a missing or down interface and an
already-associated station make no adb call, a missing USB transport consumes
no throttle window, ``connect-network`` gets the SSID/key management/PSK and
writes the 0644 throttle state, the radio toggle is the fallback, an absent
phone prints one short line and fails, a recent attempt throttles the next
tick, and the PSK never reaches stdout or stderr.  ``CASES`` names each
numbered section and its assertion count.

iw, adb and sleep are local answers: the station/AP/USB state lives in files,
as it did in the shell suite.
"""

from __future__ import annotations

import sys
import time
import unittest
from dataclasses import dataclass

from .harness import PYTHONPATH, Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_down_interface", 3),
    ShellCase("2", "test_case_02_associated", 3),
    ShellCase("3", "test_case_03_no_usb", 3),
    ShellCase("4", "test_case_04_connect", 7),
    ShellCase("5", "test_case_05_radio_toggle", 3),
    ShellCase("5b", "test_case_05b_absent_phone", 4),
    ShellCase("6", "test_case_06_throttled", 2),
    ShellCase("7", "test_case_07_psk_never_printed", 1),
)

SHELL_ASSERTIONS = 26

PSK = "psk-do-not-leak-42"
SSID = "PhoneLink"

IW = r"""
case "$*" in
  "dev "*" station dump")
    case "$(cat "$LOG/iw_state" 2>/dev/null)" in
      down) exit 1 ;;
      station) printf 'Station aa:bb:cc:dd:ee:ff (on wlp110s0)\n\tsignal: -50 dBm\n' ;;
      *) printf 'Interface wlp110s0\n' ;;
    esac
    ;;
esac
"""

ADB = r"""
case "$*" in
  "-d get-state")
    [ -e "$LOG/usb" ] || exit 1
    printf 'device\n'
    ;;
  "-d shell ip -4 -o addr show")
    cat "$LOG/phone_ip" 2>/dev/null
    ;;
  "-d shell cmd wifi connect-network "*)
    printf '%s\n' "$*" >>"$LOG/connect"
    if [ -e "$LOG/connect_helps" ]; then
      printf 'station\n' >"$LOG/iw_state"
    fi
    ;;
  "-d shell svc wifi disable") printf 'disable\n' >>"$LOG/fallback" ;;
  "-d shell svc wifi enable")
    printf 'enable\n' >>"$LOG/fallback"
    if [ -e "$LOG/fallback_helps" ]; then
      printf 'station\n' >"$LOG/iw_state"
    fi
    ;;
esac
"""


class ApRejoinCase(Case):
    """The rejoin sandbox: iw, adb and sleep, with the AP state in files."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        for name, answer in (
            ("iw", IW),
            ("adb", ADB),
            ("sleep", "exit 0\n"),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)
        self.state = self.sandbox.root / "run" / "phone-link" / "ap-rejoin.last"
        self.env = {
            "PHONE_AP_IF": "wlp110s0",
            "PHONE_AP_SSID": SSID,
            "PHONE_AP_SECURITY": "wpa2",
            "PHONE_AP_PASS": PSK,
            "PHONE_AP_REJOIN_STATE": str(self.state),
            "PHONE_AP_REJOIN_INTERVAL": "300",
            "PHONE_AP_REJOIN_WAIT": "1",
            "PHONE_AP_REJOIN_SLEEP": "0",
            "PHONE_AP_IW": str(self.sandbox.bin / "iw"),
            "PHONE_AP_ADB": str(self.sandbox.bin / "adb"),
            "PHONE_AP_SLEEP": str(self.sandbox.bin / "sleep"),
            "PYTHONPATH": PYTHONPATH,
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def reset(self) -> None:
        for name in ("adb.log", "iw.log", "connect", "fallback"):
            self.sandbox.remove_log(name)
        self.state.unlink(missing_ok=True)
        for name in ("usb", "connect_helps", "fallback_helps"):
            (self.sandbox.log / name).unlink(missing_ok=True)
        self.sandbox.write_log("iw_state", "empty\n")

    def run_rejoin(self) -> Run:
        run = self.sandbox.execute(
            [self.python, "-m", "phone_link.unit.ap_rejoin"], env=self.env
        )
        self.sandbox.append_log("output", run.output)
        return run

    @property
    def python(self) -> str:
        return sys.executable or "python3"

    def adb_calls(self) -> str:
        return self.sandbox.read_log("adb.log")

    def connects(self) -> str:
        return self.sandbox.read_log("connect")

    def fallback(self) -> str:
        return self.sandbox.read_log("fallback").rstrip("\n")

    # -- 1 -------------------------------------------------------------
    def test_case_01_down_interface(self) -> None:
        self.reset()
        self.sandbox.write_log("iw_state", "down\n")
        run = self.run_rejoin()
        self.assert_exit(run, 0, "a down interface exits 0")
        self.assert_equal(self.adb_calls(), "", "a down interface makes no adb call")
        self.assert_false(self.state.exists(), "a down interface writes no state")

    # -- 2 -------------------------------------------------------------
    def test_case_02_associated(self) -> None:
        self.reset()
        self.sandbox.write_log("iw_state", "station\n")
        run = self.run_rejoin()
        self.assert_exit(run, 0, "an associated station exits 0")
        self.assert_equal(
            self.adb_calls(), "", "an associated station makes no adb call"
        )
        self.assert_false(self.state.exists(), "an associated station writes no state")

    # -- 3 -------------------------------------------------------------
    def test_case_03_no_usb(self) -> None:
        self.reset()
        run = self.run_rejoin()
        self.assert_exit(run, 0, "no USB device exits 0")
        self.assert_text_absent(
            self.connects(), "connect-network", "no USB device makes no connect call"
        )
        self.assert_false(self.state.exists(), "no USB device writes no state")

    # -- 4 -------------------------------------------------------------
    def test_case_04_connect(self) -> None:
        self.reset()
        self.sandbox.touch_log("usb")
        self.sandbox.touch_log("connect_helps")
        run = self.run_rejoin()
        self.assert_exit(run, 0, "a successful connect exits 0")
        calls = [
            line for line in self.connects().splitlines() if "connect-network" in line
        ]
        self.assert_equal(
            str(len(calls)), "1", "connect-network is called exactly once"
        )
        self.assert_log_line(
            self.connects(),
            f"-d shell cmd wifi connect-network {SSID} wpa2 {PSK}",
            "connect-network gets the SSID, wpa2 and the PSK",
        )
        self.assert_equal(
            self.sandbox.read_log("iw_state").strip(),
            "station",
            "the station appears after connect",
        )
        self.assert_text_absent(
            self.fallback(),
            "disable",
            "a successful connect does not toggle the radio",
        )
        self.assert_true(
            bool(self.sandbox.read_file(self.state)),
            "a successful attempt writes the throttle state",
        )
        self.assert_equal(
            oct(self.state.stat().st_mode & 0o777)[2:],
            "644",
            "the throttle state is 0644 like the shell redirect",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_radio_toggle(self) -> None:
        self.reset()
        self.sandbox.touch_log("usb")
        self.sandbox.touch_log("fallback_helps")
        run = self.run_rejoin()
        self.assert_exit(run, 0, "the fallback exits 0")
        self.assert_equal(
            self.fallback(),
            "disable\nenable",
            "the fallback disables and enables Wi-Fi once",
        )
        self.assert_equal(
            self.sandbox.read_log("iw_state").strip(),
            "station",
            "the station appears after the fallback",
        )

    # -- 5b ------------------------------------------------------------
    def test_case_05b_absent_phone(self) -> None:
        self.reset()
        self.sandbox.touch_log("usb")
        run = self.run_rejoin()
        self.assert_true(run.code != 0, "an absent phone exits non-zero")
        self.assert_equal(
            self.fallback(),
            "disable\nenable",
            "the fallback still runs once when it cannot help",
        )
        self.assert_true(
            len(run.stderr.splitlines()) <= 1,
            "the failure prints at most one line",
        )
        self.assert_true(
            bool(self.sandbox.read_file(self.state)),
            "the failed attempt writes the throttle state",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_throttled(self) -> None:
        self.reset()
        self.sandbox.write_log("iw_state", "empty\n")
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(f"{int(time.time())}\n", encoding="utf-8")
        run = self.run_rejoin()
        self.assert_exit(run, 0, "a throttled run exits 0")
        self.assert_equal(self.adb_calls(), "", "a throttled run makes no adb call")

    # -- 7 -------------------------------------------------------------
    def test_case_07_psk_never_printed(self) -> None:
        self.reset()
        self.sandbox.touch_log("usb")
        self.run_rejoin()
        self.assert_false(
            PSK in self.sandbox.read_log("output"),
            "the PSK never appears on stdout/stderr",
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
        self.assertEqual(len(CASES), 8)
        self.assertEqual(len({case.section for case in CASES}), 8)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
