"""phone-net-status, case for case with tests/phone-net-status.test.sh.

The shell suite this replaced proved that the USB tether interface is derived
from the route to the phone's rndis0 address rather than hard-coded, that
PHONE_TETHER_IF wins without a lookup, and that the old name is only the last
resort.  The adb, ip, nmcli and curl answers are local to this suite; no phone
and no network are involved.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from .harness import Case


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_route_names_the_interface", 5),
    ShellCase("2", "test_case_02_override_wins", 3),
    ShellCase("3", "test_case_03_no_rndis_falls_back", 3),
    ShellCase("4", "test_case_04_help", 1),
)

SHELL_ASSERTIONS = 12

ADB = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
case "${args[0]:-}" in
  devices) cat "$LOG/devices" ;;
  shell)
    cmd="${args[*]:1}"
    case "$cmd" in
      *"ip -4 addr show rndis0"*) cat "$LOG/rndis" ;;
      *"ip -4 -o addr show"*) cat "$LOG/ips" ;;
      *"cmd wifi status"*) printf 'Wifi is connected to "PhoneLink"\n' ;;
      *"settings get global"*) printf '1\n5555\n' ;;
    esac
    ;;
esac
"""

IP = r"""
printf '%s\n' "$*" >>"$LOG/ip_calls"
case "$*" in
  "route get "*) [ -f "$LOG/route_get" ] && cat "$LOG/route_get" ;;
  "route show default") cat "$LOG/default_route" ;;
  "rule show") cat "$LOG/rules" ;;
  "-4 -br addr show "*)
    iface=${5}
    [ -f "$LOG/addr_$iface" ] && cat "$LOG/addr_$iface"
    ;;
esac
"""

NMCLI = r"""
case "$*" in
  "-t -f NAME,DEVICE con show --active") printf 'phonelink:wlp110s0\n' ;;
  "-t -f NAME,TYPE con show") printf 'phonelink:wifi\n' ;;
esac
"""

SYSTEMCTL = r"""
printf 'inactive\n'
"""

TIMEOUT = r"""
exit 1
"""

CURL = r"""
printf '%s' "$(cat "$LOG/code" 2>/dev/null || echo 000)"
"""


class NetStatusCase(Case):
    """The overview sandbox: a stubbed phone, tether route and proxy probes."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        for name, body in (
            ("adb", ADB),
            ("ip", IP),
            ("nmcli", NMCLI),
            ("systemctl", SYSTEMCTL),
            ("timeout", TIMEOUT),
            ("curl", CURL),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, body)
        # No mDNS lookup: the phone is a stub and this suite is not about adb
        # discovery.
        self.sandbox.env["PHONE_ADB_MDNS"] = "0"
        self.set_state()

    def set_state(self) -> None:
        self.sandbox.write_log(
            "devices", "List of devices attached\nXPLO2EEA0001541\tdevice\n"
        )
        self.sandbox.write_log(
            "rndis",
            "53: rndis0    inet 10.9.9.9/24 brd 10.9.9.255 scope global rndis0\n",
        )
        self.sandbox.write_log(
            "ips",
            "2: wlan0    inet 192.168.77.232/24 brd 192.168.77.255 scope global wlan0\n",
        )
        self.sandbox.write_log(
            "route_get", "10.9.9.9 dev enp55s0u2 src 10.9.9.10 uid 1000\n"
        )
        self.sandbox.write_log("addr_enp55s0u2", "enp55s0u2 UP 10.9.9.10/24\n")
        self.sandbox.write_log("addr_enp55s0u1", "enp55s0u1 UP 10.0.0.1/24\n")
        self.sandbox.write_log("addr_enp9s0", "enp9s0 UP 10.42.0.1/24\n")
        self.sandbox.write_log("addr_wlp110s0", "wlp110s0 UP 192.168.77.1/24\n")
        self.sandbox.write_log(
            "default_route", "default via 192.168.77.232 dev wlp110s0\n"
        )
        self.sandbox.write_log("rules", "2022: from all fwmark 0x7e6 lookup 2022\n")
        self.sandbox.write_log("code", "200")
        self.sandbox.remove_log("ip_calls")

    def run_status(self, *args: str, env: dict[str, str] | None = None):
        return self.sandbox.run_command("phone-net-status", *args, env=env)

    # -- 1 -------------------------------------------------------------
    def test_case_01_route_names_the_interface(self) -> None:
        run = self.run_status()
        self.assert_exit(run, 0, "status exits 0")
        self.assert_matches(
            run,
            r"^tether address\s+10\.9\.9\.10/24$",
            "shows the tether interface address",
        )
        calls = self.sandbox.read_log("ip_calls")
        self.assert_log_line(calls, "route get 10.9.9.9", "asks the route to rndis0")
        self.assert_log_line(
            calls,
            "-4 -br addr show enp55s0u2",
            "reads the interface the route names",
        )
        self.assert_equal(
            "-4 -br addr show enp55s0u1" in calls.splitlines(),
            False,
            "does not use the old hard-coded name",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_override_wins(self) -> None:
        run = self.run_status(env={"PHONE_TETHER_IF": "enp9s0"})
        calls = self.sandbox.read_log("ip_calls")
        self.assert_equal(
            "route get 10.9.9.9" in calls.splitlines(),
            False,
            "the override skips the route",
        )
        self.assert_log_line(
            calls, "-4 -br addr show enp9s0", "reads the overridden interface"
        )
        self.assert_matches(
            run,
            r"^tether address\s+10\.42\.0\.1/24$",
            "shows the overridden address",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_no_rndis_falls_back(self) -> None:
        self.sandbox.write_log("rndis", "")
        run = self.run_status()
        self.assert_exit(run, 0, "a phone without rndis still exits 0")
        self.assert_log_line(
            self.sandbox.read_log("ip_calls"),
            "-4 -br addr show enp55s0u1",
            "falls back to the old name",
        )
        self.assert_matches(
            run,
            r"^tether address\s+10\.0\.0\.1/24$",
            "shows the fallback address",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_help(self) -> None:
        run = self.run_status("--help")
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
        self.assertEqual(len(CASES), 4)
        self.assertEqual(len({case.section for case in CASES}), 4)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
