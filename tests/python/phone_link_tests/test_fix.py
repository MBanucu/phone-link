"""The five repair commands, case for case with their shell suites.

Each class is one suite this module replaced, in the order the suites were
listed in #141: the APK ambulance box, internet, the tunnel, mobile data and
forwarding. ``CASES`` names every numbered section and how many assertions it
made; ``test_case_inventory`` refuses to run if a method is unmapped or an
assertion total drifts, which is what keeps the deleted shell files' coverage
here.

The stubs are the commands each suite makes up, defined next to the cases that
change them: the repair paths are the one place these answers are used, so
none of them belongs in the shared :mod:`phone_link_tests.stubs`.
"""

from __future__ import annotations

import os
import shutil
import unittest
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from .harness import Case, Run, Sandbox


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of a shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


# -- phone-fix-apk -----------------------------------------------------

APK_CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_apk_01_empty_check", 2),
    ShellCase("2", "test_apk_02_stock_empty_cache", 3),
    ShellCase("3", "test_apk_03_stocked_cache", 4),
    ShellCase("4", "test_apk_04_refresh", 2),
    ShellCase("5", "test_apk_05_without_home", 2),
    ShellCase("5a", "test_apk_05a_missing_named_apk", 2),
    ShellCase("7", "test_apk_07_releases", 4),
    ShellCase("8", "test_apk_08_second_releases", 1),
    ShellCase("9", "test_apk_09_bad_checksum", 3),
    ShellCase("10", "test_apk_10_offline", 3),
    ShellCase("11", "test_apk_11_check_lists_box", 3),
    ShellCase("12", "test_apk_12_releases_count", 3),
    ShellCase("13", "test_apk_13_prune_kit", 3),
    ShellCase("6", "test_apk_06_help", 1),
)

# Two releases carrying the same app version under their own tags, and a
# checksum that matches the bytes the download branch writes. Offline and a
# wrong checksum are the two failures worth testing.
APK_CURL = r"""
[ "${CURL_STUB_OFFLINE:-0}" = 1 ] && exit 22
case "$*" in
  *per_page*)
    printf '%s' '[{"tag_name":"v0.5.0","assets":[{"browser_download_url":"https://example.invalid/releases/download/v0.5.0/phone-link-proxy-0.1.0.apk"}]},{"tag_name":"v0.4.0","assets":[{"browser_download_url":"https://example.invalid/releases/download/v0.4.0/phone-link-proxy-0.1.0.apk"}]}]'
    ;;
  *.sha256)
    if [ "${CURL_STUB_BAD_SUM:-0}" = 1 ]; then
      printf '%s  phone-link-proxy-0.1.0.apk\n' "0000000000000000000000000000000000000000000000000000000000000000"
    else
      printf '%s  phone-link-proxy-0.1.0.apk\n' "$(printf 'apkbytes' | sha256sum | cut -d' ' -f1)"
    fi
    ;;
  *)
    out=""
    prev=""
    for a in "$@"; do
      [ "$prev" = "-o" ] && out=$a
      prev=$a
    done
    [ -n "$out" ] && printf 'apkbytes' >"$out"
    ;;
esac
exit 0
"""

# -- phone-fix-internet ------------------------------------------------

INTERNET_CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_internet_01_online", 2),
    ShellCase("2", "test_internet_02_mobile_data", 3),
    ShellCase("3", "test_internet_03_usb_tether", 3),
    ShellCase("4", "test_internet_04_hotspot", 6),
    ShellCase("5", "test_internet_05_all_fail", 2),
    ShellCase("6", "test_internet_06_check", 2),
    ShellCase("7", "test_internet_07_help", 1),
)

INTERNET_CURL = r"""
if [ "$(cat "$LOG/online")" = 1 ]; then printf '200'; else printf '000'; fi
"""

INTERNET_ADB = r"""
printf 'adb %s\n' "$*" >>"$LOG/actions"
case "$*" in
  *"cmd wifi start-softap"*)
    [ "${HOTSPOT_WORKS:-0}" = 1 ] && printf '1\n' >"$LOG/online"
    ;;
esac
"""

INTERNET_NMCLI = r"""
printf 'nmcli %s\n' "$*" >>"$LOG/actions"
case "$*" in
  "-t -f NAME con show") cat "$LOG/names" ;;
  "connection up "*) printf '1\n' >"$LOG/online" ;;
esac
"""

INTERNET_MOBILE = r"""
printf 'phone-fix-mobile-data\n' >>"$LOG/actions"
[ "${MOBILE_WORKS:-0}" = 1 ] && printf '1\n' >"$LOG/online"
exit 0
"""

INTERNET_TETHER = r"""
printf 'phone-usb-tether-default\n' >>"$LOG/actions"
[ "${USB_TETHERS:-0}" = 1 ] && printf '1\n' >"$LOG/online"
exit 0
"""

# -- phone-fix-tunnel --------------------------------------------------

TUNNEL_CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_tunnel_01_inactive", 3),
    ShellCase("2", "test_tunnel_02_active_without_route", 2),
    ShellCase("3", "test_tunnel_03_active_with_route", 2),
    ShellCase("4", "test_tunnel_04_check", 3),
    ShellCase("5", "test_tunnel_05_help", 1),
)

TUNNEL_SYSTEMCTL = r"""
case "${1:-}" in
  is-active) cat "$LOG/state" ;;
  start | restart)
    printf 'systemctl %s\n' "$*" >>"$LOG/actions"
    printf 'active\n' >"$LOG/state"
    printf '2022: from all fwmark 0x7e6 lookup 2022\n' >"$LOG/rules"
    ;;
esac
"""

TUNNEL_IP = r"""
case "$*" in
  "rule show") cat "$LOG/rules" ;;
esac
"""

SUDO = r"""
exec "$@"
"""

# -- phone-fix-mobile-data ---------------------------------------------

MOBILE_CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_mobile_01_no_route", 3),
    ShellCase("2", "test_mobile_02_route_present", 2),
    ShellCase("3", "test_mobile_03_check", 3),
    ShellCase("4", "test_mobile_04_no_phone", 1),
    ShellCase("5", "test_mobile_05_help", 1),
)

MOBILE_ADB = r"""
case "$*" in
  "devices")
    if [ -f "$LOG/devices" ]; then
      cat "$LOG/devices"
    else
      printf 'List of devices attached\nXPLO2EEA0001541\tdevice\n'
    fi
    ;;
  *"shell svc data enable")
    printf 'svc data enable\n' >>"$LOG/actions"
    printf 'default via 10.0.0.1 dev ccmni1\n' >"$LOG/route"
    ;;
  *"shell ip route show default") cat "$LOG/route" ;;
esac
"""

# -- phone-fix-forwarding ----------------------------------------------

FORWARDING_CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_forwarding_01_off", 3),
    ShellCase("2", "test_forwarding_02_already_on", 2),
    ShellCase("3", "test_forwarding_03_check", 3),
    ShellCase("4", "test_forwarding_04_help", 1),
)

FORWARDING_SYSCTL = r"""
case "${1:-}" in
  -n) cat "$LOG/forward" ;;
  -w)
    printf 'sysctl %s\n' "$*" >>"$LOG/actions"
    printf '1\n' >"$LOG/forward"
    ;;
esac
"""

SUITES: tuple[tuple[str, tuple[ShellCase, ...]], ...] = (
    ("phone-fix-apk", APK_CASES),
    ("phone-fix-internet", INTERNET_CASES),
    ("phone-fix-tunnel", TUNNEL_CASES),
    ("phone-fix-mobile-data", MOBILE_CASES),
    ("phone-fix-forwarding", FORWARDING_CASES),
)

SHELL_ASSERTIONS = 85


def _remove_apks(sandbox: Sandbox) -> None:
    """``rm -f "$PHONE_APK_CACHE"/*.apk`` without needing the directory."""
    for path in sandbox.cache.glob("*.apk"):
        path.unlink()


def _install(sandbox: Sandbox, *names: str) -> None:
    """One logging stub per name; the case writes the answer it needs."""
    for name in names:
        sandbox.stub(name)


class FixCase(Case):
    """One repair command: its shim, its fixture and its case table."""

    COMMAND = ""
    CASES: tuple[ShellCase, ...] = ()
    ASSERTIONS: ClassVar[dict[str, int]] = {}

    def fix(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command(self.COMMAND, *args, env=env)


class FixApkCase(FixCase):
    """phone-fix-apk: a stand-in build and a temporary ambulance box."""

    COMMAND = "phone-fix-apk"
    CASES = APK_CASES
    ASSERTIONS = {case.test: case.assertions for case in APK_CASES}

    def setUp(self) -> None:
        super().setUp()
        build = self.sandbox.root / "build"
        build.mkdir()
        self.apk = build / "phone-link-proxy.apk"
        self.apk.write_text("build one\n", encoding="utf-8")
        self.sandbox.env["PHONE_PROXY_APK"] = str(self.apk)
        shutil.rmtree(self.sandbox.cache, ignore_errors=True)
        _install(self.sandbox, "curl")
        self.sandbox.answer("curl", APK_CURL)

    @property
    def boxed(self) -> Path:
        return self.sandbox.cache / "phone-link-proxy.apk"

    def exists(self, path: Path) -> str:
        return "present" if path.exists() else "absent"

    # -- 1 -------------------------------------------------------------
    def test_apk_01_empty_check(self) -> None:
        run = self.fix("--check")
        self.assert_exit(run, 1, "empty --check exits 1")
        self.assert_equal(
            self.exists(self.sandbox.cache),
            "absent",
            "empty --check copies nothing",
        )

    # -- 2 -------------------------------------------------------------
    def test_apk_02_stock_empty_cache(self) -> None:
        run = self.fix()
        self.assert_exit(run, 0, "stocks an empty cache")
        self.assert_equal(
            self.boxed.read_text(encoding="utf-8"),
            "build one\n",
            "leaves the build in the cache",
        )
        self.assert_contains(
            run,
            f"ambulance APK ready: {self.boxed}",
            "says where it is",
        )

    # -- 3 -------------------------------------------------------------
    def test_apk_03_stocked_cache(self) -> None:
        self.sandbox.cache.mkdir()
        self.boxed.write_text("old copy\n", encoding="utf-8")
        run = self.fix()
        self.assert_exit(run, 0, "stocked cache exits 0")
        self.assert_contains(
            run, "ambulance APK already stocked", "leaves the copy alone"
        )
        self.assert_equal(
            self.boxed.read_text(encoding="utf-8"),
            "old copy\n",
            "the old copy is untouched",
        )
        run = self.fix("--check")
        self.assert_exit(run, 0, "stocked --check exits 0")

    # -- 4 -------------------------------------------------------------
    def test_apk_04_refresh(self) -> None:
        self.sandbox.cache.mkdir()
        self.boxed.write_text("old copy\n", encoding="utf-8")
        self.apk.write_text("newer build\n", encoding="utf-8")
        run = self.fix("--refresh")
        self.assert_exit(run, 0, "--refresh exits 0")
        self.assert_equal(
            self.boxed.read_text(encoding="utf-8"),
            "newer build\n",
            "--refresh replaces the copy",
        )

    # -- 5 -------------------------------------------------------------
    def test_apk_05_without_home(self) -> None:
        self.sandbox.cache.mkdir()
        self.boxed.write_text("build one\n", encoding="utf-8")
        self.sandbox.env.pop("HOME", None)
        self.sandbox.env.pop("XDG_CACHE_HOME", None)
        run = self.fix("--check")
        self.assert_exit(run, 0, "works without HOME")
        self.assert_absent(
            run, r"unbound variable", "works without HOME: no unbound variable"
        )

    # -- 5a ------------------------------------------------------------
    def test_apk_05a_missing_named_apk(self) -> None:
        _remove_apks(self.sandbox)
        gone = self.sandbox.root / "gone.apk"
        run = self.fix(env={"PHONE_PROXY_APK": str(gone)})
        self.assert_exit(run, 1, "a missing named APK exits 1")
        self.assert_contains(
            run,
            f"not a file: {gone}",
            "names the file it wanted",
        )

    # -- 7 -------------------------------------------------------------
    def test_apk_07_releases(self) -> None:
        self.sandbox.write_log("curl.log", "")
        run = self.fix("--releases")
        self.assert_exit(run, 0, "--releases exits 0")
        for tag in ("v0.5.0", "v0.4.0"):
            path = self.sandbox.cache / f"{tag}-phone-link-proxy-0.1.0.apk"
            self.assert_equal(
                self.exists(path),
                "present",
                f"keeps {tag} under its tag",
            )
        self.assert_contains(run, "repair kit: 2 release APK(s)", "counts the kit")

    # -- 8 -------------------------------------------------------------
    def test_apk_08_second_releases(self) -> None:
        self.fix("--releases")
        self.sandbox.write_log("curl.log", "")
        self.fix("--releases")
        self.assert_text_absent(
            self.sandbox.read_log("curl.log"),
            "releases/download/",
            "a second --releases downloads nothing",
        )

    # -- 9 -------------------------------------------------------------
    def test_apk_09_bad_checksum(self) -> None:
        _remove_apks(self.sandbox)
        run = self.fix("--releases", env={"CURL_STUB_BAD_SUM": "1"})
        self.assert_exit(run, 0, "a bad checksum does not fail the run")
        self.assert_contains(
            run, "does not match its checksum", "a bad checksum is named"
        )
        self.assert_equal(
            self.exists(self.sandbox.cache / "v0.5.0-phone-link-proxy-0.1.0.apk"),
            "absent",
            "a bad checksum is not kept",
        )

    # -- 10 ------------------------------------------------------------
    def test_apk_10_offline(self) -> None:
        shutil.rmtree(self.sandbox.cache, ignore_errors=True)
        self.apk.write_text("newer build\n", encoding="utf-8")
        run = self.fix("--refresh", env={"CURL_STUB_OFFLINE": "1"})
        self.assert_exit(run, 0, "offline --refresh exits 0")
        self.assert_contains(
            run, "cannot read the releases", "offline says the kit is missing"
        )
        self.assert_equal(
            self.boxed.read_text(encoding="utf-8"),
            "newer build\n",
            "offline still keeps the build",
        )

    # -- 11 ------------------------------------------------------------
    def test_apk_11_check_lists_box(self) -> None:
        self.sandbox.cache.mkdir()
        self.boxed.write_text("build one\n", encoding="utf-8")
        self.sandbox.write_log("curl.log", "")
        run = self.fix("--check")
        self.assert_exit(run, 0, "--check lists a stocked box")
        self.assert_contains(run, "ambulance APKs: 1", "--check counts what is there")
        self.assert_equal(
            self.sandbox.read_log("curl.log"),
            "",
            "--check downloads nothing",
        )

    # -- 12 ------------------------------------------------------------
    def test_apk_12_releases_count(self) -> None:
        _remove_apks(self.sandbox)
        self.fix("--releases", "1")
        self.assert_equal(
            self.exists(self.sandbox.cache / "v0.5.0-phone-link-proxy-0.1.0.apk"),
            "present",
            "--releases 1 keeps the newest",
        )
        self.assert_equal(
            self.exists(self.sandbox.cache / "v0.4.0-phone-link-proxy-0.1.0.apk"),
            "absent",
            "--releases 1 stops at one",
        )
        run = self.fix("--releases", "two")
        self.assert_exit(run, 1, "a word after --releases is rejected")

    # -- 13 ------------------------------------------------------------
    def test_apk_13_prune_kit(self) -> None:
        self.sandbox.cache.mkdir()
        for version in (1, 2, 3, 4):
            path = self.sandbox.cache / f"v0.{version}.0-phone-link-proxy-0.1.0.apk"
            path.write_text(f"kit {version}\n", encoding="utf-8")
            stamp = datetime(2026, 11, version, tzinfo=UTC).timestamp()
            os.utime(path, (stamp, stamp))
        run = self.fix("--releases", "1")
        left = len(list(self.sandbox.cache.glob("v0.*")))
        self.assert_equal(
            str(left),
            "1",
            "a big kit is pruned back to what was asked for",
        )
        self.assert_equal(
            self.exists(self.sandbox.cache / "v0.1.0-phone-link-proxy-0.1.0.apk"),
            "absent",
            "the oldest is what goes first",
        )
        self.assert_contains(
            run, "dropped 4 old release APK", "the run says what it dropped"
        )

    # -- 6 -------------------------------------------------------------
    def test_apk_06_help(self) -> None:
        run = self.fix("--help")
        self.assert_exit(run, 0, "--help exits 0")


class FixInternetCase(FixCase):
    """phone-fix-internet: one online flag, four uplinks to make it true."""

    COMMAND = "phone-fix-internet"
    CASES = INTERNET_CASES
    ASSERTIONS = {case.test: case.assertions for case in INTERNET_CASES}

    def setUp(self) -> None:
        super().setUp()
        # One target for every adb call, and no wait for a phone that is a stub.
        self.sandbox.env["PHONE_SERIAL"] = "TESTPHONE"
        self.sandbox.env["PHONE_FIX_SETTLE"] = "0"
        _install(
            self.sandbox,
            "curl",
            "adb",
            "nmcli",
            "phone-fix-mobile-data",
            "phone-usb-tether-default",
        )
        self.sandbox.answer("curl", INTERNET_CURL)
        self.sandbox.answer("adb", INTERNET_ADB)
        self.sandbox.answer("nmcli", INTERNET_NMCLI)
        self.sandbox.answer("phone-fix-mobile-data", INTERNET_MOBILE)
        self.sandbox.answer("phone-usb-tether-default", INTERNET_TETHER)

    def online(self, state: int) -> None:
        self.sandbox.write_log("online", f"{state}\n")
        self.sandbox.remove_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_internet_01_online(self) -> None:
        self.online(1)
        run = self.fix()
        self.assert_exit(run, 0, "online exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "online changes nothing",
        )

    # -- 2 -------------------------------------------------------------
    def test_internet_02_mobile_data(self) -> None:
        self.online(0)
        self.sandbox.write_log("names", "")
        run = self.fix(env={"MOBILE_WORKS": "1"})
        self.assert_exit(run, 0, "mobile data path exits 0")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "phone-fix-mobile-data",
            "tries mobile data",
        )
        self.assert_contains(
            run, "internet is up over mobile data", "reports the mobile uplink"
        )

    # -- 3 -------------------------------------------------------------
    def test_internet_03_usb_tether(self) -> None:
        self.online(0)
        run = self.fix(env={"USB_TETHERS": "1"})
        self.assert_exit(run, 0, "USB tether path exits 0")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "phone-usb-tether-default",
            "tries the USB tether",
        )
        self.assert_contains(
            run, "internet is up over USB tethering", "reports the tether uplink"
        )

    # -- 4 -------------------------------------------------------------
    def test_internet_04_hotspot(self) -> None:
        self.online(0)
        self.sandbox.write_log("names", "XPLORE 2\n")
        run = self.fix(env={"HOTSPOT_WORKS": "1"})
        self.assert_exit(run, 0, "hotspot path exits 0")
        actions = self.sandbox.read_log("actions")
        self.assert_text_contains(
            actions, "cmd wifi start-softap", "starts the hotspot"
        )
        self.assert_text_contains(
            actions,
            "shell cmd wifi start-softap 'XPLORE 2'",
            "quotes the hotspot SSID as one remote argument",
        )
        self.assert_text_contains(
            actions,
            "-s TESTPHONE shell cmd wifi start-softap",
            "pins the hotspot command to the chosen serial",
        )
        self.assert_text_contains(
            actions, "connection up XPLORE 2", "joins the saved hotspot"
        )
        self.assert_contains(
            run,
            "internet is up over the phone hotspot",
            "reports the hotspot uplink",
        )

    # -- 5 -------------------------------------------------------------
    def test_internet_05_all_fail(self) -> None:
        self.online(0)
        self.sandbox.write_log("names", "")
        run = self.fix()
        self.assert_exit(run, 1, "all paths failing exits 1")
        self.assert_contains(run, "could not restore internet", "explains the failure")

    # -- 6 -------------------------------------------------------------
    def test_internet_06_check(self) -> None:
        self.online(0)
        run = self.fix("--check")
        self.assert_exit(run, 1, "offline --check exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "--check changes nothing",
        )

    # -- 7 -------------------------------------------------------------
    def test_internet_07_help(self) -> None:
        run = self.fix("--help")
        self.assert_exit(run, 0, "--help exits 0")


class FixTunnelCase(FixCase):
    """phone-fix-tunnel: the unit's state and the 2022 policy route."""

    COMMAND = "phone-fix-tunnel"
    CASES = TUNNEL_CASES
    ASSERTIONS = {case.test: case.assertions for case in TUNNEL_CASES}

    def setUp(self) -> None:
        super().setUp()
        _install(self.sandbox, "systemctl", "ip", "sudo")
        self.sandbox.answer("systemctl", TUNNEL_SYSTEMCTL)
        self.sandbox.answer("ip", TUNNEL_IP)
        self.sandbox.answer("sudo", SUDO)
        self.sandbox.remove_log("actions")

    def tunnel(self, state: str, route: bool) -> None:
        self.sandbox.write_log("state", f"{state}\n")
        self.sandbox.write_log(
            "rules",
            "2022: from all fwmark 0x7e6 lookup 2022\n" if route else "",
        )
        self.sandbox.remove_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_tunnel_01_inactive(self) -> None:
        self.tunnel("inactive", route=False)
        run = self.fix()
        self.assert_exit(run, 0, "starts an inactive tunnel")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "systemctl start phone-tun.service",
            "runs systemctl start",
        )
        self.assert_contains(
            run, "phone-tun is active with its route", "waits for the route"
        )

    # -- 2 -------------------------------------------------------------
    def test_tunnel_02_active_without_route(self) -> None:
        self.tunnel("active", route=False)
        run = self.fix()
        self.assert_exit(run, 0, "restarts a tunnel without a route")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "systemctl restart phone-tun.service",
            "runs systemctl restart",
        )

    # -- 3 -------------------------------------------------------------
    def test_tunnel_03_active_with_route(self) -> None:
        self.tunnel("active", route=True)
        run = self.fix()
        self.assert_exit(run, 0, "a working tunnel exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "a working tunnel changes nothing",
        )

    # -- 4 -------------------------------------------------------------
    def test_tunnel_04_check(self) -> None:
        self.tunnel("inactive", route=False)
        run = self.fix("--check")
        self.assert_exit(run, 1, "--check on an inactive tunnel exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "--check changes nothing",
        )
        self.tunnel("active", route=True)
        run = self.fix("--check")
        self.assert_exit(run, 0, "--check on a working tunnel exits 0")

    # -- 5 -------------------------------------------------------------
    def test_tunnel_05_help(self) -> None:
        run = self.fix("--help")
        self.assert_exit(run, 0, "--help exits 0")


class FixMobileDataCase(FixCase):
    """phone-fix-mobile-data: one route, written by `svc data enable`."""

    COMMAND = "phone-fix-mobile-data"
    CASES = MOBILE_CASES
    ASSERTIONS = {case.test: case.assertions for case in MOBILE_CASES}

    def setUp(self) -> None:
        super().setUp()
        _install(self.sandbox, "adb")
        self.sandbox.answer("adb", MOBILE_ADB)
        self.sandbox.remove_log("actions")
        self.sandbox.write_log("route", "")

    # -- 1 -------------------------------------------------------------
    def test_mobile_01_no_route(self) -> None:
        run = self.fix()
        self.assert_exit(run, 0, "enables mobile data")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "svc data enable",
            "runs svc data enable",
        )
        self.assert_contains(run, "mobile data is up", "reports the new route")

    # -- 2 -------------------------------------------------------------
    def test_mobile_02_route_present(self) -> None:
        self.sandbox.write_log("route", "default via 10.0.0.1 dev ccmni1\n")
        self.sandbox.remove_log("actions")
        run = self.fix()
        self.assert_exit(run, 0, "existing route exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "existing route changes nothing",
        )

    # -- 3 -------------------------------------------------------------
    def test_mobile_03_check(self) -> None:
        run = self.fix("--check")
        self.assert_exit(run, 1, "--check without route exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "--check changes nothing",
        )
        self.sandbox.write_log("route", "default via 10.0.0.1 dev ccmni1\n")
        run = self.fix("--check")
        self.assert_exit(run, 0, "--check with route exits 0")

    # -- 4 -------------------------------------------------------------
    def test_mobile_04_no_phone(self) -> None:
        self.sandbox.write_log("devices", "List of devices attached\n")
        run = self.fix()
        self.assert_exit(run, 1, "no phone exits 1")

    # -- 5 -------------------------------------------------------------
    def test_mobile_05_help(self) -> None:
        run = self.fix("--help")
        self.assert_exit(run, 0, "--help exits 0")


class FixForwardingCase(FixCase):
    """phone-fix-forwarding: the one sysctl the running kernel needs."""

    COMMAND = "phone-fix-forwarding"
    CASES = FORWARDING_CASES
    ASSERTIONS = {case.test: case.assertions for case in FORWARDING_CASES}

    def setUp(self) -> None:
        super().setUp()
        _install(self.sandbox, "sysctl", "sudo")
        self.sandbox.answer("sysctl", FORWARDING_SYSCTL)
        self.sandbox.answer("sudo", SUDO)
        self.sandbox.remove_log("actions")

    # -- 1 -------------------------------------------------------------
    def test_forwarding_01_off(self) -> None:
        self.sandbox.write_log("forward", "0\n")
        self.sandbox.remove_log("actions")
        run = self.fix()
        self.assert_exit(run, 0, "enables forwarding")
        self.assert_log_line(
            self.sandbox.read_log("actions"),
            "sysctl -w net.ipv4.ip_forward=1",
            "runs sysctl -w",
        )
        self.assert_equal(
            self.sandbox.read_log("forward").strip(),
            "1",
            "forwarding is on afterwards",
        )

    # -- 2 -------------------------------------------------------------
    def test_forwarding_02_already_on(self) -> None:
        self.sandbox.write_log("forward", "1\n")
        self.sandbox.remove_log("actions")
        run = self.fix()
        self.assert_exit(run, 0, "already-on exits 0")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "already-on changes nothing",
        )

    # -- 3 -------------------------------------------------------------
    def test_forwarding_03_check(self) -> None:
        self.sandbox.write_log("forward", "0\n")
        self.sandbox.remove_log("actions")
        run = self.fix("--check")
        self.assert_exit(run, 1, "--check off exits 1")
        self.assert_equal(
            self.sandbox.read_log("actions"),
            "",
            "--check changes nothing when off",
        )
        self.sandbox.write_log("forward", "1\n")
        run = self.fix("--check")
        self.assert_exit(run, 0, "--check on exits 0")

    # -- 4 -------------------------------------------------------------
    def test_forwarding_04_help(self) -> None:
        run = self.fix("--help")
        self.assert_exit(run, 0, "--help exits 0")


class FixInventoryCase(unittest.TestCase):
    """The five deleted shell suites, frozen here as one case table."""

    def test_case_inventory(self) -> None:
        mapped = {case.test: case.assertions for _, cases in SUITES for case in cases}
        names = {
            name
            for cls in (
                FixApkCase,
                FixInternetCase,
                FixTunnelCase,
                FixMobileDataCase,
                FixForwardingCase,
            )
            for name in dir(cls)
            if name.startswith("test_")
        }
        self.assertEqual(set(mapped), names, "CASES and the test methods disagree")
        self.assertEqual(len(mapped), 35)
        self.assertEqual(sum(mapped.values()), SHELL_ASSERTIONS)
        for command, cases in SUITES:
            self.assertEqual(
                len({case.section for case in cases}),
                len(cases),
                f"{command} maps a section twice",
            )


if __name__ == "__main__":
    unittest.main()
