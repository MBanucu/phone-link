"""phone-tun-toggle, case for case with phone-tun-toggle.test.sh.

The shell suite this replaced proved that the declared primary is written to
the host file and rendered into the sing-box config, that a stable selection
does not touch systemd, that a changed host is confirmed on the next tick
before the restart, that the fallback is then stable, that the returning
primary is preferred after the same confirmation, that a one-tick flap never
restarts, that no reachable host stops the tunnel, and that gateway discovery
runs only after the declared hosts, in order, deduplicated against the AP and
the declared list.  ``CASES`` names each numbered section and its assertion
count.

systemctl, probe and ip are local answers; the systemctl answer renders the
real ``lib/phone-tun-config.py`` on start and restart, exactly as the unit's
ExecStartPre does.
"""

from __future__ import annotations

import json
import sys
import unittest
from dataclasses import dataclass

from .harness import PYTHONPATH, ROOT, Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_primary", 5),
    ShellCase("2", "test_case_02_stable", 2),
    ShellCase("3", "test_case_03_failover", 6),
    ShellCase("4", "test_case_04_fallback_stable", 1),
    ShellCase("5", "test_case_05_returning_primary", 3),
    ShellCase("6", "test_case_06_flap", 2),
    ShellCase("7", "test_case_07_no_host", 1),
    ShellCase("8", "test_case_08_declared_wins", 2),
    ShellCase("9", "test_case_09_gateway", 5),
    ShellCase("10", "test_case_10_dead_gateway", 1),
    ShellCase("11", "test_case_11_deduplicated", 4),
    ShellCase("12", "test_case_12_peer", 3),
    ShellCase("13", "test_case_13_empty_override", 2),
)

SHELL_ASSERTIONS = 37

PRIMARY = "192.168.77.232"
FALLBACK = "10.23.190.38"
GATEWAY = "10.19.134.25"
PEER = "10.99.0.1"

TEMPLATE = """\
{
  "outbounds": [
    {
      "type": "socks",
      "tag": "phone",
      "server": "@PHONE_SOCKS_HOST@",
      "server_port": 0,
      "password": "@PHONE_SOCKS_PASS@"
    },
    { "type": "direct", "tag": "direct" }
  ]
}
"""

SYSTEMCTL = r"""
printf '%s\n' "$*" >>"$LOG/actions"
case "${1:-}" in
  is-active)
    [ "$(cat "$LOG/state" 2>/dev/null)" = active ]
    ;;
  start | restart)
    printf 'active\n' >"$LOG/state"
    # ExecStartPre, as the unit runs it after every real start.
    PHONE_SOCKS_PASS=test "$PYTHON_BIN" "$CONFIG_PY" \
      "$TEMPLATE" "$PHONE_TUN_CONFIG_FILE" "$PHONE_TUN_PORT_FILE" \
      "$PHONE_TUN_HOST_FILE" "$PRIMARY_HOST" "$PHONE_TUN_FALLBACK_PORT" \
      $PHONE_TUN_HOSTS || exit 1
    ;;
  stop)
    printf 'inactive\n' >"$LOG/state"
    ;;
esac
"""

PROBE = r"""
printf '%s\n' "$1" >>"$LOG/probes"
grep -qxF "$1" "$LOG/reachable"
"""

IP = r"""
printf '%s\n' "$*" >>"$LOG/ipargs"
case "$*" in
  "route show default")
    printf 'default via 10.19.134.25 dev enp55s0u2 proto dhcp metric 100\n'
    ;;
  "-4 addr show")
    cat <<'ADDR'
1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536
    inet 127.0.0.1/8 scope host lo
2: enp55s0u2: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500
    inet 10.19.134.112/24 brd 10.19.134.255 scope global dynamic enp55s0u2
3: usb0: <POINTOPOINT,MULTICAST,NOARP,UP,LOWER_UP> mtu 1500
    inet 10.99.0.2 peer 10.99.0.1/32 scope global usb0
ADDR
    ;;
esac
"""


class TunToggleCase(Case):
    """The toggle sandbox: systemctl, the TCP probe and the route source."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        for name, answer in (
            ("systemctl", SYSTEMCTL),
            ("probe", PROBE),
            ("ip", IP),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)
        self.template = self.sandbox.root / "template.json"
        self.template.write_text(TEMPLATE, encoding="utf-8")
        run_dir = self.sandbox.root / "run" / "phone-link"
        tun_dir = self.sandbox.root / "run" / "phone-tun"
        run_dir.mkdir(parents=True, exist_ok=True)
        tun_dir.mkdir(parents=True, exist_ok=True)
        self.host_file = run_dir / "proxy-host"
        self.pending_file = run_dir / "proxy-host.pending"
        self.config_file = tun_dir / "config.json"
        self.port_file = run_dir / "proxy-port"
        self.port_file.write_text("1081\n", encoding="utf-8")
        self.env = {
            "PHONE_TUN_HOSTS": f"{PRIMARY} {FALLBACK}",
            "PHONE_TUN_PORT_FILE": str(self.port_file),
            "PHONE_TUN_FALLBACK_PORT": "1080",
            "PHONE_TUN_HOST_FILE": str(self.host_file),
            "PHONE_TUN_PENDING_FILE": str(self.pending_file),
            "PHONE_TUN_CONFIG_FILE": str(self.config_file),
            "PHONE_TUN_RUNTIME_DIR": str(run_dir),
            "PHONE_TUN_SYSTEMCTL": str(self.sandbox.bin / "systemctl"),
            "PHONE_TUN_PROBE": str(self.sandbox.bin / "probe"),
            "PHONE_TUN_PROBE_TIMEOUT": "1",
            "PRIMARY_HOST": PRIMARY,
            "PYTHON_BIN": sys.executable or "python3",
            "CONFIG_PY": str(ROOT / "lib" / "phone-tun-config.py"),
            "TEMPLATE": str(self.template),
            "PYTHONPATH": PYTHONPATH,
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def reset(self) -> None:
        self.sandbox.write_log("state", "inactive\n")
        for name in ("actions", "reachable", "probes", "ipargs"):
            self.sandbox.write_log(name, "")
        for path in (self.host_file, self.pending_file, self.config_file):
            path.unlink(missing_ok=True)

    def run_toggle(self, env: dict[str, str] | None = None) -> Run:
        merged = dict(self.env)
        if env:
            merged.update(env)
        return self.sandbox.execute(
            [sys.executable or "python3", "-m", "phone_link.unit.tun_toggle"],
            env=merged,
        )

    def probes(self) -> str:
        return self.sandbox.read_log("probes")

    def changes(self) -> str:
        lines = [
            line
            for line in self.sandbox.read_log("actions").splitlines()
            if line.startswith(("start ", "restart ", "stop "))
        ]
        return "\n".join(lines)

    def host(self) -> str:
        return self.sandbox.read_file(self.host_file).strip()

    def config_server(self) -> str:
        config = json.loads(self.sandbox.read_file(self.config_file))
        return next(
            outbound["server"]
            for outbound in config["outbounds"]
            if outbound.get("tag") == "phone"
        )

    def reachable(self, *hosts: str) -> None:
        self.sandbox.write_log("reachable", "".join(f"{host}\n" for host in hosts))

    # -- 1 -------------------------------------------------------------
    def test_case_01_primary(self) -> None:
        self.reset()
        self.reachable(PRIMARY, FALLBACK)
        run = self.run_toggle()
        self.assert_exit(run, 0, "the toggle exits 0")
        self.assert_equal(
            self.host(), PRIMARY, "the primary is written to the host file"
        )
        self.assert_equal(
            oct(self.host_file.stat().st_mode & 0o777)[2:],
            "644",
            "the host file is 0644 like the port file",
        )
        self.assert_equal(
            self.config_server(), PRIMARY, "the config carries the primary"
        )
        self.assert_equal(
            self.changes(), "start phone-tun.service", "the tunnel is started once"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_stable(self) -> None:
        self.reset()
        self.reachable(PRIMARY, FALLBACK)
        self.run_toggle()
        self.sandbox.write_log("actions", "")
        run = self.run_toggle()
        self.assert_exit(run, 0, "a stable tick exits 0")
        self.assert_equal(self.changes(), "", "a stable selection does not restart")

    # -- 3 -------------------------------------------------------------
    def test_case_03_failover(self) -> None:
        self.reset()
        self.reachable(PRIMARY, FALLBACK)
        self.run_toggle()
        self.reachable(FALLBACK)
        self.sandbox.write_log("actions", "")
        self.run_toggle()
        self.assert_equal(
            self.host(), FALLBACK, "the fallback reaches the host file immediately"
        )
        self.assert_equal(self.changes(), "", "a first change is not acted on yet")
        self.assert_equal(
            self.config_server(),
            PRIMARY,
            "the running tunnel still carries the primary",
        )
        self.run_toggle()
        self.assert_equal(
            self.changes(),
            "restart phone-tun.service",
            "the confirmed fallback restarts the tunnel",
        )
        self.assert_equal(
            self.config_server(), FALLBACK, "the restarted config carries the fallback"
        )
        self.assert_false(
            self.pending_file.exists(), "the confirmed host clears the pending file"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_fallback_stable(self) -> None:
        self.reset()
        self.reachable(PRIMARY, FALLBACK)
        self.run_toggle()
        self.reachable(FALLBACK)
        self.run_toggle()
        self.run_toggle()
        self.sandbox.write_log("actions", "")
        self.run_toggle()
        self.assert_equal(
            self.changes(), "", "the fallback is stable without a restart loop"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_returning_primary(self) -> None:
        self.reset()
        self.reachable(PRIMARY, FALLBACK)
        self.run_toggle()
        self.reachable(FALLBACK)
        self.run_toggle()
        self.run_toggle()
        self.reachable(PRIMARY, FALLBACK)
        self.sandbox.write_log("actions", "")
        self.run_toggle()
        self.assert_equal(self.changes(), "", "the returning primary waits one tick")
        self.run_toggle()
        self.assert_equal(
            self.changes(),
            "restart phone-tun.service",
            "the returning primary restarts the tunnel",
        )
        self.assert_equal(
            self.config_server(),
            PRIMARY,
            "the declared preference order returns to the primary",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_flap(self) -> None:
        self.reset()
        self.reachable(PRIMARY, FALLBACK)
        self.run_toggle()
        self.reachable(FALLBACK)
        self.run_toggle()
        self.reachable(PRIMARY, FALLBACK)
        self.run_toggle()
        self.assert_false(
            "restart" in self.changes(), "a one-tick flap does not restart"
        )
        self.assert_equal(
            self.config_server(), PRIMARY, "a flap leaves the config on the primary"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_no_host(self) -> None:
        self.reset()
        self.reachable()
        self.run_toggle()
        self.assert_equal(
            self.changes(),
            "stop phone-tun.service",
            "no reachable host stops the tunnel",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_declared_wins(self) -> None:
        self.reset()
        self.reachable(PRIMARY)
        self.run_toggle({"PHONE_TUN_GATEWAYS": GATEWAY})
        self.assert_equal(
            self.host(), PRIMARY, "a declared host still wins over a gateway"
        )
        self.assert_equal(
            self.probes(),
            f"{PRIMARY}\n",
            "no gateway is probed while a declared host answers",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_gateway(self) -> None:
        self.reset()
        self.reachable(PRIMARY)
        self.run_toggle({"PHONE_TUN_GATEWAYS": GATEWAY})
        self.reachable(GATEWAY)
        self.sandbox.write_log("actions", "")
        self.run_toggle({"PHONE_TUN_GATEWAYS": GATEWAY})
        self.assert_equal(
            self.host(), GATEWAY, "a discovered gateway reaches the host file"
        )
        self.assert_equal(self.changes(), "", "a discovered gateway waits one tick")
        self.assert_equal(
            self.config_server(),
            PRIMARY,
            "the running tunnel stays on the declared host",
        )
        self.run_toggle({"PHONE_TUN_GATEWAYS": GATEWAY})
        self.assert_equal(
            self.changes(),
            "restart phone-tun.service",
            "the confirmed gateway restarts the tunnel",
        )
        self.assert_equal(
            self.config_server(), GATEWAY, "the restarted config carries the gateway"
        )

    # -- 10 ------------------------------------------------------------
    def test_case_10_dead_gateway(self) -> None:
        self.reset()
        self.reachable()
        self.run_toggle({"PHONE_TUN_GATEWAYS": GATEWAY})
        self.assert_equal(
            self.changes(),
            "stop phone-tun.service",
            "a dead declared host and gateway stop the tunnel",
        )

    # -- 11 ------------------------------------------------------------
    def test_case_11_deduplicated(self) -> None:
        ap_host = "10.10.10.10"
        self.reset()
        self.reachable(GATEWAY)
        self.run_toggle(
            {
                "PHONE_TUN_AP_HOST": ap_host,
                "PHONE_TUN_GATEWAYS": f"{PRIMARY} {FALLBACK} {ap_host} {GATEWAY}",
            }
        )
        self.assert_equal(
            self.host(), GATEWAY, "the first answering gateway is selected"
        )
        probed = self.probes().splitlines()
        self.assert_equal(
            str(probed.count(PRIMARY)), "1", "a declared host is not probed twice"
        )
        self.assert_equal(
            str(probed.count(ap_host)), "0", "the AP host is skipped as a gateway"
        )
        self.assert_equal(
            "\n".join(probed),
            f"{PRIMARY}\n{FALLBACK}\n{GATEWAY}",
            "declared hosts keep their order before the gateway",
        )

    # -- 12 ------------------------------------------------------------
    def test_case_12_peer(self) -> None:
        self.reset()
        self.reachable(PEER)
        self.run_toggle(
            {
                "PHONE_TUN_IP": str(self.sandbox.bin / "ip"),
                "PHONE_TUN_AP_HOST": PRIMARY,
            }
        )
        self.assert_equal(self.host(), PEER, "a point-to-point peer is discovered")
        self.assert_equal(
            self.probes(),
            f"{PRIMARY}\n{FALLBACK}\n{GATEWAY}\n{PEER}\n",
            "the default gateway is probed before the peer",
        )
        args = self.sandbox.read_log("ipargs")
        self.assert_true(
            len([line for line in args.splitlines() if line == "route show default"])
            == 1
            and len([line for line in args.splitlines() if line == "-4 addr show"])
            == 1,
            "routes and addresses are gathered once per tick",
        )

    # -- 13 ------------------------------------------------------------
    def test_case_13_empty_override(self) -> None:
        self.reset()
        self.reachable()
        self.run_toggle(
            {
                "PHONE_TUN_GATEWAYS": "",
                "PHONE_TUN_IP": str(self.sandbox.root / "does-not-exist"),
            }
        )
        self.assert_equal(
            self.sandbox.read_log("ipargs"),
            "",
            "an empty gateway override skips the route command",
        )
        self.assert_equal(
            self.changes(),
            "stop phone-tun.service",
            "an unreachable host stops without discovery",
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
        self.assertEqual(len(CASES), 13)
        self.assertEqual(len({case.section for case in CASES}), 13)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
