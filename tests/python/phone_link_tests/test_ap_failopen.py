"""phone-ap-failopen, case for case with phone-ap-failopen.test.sh.

The shell suite this replaced proved that a dead tunnel removes the hairpin and
leaves only the AP drop in one nft transaction, a second unhealthy tick rewrites
nothing, a healthy tunnel restores only after the grace and throttle windows,
a post-restore failure opens immediately, a missing hairpin is unhealthy, a
missing nft is a quiet no-op, a missing hairpin rules file stays open until the
module provides it, a future ``last_change`` cannot suppress a restore, a
malformed state file still fails open, and the built-in no-forward ruleset is
byte for byte the shell's.  ``CASES`` names each numbered section and its
assertion count.

nft, systemctl, ip and date are local answers: the tables live in files, the
clock is moved by hand, and nft models the shell's one-transaction batch.
"""

from __future__ import annotations

import sys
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
    ShellCase("1", "test_case_01_dead_tunnel", 7),
    ShellCase("2", "test_case_02_restore", 8),
    ShellCase("3", "test_case_03_failure_after_restore", 3),
    ShellCase("4", "test_case_04_missing_hairpin", 5),
    ShellCase("5", "test_case_05_missing_nft", 3),
    ShellCase("6", "test_case_06_missing_rules_file", 3),
    ShellCase("7", "test_case_07_future_timestamp", 1),
    ShellCase("8", "test_case_08_malformed_state", 2),
    ShellCase("9", "test_case_09_builtin_rules", 2),
)

SHELL_ASSERTIONS = 34

CLIENT = "192.168.77.232"

NOFORWARD = """\
table inet phone_link_ap {
  chain forward {
    type filter hook forward priority -10; policy accept;
    iifname "wlp110s0" drop
  }
}
"""

HAIRPIN = f"""\
table inet phone_link_ap {{
  chain forward {{
    type filter hook forward priority -10; policy accept;
    iifname "wlp110s0" ip saddr {CLIENT} accept
    iifname "wlp110s0" drop
  }}
}}
table ip phone_link_hairpin {{
  chain postrouting {{
    type nat hook postrouting priority srcnat; policy accept;
    oifname "phone-tun" ip saddr {CLIENT} masquerade
  }}
}}
"""

NFT = r"""
printf '%s\n' "$*" >>"$LOG/nft_calls"
case "${1:-}" in
  list)
    table=$LOG/tables/$3.$4
    [ -f "$table" ] || exit 1
    cat "$table"
    ;;
  -f)
    cp "$2" "$LOG/last_batch"
    while IFS= read -r line; do
      case "$line" in
        'delete table inet '*) rm -f "$LOG/tables/inet.${line#delete table inet }" ;;
        'delete table ip '*) rm -f "$LOG/tables/ip.${line#delete table ip }" ;;
      esac
    done <"$2"
    if grep -q '^table inet phone_link_ap {' "$2"; then
      cp "$2" "$LOG/tables/inet.phone_link_ap"
    fi
    if grep -q '^table ip phone_link_hairpin {' "$2"; then
      cp "$2" "$LOG/tables/ip.phone_link_hairpin"
    fi
    printf '%s\n' "$*" >>"$LOG/nft_loads"
    ;;
esac
"""

SYSTEMCTL = r"""
printf '%s\n' "$*" >>"$LOG/systemctl_calls"
case "${1:-}" in
  is-active) [ "$(cat "$LOG/tun_state" 2>/dev/null)" = active ] ;;
esac
"""

IP = r"""
case "$*" in
  'link show dev '*) [ "$(cat "$LOG/link_state" 2>/dev/null)" = up ] ;;
esac
"""

BUILTIN = (
    "delete table inet phone_link_ap\n"
    "delete table ip phone_link_hairpin\n"
    "table inet phone_link_ap {\n"
    "  chain forward {\n"
    "    type filter hook forward priority -10; policy accept;\n"
    '    iifname "wlp110s0" drop\n'
    "  }\n"
    "}\n"
)


class ApFailopenCase(Case):
    """The fail-open sandbox: nft tables in files, a hand-moved clock."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        for name, answer in (
            ("nft", NFT),
            ("systemctl", SYSTEMCTL),
            ("ip", IP),
            ("date", "cat \"$LOG/now\" 2>/dev/null || printf '0\\n'\n"),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)
        self.noforward = self.sandbox.root / "noforward.nft"
        self.hairpin = self.sandbox.root / "hairpin.nft"
        self.noforward.write_text(NOFORWARD, encoding="utf-8")
        self.hairpin.write_text(HAIRPIN, encoding="utf-8")
        self.state = self.sandbox.root / "run" / "phone-link" / "ap-failopen.state"
        self.env = {
            "PHONE_AP_IF": "wlp110s0",
            "PHONE_AP_CLIENT": CLIENT,
            "PHONE_AP_TUN_IF": "phone-tun",
            "PHONE_NFT": str(self.sandbox.bin / "nft"),
            "PHONE_AP_SYSTEMCTL": str(self.sandbox.bin / "systemctl"),
            "PHONE_AP_IP": str(self.sandbox.bin / "ip"),
            "PHONE_AP_DATE": str(self.sandbox.bin / "date"),
            "PHONE_TUN_UNIT": "phone-tun.service",
            "PHONE_AP_FAILOPEN_STATE": str(self.state),
            "PHONE_AP_NOFORWARD_RULES": str(self.noforward),
            "PHONE_AP_HAIRPIN_RULES": str(self.hairpin),
            "PHONE_AP_FAILOPEN_GRACE": "15",
            "PHONE_AP_FAILOPEN_THROTTLE": "30",
            "PHONE_AP_FAILOPEN_REQUIRE_HAIRPIN": "1",
            "PYTHONPATH": PYTHONPATH,
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def reset(self) -> None:
        for name in (
            "nft_calls",
            "nft_loads",
            "systemctl_calls",
            "last_batch",
            "output",
        ):
            self.sandbox.write_log(name, "")
        self.state.unlink(missing_ok=True)
        tables = self.sandbox.log / "tables"
        if tables.exists():
            for table in tables.iterdir():
                table.unlink()
        tables.mkdir(parents=True, exist_ok=True)
        self.sandbox.write_log("tun_state", "inactive\n")
        self.sandbox.write_log("link_state", "up\n")
        self.sandbox.write_log("now", "1000\n")

    def run_failopen(self, env: dict[str, str] | None = None) -> Run:
        merged = dict(self.env)
        if env:
            merged.update(env)
        return self.sandbox.execute(
            [self.python, "-m", "phone_link.unit.ap_failopen"], env=merged
        )

    @property
    def python(self) -> str:
        return sys.executable or "python3"

    def set_now(self, value: int) -> None:
        self.sandbox.write_log("now", f"{value}\n")

    def tunnel_up(self) -> None:
        self.sandbox.write_log("tun_state", "active\n")
        self.sandbox.write_log("link_state", "up\n")

    def tunnel_down(self) -> None:
        self.sandbox.write_log("tun_state", "inactive\n")

    def hairpin_tables(self) -> None:
        tables = self.sandbox.log / "tables"
        tables.mkdir(parents=True, exist_ok=True)
        (tables / "inet.phone_link_ap").write_text(HAIRPIN, encoding="utf-8")
        (tables / "ip.phone_link_hairpin").write_text(HAIRPIN, encoding="utf-8")

    def mode(self) -> str:
        for line in self.sandbox.read_file(self.state).splitlines():
            if line.startswith("mode="):
                return line.removeprefix("mode=")
        return ""

    def loads(self) -> int:
        return len(self.sandbox.read_log("nft_loads").splitlines())

    def ap_table(self) -> str:
        return self.sandbox.read_file(
            self.sandbox.log / "tables" / "inet.phone_link_ap"
        )

    def hairpin_table(self) -> str:
        return self.sandbox.read_file(
            self.sandbox.log / "tables" / "ip.phone_link_hairpin"
        )

    # -- 1 -------------------------------------------------------------
    def test_case_01_dead_tunnel(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_down()
        run = self.run_failopen()
        self.assert_exit(run, 0, "a down tunnel exits 0")
        table = self.ap_table()
        self.assert_true(
            f"{CLIENT} accept" not in table and "drop" in table,
            "the AP accept is removed and the AP table carries the drop",
        )
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "the hairpin NAT table is deleted",
        )
        self.assert_equal(self.mode(), "open", "the state records the open mode")
        self.assert_equal(
            oct(self.state.stat().st_mode & 0o777)[2:],
            "644",
            "the state file is 0644 like the shell redirect",
        )
        self.assert_equal(
            str(self.loads()), "1", "the fail-open is one nft transaction"
        )
        self.run_failopen()
        self.assert_equal(str(self.loads()), "1", "a second unhealthy tick is a no-op")

    # -- 2 -------------------------------------------------------------
    def test_case_02_restore(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_down()
        self.run_failopen()
        self.tunnel_up()
        self.set_now(1010)
        self.run_failopen()
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "no restore inside the grace period",
        )
        self.set_now(1020)
        self.run_failopen()
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "no restore inside the throttle window",
        )
        self.set_now(1031)
        run = self.run_failopen()
        self.assert_exit(run, 0, "a sustained healthy tunnel exits 0")
        self.assert_true(
            f"{CLIENT} accept" in self.ap_table(),
            "the AP client accept is restored",
        )
        self.assert_true(
            "masquerade" in self.hairpin_table(),
            "the scoped masquerade is restored",
        )
        self.assert_equal(self.mode(), "closed", "the state records the closed mode")
        self.assert_equal(str(self.loads()), "2", "the restore is one nft transaction")
        self.run_failopen()
        self.assert_equal(str(self.loads()), "2", "a second healthy tick is a no-op")

    # -- 3 -------------------------------------------------------------
    def test_case_03_failure_after_restore(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_down()
        self.run_failopen()
        self.tunnel_up()
        self.set_now(1010)
        self.run_failopen()
        self.set_now(1020)
        self.run_failopen()
        self.set_now(1031)
        self.run_failopen()
        self.tunnel_down()
        self.set_now(1035)
        self.run_failopen()
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "a post-restore failure removes the hairpin",
        )
        self.tunnel_up()
        self.set_now(1040)
        self.run_failopen()
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "a one-tick recovery stays open",
        )
        self.tunnel_down()
        self.set_now(1045)
        self.run_failopen()
        self.assert_equal(
            str(self.loads()),
            "3",
            "a repeat failure while open does not rewrite nft",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_missing_hairpin(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_up()
        run = self.run_failopen()
        self.assert_exit(run, 0, "a first healthy run adopts the existing hairpin")
        self.assert_equal(self.mode(), "closed", "the adopted state is closed")
        self.assert_equal(
            str(self.loads()),
            "0",
            "adopting an existing hairpin does not rewrite nft",
        )
        (self.sandbox.log / "tables" / "ip.phone_link_hairpin").unlink()
        self.set_now(2005)
        self.run_failopen()
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "a missing hairpin removes the accept",
        )
        table = self.ap_table()
        self.assert_true(
            f"{CLIENT} accept" not in table and "drop" in table,
            "the missing-route fail-open drops forwarding",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_missing_nft(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_down()
        run = self.run_failopen({"PHONE_NFT": str(self.sandbox.root / "no-such-nft")})
        self.assert_exit(run, 0, "a missing nft exits 0")
        self.assert_false(self.state.exists(), "a missing nft writes no state")
        self.assert_equal(
            self.sandbox.read_log("nft_calls"), "", "a missing nft makes no nft call"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_missing_rules_file(self) -> None:
        self.reset()
        self.tunnel_down()
        self.run_failopen()
        self.tunnel_up()
        self.set_now(3000)
        self.run_failopen(
            {"PHONE_AP_HAIRPIN_RULES": str(self.sandbox.root / "no-hairpin.nft")}
        )
        self.assert_false(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "no rules file leaves the hairpin open",
        )
        self.assert_equal(self.mode(), "open", "no rules file keeps the open state")
        self.set_now(3030)
        self.run_failopen()
        self.assert_true(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "the hairpin returns when the rules file does",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_future_timestamp(self) -> None:
        self.reset()
        self.tunnel_up()
        self.set_now(5000)
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(
            "mode=open\nhealthy_since=0\nunhealthy_since=0\nlast_change=999999\n",
            encoding="utf-8",
        )
        self.run_failopen()
        self.set_now(5020)
        self.run_failopen()
        self.assert_true(
            (self.sandbox.log / "tables" / "ip.phone_link_hairpin").exists(),
            "a future timestamp does not suppress a restore",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_malformed_state(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_down()
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(
            "mode=open\nhealthy_since=not-a-number\n", encoding="utf-8"
        )
        run = self.run_failopen()
        self.assert_true(run.code == 0, "a malformed state file does not fail the run")
        self.assert_equal(
            self.mode(), "open", "a malformed state file still fails open"
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_builtin_rules(self) -> None:
        self.reset()
        self.hairpin_tables()
        self.tunnel_down()
        run = self.run_failopen({"PHONE_AP_NOFORWARD_RULES": ""})
        self.assert_exit(run, 0, "an empty rules file falls back to the built-in rules")
        self.assert_equal(
            self.ap_table(),
            BUILTIN,
            "the built-in no-forward ruleset matches byte for byte",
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
