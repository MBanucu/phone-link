"""phone-ap-create, case for case with phone-ap-create.test.sh.

The shell suite this replaced proved that the profile is created link-only with
the secret PSK and the declared band/channel/width, that an existing profile is
left alone without ``--refresh``, that an old shared profile is rewritten, that
``--check`` is read-only and names the owner and the missing units, that a
missing secret or the module's absent DHCP/drop units are refused before nmcli
changes anything, and that the declarative path reloads through the ensure
unit.  ``CASES`` names each numbered section and its assertion count.

nmcli, id, sudo and systemctl are local answers: the systemctl ``cat`` is the
module's two link-only units, and the rest is logged as actions.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from .harness import Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_create", 14),
    ShellCase("2", "test_case_02_existing", 3),
    ShellCase("3", "test_case_03_refresh", 6),
    ShellCase("4", "test_case_04_check_missing", 3),
    ShellCase("4b", "test_case_04b_check_shared", 4),
    ShellCase("5", "test_case_05_missing_secret", 2),
    ShellCase("5b", "test_case_05b_rewrite_shared", 5),
    ShellCase("5c", "test_case_05c_refuse_no_units", 5),
    ShellCase("5d", "test_case_05d_refuse_shared_no_units", 3),
    ShellCase("5e", "test_case_05e_refresh_no_units", 3),
    ShellCase("6", "test_case_06_declarative_refresh", 3),
    ShellCase("7", "test_case_07_declarative_create", 3),
    ShellCase("8", "test_case_08_declarative_check", 3),
    ShellCase("9", "test_case_09_help", 1),
)

SHELL_ASSERTIONS = 58

NMCLI = r"""
case "$*" in
  "-t -f NAME con show") cat "$LOG/names" ;;
  "connection add "*)
    printf '%s\n' "$*" >>"$LOG/actions"
    printf 'phonelink\n' >"$LOG/names"
    ;;
  "connection modify "*) printf '%s\n' "$*" >>"$LOG/actions" ;;
  "-g 802-11-wireless.mode connection show phonelink") printf 'ap\n' ;;
  "-g ipv4.method connection show phonelink") cat "$LOG/method" 2>/dev/null ;;
esac
"""

SYSTEMCTL = r"""
case "$*" in
  # The module's DHCP-only dnsmasq and nft forward drop.
  "cat phone-link-ap-dhcp.service phone-link-ap-noforward.service")
    [ -f "$LOG/units" ] ;;
  *)
    printf '%s\n' "$*" >>"$LOG/actions"
    if [ -f "$LOG/recreate" ]; then printf 'phonelink\n' >"$LOG/names"; fi
    ;;
esac
"""

SECRETS = "PHONE_SOCKS_PASS=pass\nPHONE_PIN=1234\nPHONE_AP_PASS=ap-secret\n"


class ApCreateCase(Case):
    """The create-command sandbox: nmcli, id, sudo and systemctl."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.stub("nmcli")
        self.sandbox.answer("nmcli", NMCLI)
        self.sandbox.stub("id")
        self.sandbox.answer("id", "printf '0\\n'\n")
        self.sandbox.stub("sudo")
        self.sandbox.answer("sudo", 'exec "$@"\n')
        self.sandbox.stub("systemctl")
        self.sandbox.answer("systemctl", SYSTEMCTL)
        self.sandbox.secrets(SECRETS)

    def run_create(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command("phone-ap-create", *args, env=env)

    def state(self, names: str, method: str = "manual", units: bool = True) -> None:
        self.sandbox.write_log("names", names)
        self.sandbox.write_log("method", f"{method}\n")
        if units:
            self.sandbox.touch_log("units")
        else:
            self.sandbox.remove_log("units")
        self.sandbox.remove_log("actions")
        self.sandbox.remove_log("recreate")

    def actions(self) -> str:
        return self.sandbox.read_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_case_01_create(self) -> None:
        self.state("")
        run = self.run_create()
        self.assert_exit(run, 0, "create exits 0")
        self.assert_text_contains(
            self.actions(),
            "connection add type wifi ifname wlp110s0 con-name phonelink",
            "adds the AP profile",
        )
        self.assert_text_contains(self.actions(), "ssid PhoneLink", "uses the AP SSID")
        self.assert_text_contains(
            self.actions(), "802-11-wireless.mode ap", "sets AP mode"
        )
        self.assert_text_contains(
            self.actions(), "802-11-wireless.band a", "uses the 5 GHz band"
        )
        self.assert_text_contains(
            self.actions(), "802-11-wireless.channel 149", "uses channel 149"
        )
        self.assert_text_contains(
            self.actions(), "802-11-wireless.channel-width 80", "uses 80 MHz"
        )
        self.assert_text_contains(
            self.actions(), "wifi-sec.psk ap-secret", "reads the PSK from secrets"
        )
        self.assert_text_contains(
            self.actions(), "ipv4.method manual", "uses the manual (no NAT) method"
        )
        self.assert_text_absent(
            self.actions(), "ipv4.method shared", "does not use the shared method"
        )
        self.assert_text_contains(
            self.actions(), "ipv4.addresses 192.168.77.1/24", "sets the AP address"
        )
        self.assert_text_absent(self.actions(), "ipv4.gateway", "sets no gateway")
        self.assert_text_absent(self.actions(), "ipv4.dns", "sets no DNS")
        self.assert_true(
            bool(self.sandbox.read_log("names")), "profile exists afterwards"
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_existing(self) -> None:
        self.state("phonelink\n")
        run = self.run_create()
        self.assert_exit(run, 0, "existing exits 0")
        self.assert_equal(self.actions(), "", "existing changes nothing")
        self.assert_contains(run, "already exists", "says it already exists")

    # -- 3 -------------------------------------------------------------
    def test_case_03_refresh(self) -> None:
        self.state("phonelink\n")
        run = self.run_create("--refresh")
        self.assert_exit(run, 0, "--refresh exits 0")
        self.assert_text_contains(
            self.actions(), "connection modify phonelink", "modifies the profile"
        )
        self.assert_text_contains(
            self.actions(), "802-11-wireless.band a", "--refresh keeps the 5 GHz band"
        )
        self.assert_text_contains(
            self.actions(), "802-11-wireless.channel 149", "--refresh keeps channel 149"
        )
        self.assert_text_contains(
            self.actions(), "802-11-wireless.channel-width 80", "--refresh keeps 80 MHz"
        )
        self.assert_text_contains(
            self.actions(), "wifi-sec.psk ap-secret", "--refresh updates the PSK"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_check_missing(self) -> None:
        self.state("")
        run = self.run_create("--check")
        self.assert_exit(run, 1, "missing --check exits 1")
        self.assert_equal(self.actions(), "", "--check changes nothing")
        self.assert_contains(run, "phonelink is missing", "reports the missing profile")

    # -- 4b ------------------------------------------------------------
    def test_case_04b_check_shared(self) -> None:
        self.state("phonelink\n", method="shared", units=False)
        run = self.run_create("--check")
        self.assert_exit(run, 0, "shared --check still exits 0")
        self.assert_contains(
            run, "ipv4.method shared (NAT)", "reports the shared method"
        )
        self.assert_contains(
            run, "link-only units: missing", "reports the missing units"
        )
        self.assert_equal(self.actions(), "", "--check changes nothing")

    # -- 5 -------------------------------------------------------------
    def test_case_05_missing_secret(self) -> None:
        self.state("")
        run = self.run_create(env={"PHONE_SECRETS": str(self.sandbox.root / "missing")})
        self.assert_exit(run, 1, "missing secret exits 1")
        self.assert_equal(self.actions(), "", "missing secret changes nothing")

    # -- 5b ------------------------------------------------------------
    def test_case_05b_rewrite_shared(self) -> None:
        self.state("phonelink\n", method="shared")
        run = self.run_create()
        self.assert_exit(run, 0, "a shared profile is rewritten")
        self.assert_text_contains(
            self.actions(),
            "connection modify phonelink",
            "modifies the shared profile",
        )
        self.assert_text_contains(
            self.actions(), "ipv4.method manual", "rewrites it with the manual method"
        )
        self.assert_text_absent(
            self.actions(), "ipv4.method shared", "never writes shared again"
        )
        self.assert_contains(
            run,
            "rewriting phonelink as a link-only profile",
            "says it is rewriting",
        )

    # -- 5c ------------------------------------------------------------
    def test_case_05c_refuse_no_units(self) -> None:
        self.state("", units=False)
        run = self.run_create()
        self.assert_exit(run, 1, "no link-only units exits 1")
        self.assert_contains(run, "phoneLink.ap.enable", "points at the module setting")
        self.assert_contains(
            run,
            "link-only access point needs the NixOS module",
            "explains why it is refused",
        )
        self.assert_equal(self.actions(), "", "the refusal changes nothing")
        self.assert_equal(
            self.sandbox.read_log("names"), "", "the refusal creates no profile"
        )

    # -- 5d ------------------------------------------------------------
    def test_case_05d_refuse_shared_no_units(self) -> None:
        self.state("phonelink\n", method="shared", units=False)
        run = self.run_create()
        self.assert_exit(run, 1, "an unfixable shared profile exits 1")
        self.assert_true(
            "phone-ap-delete" in run.output or "phoneLink.ap.enable" in run.output,
            "names the way out",
        )
        self.assert_equal(self.actions(), "", "the refusal leaves NM alone")

    # -- 5e ------------------------------------------------------------
    def test_case_05e_refresh_no_units(self) -> None:
        self.state("phonelink\n", units=False)
        run = self.run_create("--refresh")
        self.assert_exit(run, 1, "refresh without units exits 1")
        self.assert_contains(run, "phoneLink.ap.enable", "refresh points at the module")
        self.assert_equal(self.actions(), "", "refresh without units changes nothing")

    # -- 6 -------------------------------------------------------------
    def test_case_06_declarative_refresh(self) -> None:
        declarative = self.sandbox.env["PHONE_AP_DECLARATIVE"]
        self.sandbox.write_file(Path(declarative), "phonelink\n")
        self.state("phonelink\n")
        run = self.run_create("--refresh")
        self.assert_exit(run, 0, "declarative --refresh exits 0")
        self.assert_log_line(
            self.actions(),
            "restart NetworkManager-ensure-profiles.service",
            "restarts the ensure unit",
        )
        self.assert_text_absent(
            self.actions(), "connection modify", "declarative --refresh leaves NM alone"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_declarative_create(self) -> None:
        declarative = self.sandbox.env["PHONE_AP_DECLARATIVE"]
        self.sandbox.write_file(Path(declarative), "phonelink\n")
        self.state("")
        self.sandbox.write_log("recreate", "")
        run = self.run_create()
        self.assert_exit(run, 0, "declarative create exits 0")
        self.assert_log_line(
            self.actions(),
            "restart NetworkManager-ensure-profiles.service",
            "recreates through the ensure unit",
        )
        self.assert_true(
            bool(self.sandbox.read_log("names")),
            "declarative profile exists afterwards",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_declarative_check(self) -> None:
        declarative = self.sandbox.env["PHONE_AP_DECLARATIVE"]
        self.sandbox.write_file(Path(declarative), "phonelink\n")
        self.state("phonelink\n")
        run = self.run_create("--check")
        self.assert_exit(run, 0, "declarative --check exits 0")
        self.assert_contains(
            run, "declared by phoneLink.ap", "reports the declarative owner"
        )
        self.assert_equal(self.actions(), "", "declarative --check changes nothing")

    # -- 9 -------------------------------------------------------------
    def test_case_09_help(self) -> None:
        run = self.run_create("--help")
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
            {case.test for case in CASES}, names, "CASES and the test methods disagree"
        )
        self.assertEqual(len(CASES), 14)
        self.assertEqual(len({case.section for case in CASES}), 14)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
