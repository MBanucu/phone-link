"""The read-only commands: the overview, net-check and the probes.

One function per bin/ script, printing the same lines the bash versions did so
the tests, the doctor and the GUI keep reading the same text. Nothing here
changes state, needs root or touches a secret the user cannot read.
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from .. import phone, settings
from ..shell import capture, die, have, log

USAGE_NET_CHECK = """usage: net-check

Fetches https://example.com with curl, a Chrome/Chromium binary and
nix (builtins.fetchurl) and reports which of the three reach the internet.
"""

USAGE_TETHER_CHECK = """usage: phone-usb-tether-check

Checks that the phone exposes USB tethering (rndis0), that the host has a
route to it, and that https://example.com loads over that route.
"""

CHROME_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
)


def _only_help(args: list[str], usage: str) -> None:
    """--help exits 0; anything else prints the usage and dies, as before."""
    for value in args:
        if value in ("-h", "--help"):
            print(usage, end="", file=sys.stderr)
            raise SystemExit(0)
        print(usage, end="", file=sys.stderr)
        die(f"unknown argument: {value}")


def _field(number: int, text: str, index: int) -> str:
    fields = text.split()
    return fields[index] if len(fields) > index else ""


def _tether_interface() -> str:
    """The host interface the phone's USB tether route uses.

    The name is not stable across cables or re-enumerations (the live host uses
    enp55s0u2 while the old hard-coded value was enp55s0u1), so it is derived
    from the route to the phone's rndis0 address. PHONE_TETHER_IF overrides the
    result, and the old name is kept only as the last resort.
    """
    override = os.environ.get("PHONE_TETHER_IF")
    if override:
        return override

    serial = phone.phone_serial()
    if serial:
        output = capture(
            ["adb", "-s", serial, "shell", "ip", "-4", "addr", "show", "rndis0"]
        ).replace("\r", "")
        address = _rndis_ip(output)
        if address:
            match = re.search(r"\bdev (\S+)", capture(["ip", "route", "get", address]))
            if match:
                return match.group(1)
    return "enp55s0u1"


def _rndis_ip(output: str) -> str:
    match = re.search(r"\binet (\d+\.\d+\.\d+\.\d+)/", output)
    return match.group(1) if match else ""


def phone_net_status(args: list[str]) -> int:
    """One-screen overview of the link: Wi-Fi, routes, proxy, adb, phone."""

    def say(label: str, value: str) -> None:
        print(f"{label:<20} {value}")

    active = capture(["nmcli", "-t", "-f", "NAME,DEVICE", "con", "show", "--active"])
    say(
        "wifi link",
        "\n".join(line for line in active.splitlines() if settings.PHONE_AP_IF in line)
        or "-",
    )
    say(
        "wifi address",
        _field(
            3, capture(["ip", "-4", "-br", "addr", "show", settings.PHONE_AP_IF]), 2
        ),
    )
    say(
        "tether address",
        _field(
            3,
            capture(["ip", "-4", "-br", "addr", "show", _tether_interface()]),
            2,
        ),
    )
    say("default route", capture(["ip", "route", "show", "default"]).replace("\n", " "))
    say("resolver", _resolver())
    code = capture(
        [
            "curl",
            "-4",
            "-s",
            "-m",
            "10",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "https://example.com",
        ],
        timeout=20,
    )
    say("internet", code or "000")

    connections = capture(["nmcli", "-t", "-f", "NAME,TYPE", "con", "show"])
    say(
        "ap profile",
        "".join(
            line + " "
            for line in connections.splitlines()
            if settings.PHONE_AP_CON in line
        ),
    )
    say("tunnel unit", capture(["systemctl", "is-active", "phone-tun.service"]))
    rules = capture(["ip", "rule", "show"]).splitlines()
    say("tunnel rules", str(sum(1 for line in rules if "2022" in line)))

    say("adb wireless", phone.adb_transport() or "none")
    say(
        "adb devices",
        "".join(
            f"{line.split()[0]} "
            for line in capture(["adb", "devices"]).splitlines()[1:]
            if len(line.split()) >= 2 and line.split()[1] == "device"
        ),
    )

    for address in settings.proxy_addresses():
        say(f"proxy {address}", "open" if phone.tcp_open(address, 2) else "closed")

    serial = phone.phone_serial()
    if serial:
        say("phone serial", serial)
        say("phone addrs", "".join(f"{ip} " for ip in phone.phone_ips(serial)))
        say(
            "phone wifi",
            capture(
                [
                    "adb",
                    "-s",
                    serial,
                    "shell",
                    'cmd wifi status 2>/dev/null | head -2 | tr "\n" " "',
                ]
            ).replace("\r", ""),
        )
        say(
            "wireless dbg",
            capture(
                [
                    "adb",
                    "-s",
                    serial,
                    "shell",
                    "settings get global adb_wifi_enabled; "
                    "getprop service.adb.tcp.port",
                ]
            )
            .replace("\r", "")
            .replace("\n", " "),
        )
    return 0


def _resolver() -> str:
    """resolv.conf without its comments, on one line, as an overview value."""
    try:
        lines = Path("/etc/resolv.conf").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    return "".join(f"{line} " for line in lines if not line.startswith("#"))


def net_check(args: list[str]) -> int:
    """Fetch a fresh URL with curl, Chrome and Nix, then report the verdict."""
    _only_help(args, USAGE_NET_CHECK)

    failed = False
    url = f"https://example.com/?net-check={int(time.time())}"

    if have("curl"):
        code = capture(
            [
                "curl",
                "-4",
                "-s",
                "-m",
                "20",
                "-o",
                "/dev/null",
                "-w",
                "%{http_code}",
                url,
            ],
            timeout=30,
        )
        if code == "200":
            log(f"curl:    {url} = 200")
        else:
            log(f"curl:    {url} = {code or '000'}")
            failed = True
    else:
        log("curl:    not installed")
        failed = True

    chrome = next((name for name in CHROME_NAMES if have(name)), None)
    if chrome:
        dom = capture(
            [
                chrome,
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--dump-dom",
                url,
            ],
            timeout=90,
        )
        if "Example Domain" in dom:
            log(f"chrome:  {chrome} loaded {url}")
        else:
            log(f"chrome:  {chrome} could not load {url}")
            failed = True
    else:
        log(
            "chrome:  no google-chrome, google-chrome-stable, chromium or "
            "chromium-browser found"
        )
        failed = True

    if have("nix"):
        html = capture(
            [
                "nix",
                "eval",
                "--raw",
                "--impure",
                "--expr",
                f'builtins.readFile (builtins.fetchurl "{url}")',
            ],
            timeout=120,
        )
        if "Example Domain" in html:
            log(f"nix:     builtins.fetchurl loaded {url}")
        else:
            log(f"nix:     builtins.fetchurl could not load {url}")
            failed = True
    else:
        log("nix:     not installed")
        failed = True

    if not failed:
        log("verdict: the internet is reachable with curl, chrome and nix")
        return 0
    log("verdict: at least one way of reaching the internet failed")
    return 1


def phone_proxy_check(args: list[str]) -> int:
    """Probe the proxy on the AP address and the hotspot bootstrap address.

    The hotspot is not a topology: it is the emergency bootstrap
    `phone-fix-internet` joins to fetch the APK, kept here because a phone still
    sitting on it is worth answering read-only. 0 if either address answers.
    """
    reachable = False
    for address in settings.proxy_addresses():
        if phone.proxy_check(address):
            reachable = True
    return 0 if reachable else 1


def phone_usb_tether_check(args: list[str]) -> int:
    """Report whether USB tethering is active and reaches the internet."""
    _only_help(args, USAGE_TETHER_CHECK)

    serial = phone.phone_serial() or die("no phone attached (see adb devices)")

    def phone_shell(*command: str) -> str:
        return capture(["adb", "-s", serial, "shell", *command]).replace("\r", "")

    phone_ip = _rndis_address(phone_shell("ip", "-4", "-o", "addr", "show", "rndis0"))
    usb_config = (phone_shell("getprop", "sys.usb.config").splitlines() or [""])[0]
    tethering = phone_shell("dumpsys", "tethering")
    tether_state = next(
        (
            match.group(1)
            for match in (
                re.match(r" *rndis0 - ([^ ]*)", line) for line in tethering.splitlines()
            )
            if match
        ),
        "",
    )

    if not phone_ip:
        log("phone:    USB tethering is not active (rndis0 has no IPv4 address)")
        log("verdict:  USB tethering is off")
        return 1
    if tether_state != "TetheredState" and "rndis" not in usb_config.lower():
        log(
            f"phone:    rndis0 is {phone_ip} but USB tethering is not enabled "
            f"(usb={usb_config}, tether={tether_state or 'unknown'})"
        )
        log("verdict:  USB tethering is off")
        return 1
    log(
        f"phone:    USB tethering active: rndis0 {phone_ip}/24 "
        f"(usb={usb_config}, tether={tether_state or 'unknown'})"
    )

    route = capture(["ip", "-o", "route", "get", phone_ip]).splitlines()[0:1]
    line = route[0] if route else ""
    interface = re.search(r" dev ([^ ]+)", line)
    source = re.search(r" src ([^ ]+)", line)
    if not interface or not source:
        log(f"host:     no route to {phone_ip}")
        log("verdict:  the phone tethers, but this host has no USB tether route")
        return 1
    log(f"host:     {interface.group(1)} with {source.group(1)}, route via {phone_ip}")

    code = capture(
        [
            "curl",
            "-4",
            "-s",
            "-m",
            "20",
            "--interface",
            source.group(1),
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "https://example.com",
        ],
        timeout=30,
    )
    log(f"internet: https://example.com over {source.group(1)} = {code or '000'}")
    if code == "200":
        log("verdict:  USB tethering is active and reaches the internet")
        return 0
    log(
        f"verdict:  USB tethering is up, but no internet over it (HTTP {code or '000'})"
    )
    return 1


def _rndis_address(output: str) -> str:
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[1] == "rndis0":
            return fields[3].split("/")[0]
    return ""
