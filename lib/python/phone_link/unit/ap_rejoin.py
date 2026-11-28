"""Re-assert the phone's association with the link-only PhoneLink AP.

Android validates the AP as "no internet" (it is deliberately DHCP-only,
without a router or DNS option, and forwarded traffic is dropped), and after
a few reports it sets the saved network to NETWORK_SELECTION_TEMPORARY_DISABLED
with reason NETWORK_SELECTION_DISABLED_NO_INTERNET_TEMPORARY. That disable is
temporary (Android documents up to 10 minutes), so after an AP restart the
phone stays away for up to that window even though it is sitting on the desk,
then rejoins on its own. This watchdog makes the recovery immediate when USB
is available, in seconds instead of minutes; it does not make recovery
possible at all (issues #33 and #36). It must not make the AP answer the
connectivity probe: the AP has to stay unvalidated so the phone keeps using
cellular. Instead the association is re-asserted from the laptop.

The timer runs it every 30 s. It is quiet and bounded: it does nothing at all
unless the AP is up with no station, does nothing without a USB adb device
(there is no other transport left exactly when this is needed), and acts at
most once per PHONE_AP_REJOIN_INTERVAL seconds. The state file is written
before adb is touched, so a phone that ignores the command cannot be hammered
by the next tick.

The `iw`/`adb` output parsers, the throttle rule, the state-file read and the
"wait for the station" loop are plain functions of strings and callables so a
test can cover them without a radio or a phone; `main` is the thin edge that
runs the binaries and sleeps.

Values come from the environment, exactly as the shell helper read them:
  PHONE_AP_IF             AP interface (default wlp110s0)
  PHONE_AP_SSID           SSID the phone must join (default PhoneLink)
  PHONE_AP_SECURITY       key management for connect-network (default wpa2)
  PHONE_AP_PASS           PSK; empty skips connect-network (never printed)
  PHONE_AP_ROLE           "local" (default) or "external"; external checks the
                          phone over USB instead of a local station dump
  PHONE_PROXY_HOST        phone's address on the AP, for the external role
  PHONE_AP_REJOIN_STATE   last-run epoch file (default /run/phone-link/ap-rejoin.last)
  PHONE_AP_REJOIN_INTERVAL seconds between actions (default 300)
  PHONE_AP_REJOIN_WAIT    seconds to wait for a station after each action (default 30)
  PHONE_AP_REJOIN_SLEEP   seconds between station checks (default 3; 0 for tests)
  PHONE_AP_IW             iw binary (default iw)
  PHONE_AP_ADB            adb binary (default adb)
  PHONE_AP_DATE           date binary for epochs (default date)
  PHONE_AP_SLEEP          sleep binary (default sleep)
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

DEFAULT_INTERFACE = "wlp110s0"
DEFAULT_SSID = "PhoneLink"
DEFAULT_SECURITY = "wpa2"
DEFAULT_STATE = "/run/phone-link/ap-rejoin.last"
DEFAULT_INTERVAL = 300
DEFAULT_WAIT = 30
DEFAULT_SLEEP = "3"


def station_in_dump(text: str) -> bool:
    """True when `iw dev <iface> station dump` shows at least one station.

    `Station` is the first word of each entry, which the shell matched at the
    start of the output or right after a newline.
    """
    return text.startswith("Station") or "\nStation" in text


def link_has_ssid(text: str, ssid: str) -> bool:
    """True when `iw dev <iface> link` names `ssid`."""
    return f"SSID: {ssid}" in text


def holds_address(text: str, host: str) -> bool:
    """True when `ip -4 -o addr show` lists `host` with any prefix length."""
    return bool(host) and f"inet {host}/" in text


def parse_epoch(text: str) -> int:
    """The throttle file's epoch, or 0 when it is empty or not all digits.

    The shell read the file with `cat`, so trailing newlines are ignored; any
    other character, including a leading space, made the value 0.
    """
    value = text.rstrip("\n")
    if not value or any(char not in "0123456789" for char in value):
        return 0
    return int(value)


def throttled(text: str, now: int, interval: int) -> bool:
    """Whether the last attempt is still inside the throttle window.

    A missing/malformed timestamp and a timestamp in the future (clock stepped
    back) are both "never run", so the watchdog cannot stay disabled for the
    length of a clock jump.
    """
    last = parse_epoch(text)
    return last > 0 and last <= now and now - last < interval


def wait_for_station(
    present: Callable[[], bool],
    now: Callable[[], int],
    sleep: Callable[[str], None],
    wait_seconds: int,
    sleep_seconds: str,
) -> bool:
    """Check `present` until it is true or the deadline passes.

    The first check happens before the deadline test, so a station that is
    already there returns immediately. `now`, `present` and `sleep` are
    supplied by the edge, which keeps the loop testable without a clock.
    """
    deadline = now() + wait_seconds
    while True:
        if present():
            return True
        if now() >= deadline:
            return False
        sleep(sleep_seconds)


def failure_message(ssid: str) -> str:
    """The one short line the timer logs when the phone did not come back."""
    return f"phone-link-ap-rejoin: {ssid} did not come back"


def _integer(value: str, default: int) -> int:
    """`value` as an integer, or `default` when it is not one.

    The shell used these strings in arithmetic tests; a non-number made the
    test fail, which is the same as the safest fallback here.
    """
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """The environment contract, resolved once per tick."""

    interface: str
    ssid: str
    security: str
    psk: str
    role: str
    proxy_host: str
    state_file: str
    interval: int
    wait_seconds: int
    sleep_seconds: str
    iw: str
    adb: str
    date: str
    sleep: str

    @classmethod
    def from_env(cls) -> Settings:
        """Read the helper's variables, applying the same empty-as-unset defaults."""
        return cls(
            interface=os.environ.get("PHONE_AP_IF") or DEFAULT_INTERFACE,
            ssid=os.environ.get("PHONE_AP_SSID") or DEFAULT_SSID,
            security=os.environ.get("PHONE_AP_SECURITY") or DEFAULT_SECURITY,
            psk=os.environ.get("PHONE_AP_PASS") or "",
            role=os.environ.get("PHONE_AP_ROLE") or "local",
            proxy_host=os.environ.get("PHONE_PROXY_HOST") or "",
            state_file=os.environ.get("PHONE_AP_REJOIN_STATE") or DEFAULT_STATE,
            interval=_integer(
                os.environ.get("PHONE_AP_REJOIN_INTERVAL") or str(DEFAULT_INTERVAL), 0
            ),
            wait_seconds=_integer(
                os.environ.get("PHONE_AP_REJOIN_WAIT") or str(DEFAULT_WAIT), 0
            ),
            sleep_seconds=os.environ.get("PHONE_AP_REJOIN_SLEEP") or DEFAULT_SLEEP,
            iw=os.environ.get("PHONE_AP_IW") or "iw",
            adb=os.environ.get("PHONE_AP_ADB") or "adb",
            date=os.environ.get("PHONE_AP_DATE") or "date",
            sleep=os.environ.get("PHONE_AP_SLEEP") or "sleep",
        )


def _capture(argv: list[str]) -> tuple[int, str]:
    """Run a query command, returning (status, stdout); stderr is discarded."""
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
    except OSError:
        return 127, ""
    return done.returncode, done.stdout


def _quiet(argv: list[str]) -> int:
    """Run an adb command with both streams discarded, like the shell's `2>&1`."""
    try:
        return subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode
    except OSError:
        return 127


def _now(command: str) -> int:
    """`date +%s` as an integer, or 0 when date cannot run or parse."""
    try:
        done = subprocess.run(
            [command, "+%s"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
    except OSError:
        return 0
    try:
        return int(done.stdout.strip())
    except ValueError:
        return 0


def _read(path: str) -> str:
    """A file's contents with the trailing newlines `cat` would have dropped."""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().rstrip("\n")
    except OSError:
        return ""


def _write(path: str, text: str) -> None:
    """Write the throttle timestamp like the shell's best-effort redirect.

    The parent is created best-effort and a failure is ignored, because the
    next tick simply sees no fresh timestamp and tries again. A new file gets
    the redirect's 0666 masked by the unit's umask (0644 in practice).
    """
    directory = os.path.dirname(path)
    if directory:
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError:
            pass
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        pass


def _station_present(settings: Settings) -> bool:
    """The local role's proof: the AP has at least one associated station."""
    status, output = _capture([settings.iw, "dev", settings.interface, "station dump"])
    return status == 0 and station_in_dump(output)


def _linked_to_external_ap(settings: Settings) -> bool:
    """The external role's first condition: the laptop is on the AP."""
    status, output = _capture([settings.iw, "dev", settings.interface, "link"])
    return status == 0 and link_has_ssid(output, settings.ssid)


def _phone_associated(settings: Settings) -> bool:
    """The external role's second condition: the phone holds its reservation."""
    if not settings.proxy_host:
        return False
    status, output = _capture(
        [settings.adb, "-d", "shell", "ip", "-4", "-o", "addr", "show"]
    )
    return status == 0 and holds_address(output, settings.proxy_host)


def _usb_present(settings: Settings) -> bool:
    """Only the USB transport survives an AP link loss."""
    return _quiet([settings.adb, "-d", "get-state"]) == 0


def _sleep(command: str, seconds: str) -> None:
    """Call the configured sleep binary; a failure is not fatal, as in shell."""
    try:
        subprocess.run([command, seconds], check=False)
    except OSError:
        pass


def run(settings: Settings) -> int:
    """One watchdog tick: decide, record the attempt, nudge, then wait."""
    if settings.role == "external":
        # Without the laptop's client link the phone may be on its hotspot or
        # any other network, and a nudge would be acting on a foreign topology.
        if not _linked_to_external_ap(settings):
            return 0

        # Never touch a phone that already holds its reservation.
        if (
            settings.proxy_host
            and _usb_present(settings)
            and _phone_associated(settings)
        ):
            return 0
    else:
        # `station dump` fails on a missing or down interface; an existing,
        # beaconing AP with no station succeeds and returns no Station entry.
        status, dump = _capture(
            [settings.iw, "dev", settings.interface, "station dump"]
        )
        if status != 0:
            return 0
        if station_in_dump(dump):
            return 0

    now_epoch = _now(settings.date)
    if throttled(_read(settings.state_file), now_epoch, settings.interval):
        return 0

    # No USB device means the phone is elsewhere: do nothing, and do not
    # consume the throttle window.
    if not _usb_present(settings):
        return 0

    # Record the attempt before acting, so an unresponsive phone is not
    # hammered by the next tick.
    _write(settings.state_file, f"{now_epoch}\n")

    def present() -> bool:
        if settings.role == "external":
            return _phone_associated(settings)
        return _station_present(settings)

    # `cmd wifi connect-network` connects despite the temporary no-internet
    # disable and marks the network user-selected, without dropping the radio.
    # The PSK goes on adb's command line but every byte of output is discarded
    # and nothing here prints it.
    if settings.psk:
        _quiet(
            [
                settings.adb,
                "-d",
                "shell",
                "cmd",
                "wifi",
                "connect-network",
                settings.ssid,
                settings.security,
                settings.psk,
            ]
        )
        if wait_for_station(
            present,
            lambda: _now(settings.date),
            lambda seconds: _sleep(settings.sleep, seconds),
            settings.wait_seconds,
            settings.sleep_seconds,
        ):
            return 0

    # Toggling the radio clears a stuck supplicant state at the cost of a
    # short drop.
    _quiet([settings.adb, "-d", "shell", "svc", "wifi", "disable"])
    _sleep(settings.sleep, "2")
    _quiet([settings.adb, "-d", "shell", "svc", "wifi", "enable"])

    if wait_for_station(
        present,
        lambda: _now(settings.date),
        lambda seconds: _sleep(settings.sleep, seconds),
        settings.wait_seconds,
        settings.sleep_seconds,
    ):
        return 0

    # One short line at most: the timer retries after the throttle window.
    print(failure_message(settings.ssid), file=sys.stderr)
    return 1


def main() -> int:
    """The unit entry point; all behaviour is in `run`."""
    return run(Settings.from_env())


if __name__ == "__main__":
    sys.exit(main())
