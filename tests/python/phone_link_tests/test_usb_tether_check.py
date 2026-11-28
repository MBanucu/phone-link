"""phone-usb-tether-check, case for case with phone-usb-tether-check.test.sh.

The shell suite this replaced (removed in #143) proved that the check reports
the phone's rndis0 address, the host interface and source, and the HTTP result
bound to that source; that no address, a non-RNDIS USB function, a missing host
route and a failed request each fail with their own explanation; and that no
request is made without a tether or a route.  ``CASES`` names each numbered
section and its assertion count.

adb answers the phone side, ip the host route and curl the request: the shared
adb and curl stubs are reused and the ip answer is local because this command
asks ``ip -o route get``, which the AP suites do not.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import Case, Run

ADB = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
case "${args[0]:-}" in
  devices) cat "$LOG/devices" ;;
  shell)
    args=("${args[@]:1}")
    case "${args[0]:-}" in
      ip) cat "$LOG/rndis" ;;
      getprop) cat "$LOG/usbconfig" ;;
      dumpsys) cat "$LOG/tethering" ;;
    esac
    ;;
esac
"""

IP = r"""
# Only `ip -o route get <ip>` is used by the script.
if [ -f "$LOG/route" ]; then
  cat "$LOG/route"
else
  printf 'RTNETLINK answers: Network is unreachable\n' >&2
  exit 2
fi
"""


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_active", 6),
    ShellCase("2", "test_case_02_no_address", 3),
    ShellCase("3", "test_case_03_not_enabled", 2),
    ShellCase("4", "test_case_04_no_route", 3),
    ShellCase("5", "test_case_05_request_fails", 2),
    ShellCase("6", "test_case_06_no_phone", 2),
    ShellCase("7", "test_case_07_help", 1),
)

SHELL_ASSERTIONS = 19


class UsbTetherCheckCase(Case):
    """The usb-tether-check sandbox: adb, the host route and one curl request."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.install_answers(self.sandbox, "adb", "ip", "curl")
        self.sandbox.answer("adb", ADB)
        self.sandbox.answer("ip", IP)
        self.sandbox.env["PHONE_ADB_MDNS"] = "0"

    def run_command(self, *args: str) -> Run:
        return self.sandbox.run_command("phone-usb-tether-check", *args)

    def set_state(self) -> None:
        self.sandbox.write_log(
            "devices", "List of devices attached\nXPLO2EEA0001541\tdevice\n"
        )
        self.sandbox.write_log(
            "rndis",
            "53: rndis0    inet 172.26.192.42/24 brd 172.26.192.255 "
            "scope global rndis0\n",
        )
        self.sandbox.write_log("usbconfig", "rndis,adb\n")
        self.sandbox.write_log(
            "tethering", "      rndis0 - TetheredState - lastError = 0\n"
        )
        self.sandbox.write_log(
            "route", "172.26.192.42 dev enp55s0u1 src 172.26.192.210 uid 1000\n"
        )
        self.sandbox.write_log("internet_code", "200")
        self.sandbox.remove_log("curl.log")

    # -- 1 -------------------------------------------------------------
    def test_case_01_active(self) -> None:
        self.set_state()
        run = self.run_command()
        self.assert_exit(run, 0, "active tether exits 0")
        self.assert_contains(
            run,
            "USB tethering active: rndis0 172.26.192.42/24",
            "reports the phone address",
        )
        self.assert_contains(
            run,
            "host:     enp55s0u1 with 172.26.192.210, route via 172.26.192.42",
            "reports the host interface and source",
        )
        self.assert_contains(
            run,
            "internet: https://example.com over 172.26.192.210 = 200",
            "reports the request result",
        )
        self.assert_text_contains(
            self.sandbox.read_log("curl.log"),
            "--interface 172.26.192.210",
            "request is bound to the tether source",
        )
        self.assert_contains(
            run,
            "verdict:  USB tethering is active and reaches the internet",
            "verdict says active and online",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_no_address(self) -> None:
        self.set_state()
        self.sandbox.write_log("rndis", "")
        run = self.run_command()
        self.assert_exit(run, 1, "no rndis address exits 1")
        self.assert_contains(
            run, "USB tethering is not active", "explains rndis0 is unaddressed"
        )
        self.assert_equal(
            self.sandbox.read_log("curl.log"), "", "no request without a tether"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_not_enabled(self) -> None:
        self.set_state()
        self.sandbox.write_log("usbconfig", "mtp,adb\n")
        self.sandbox.write_log(
            "tethering", "      rndis0 - IdleState - lastError = 0\n"
        )
        run = self.run_command()
        self.assert_exit(run, 1, "idle usb function exits 1")
        self.assert_contains(
            run, "USB tethering is not enabled", "explains the usb function"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_no_route(self) -> None:
        self.set_state()
        self.sandbox.remove_log("route")
        run = self.run_command()
        self.assert_exit(run, 1, "missing host route exits 1")
        self.assert_contains(
            run, "no route to 172.26.192.42", "reports the missing route"
        )
        self.assert_equal(
            self.sandbox.read_log("curl.log"), "", "no request without a host route"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_request_fails(self) -> None:
        self.set_state()
        self.sandbox.write_log("internet_code", "000")
        run = self.run_command()
        self.assert_exit(run, 1, "failed request exits 1")
        self.assert_contains(
            run, "no internet over it (HTTP 000)", "explains the failed request"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.run_command()
        self.assert_exit(run, 1, "no phone exits 1")
        self.assert_contains(run, "no phone attached", "no phone message")

    # -- 7 -------------------------------------------------------------
    def test_case_07_help(self) -> None:
        run = self.run_command("--help")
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
