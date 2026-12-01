"""USB-tether cycle: the one screen-driven command left in this checkout.

Unlock and reboot are the shared `phone-tools` commands now, called through
their `bin/` shims; this module keeps only the tether cycle, which locks and
unlocks through that shim to make Android apply the screen-unlocked functions.
"""

from __future__ import annotations

import os
import sys
import time

from .. import phone, ui
from ..shell import capture, die, log, run, status

USAGE_CYCLE = """usage: phone-tether-cycle [--yes]

Switches USB to MTP so RNDIS is off while adb stays up, runs net-check, then
locks and unlocks the phone to apply the screen-unlocked rndis,adb functions
again and verifies the tether with phone-usb-tether-check. --yes skips the
prompt.
"""


def _confirm_tty(prompt: str) -> bool:
    """Ask on /dev/tty, as the bash scripts did; no tty means no."""
    sys.stderr.write(prompt)
    sys.stderr.flush()
    try:
        with open("/dev/tty", encoding="utf-8") as tty:
            return tty.readline().strip() in ("y", "Y", "yes", "YES")
    except OSError:
        return False


def _phone_shell(serial: str, *command: str) -> str:
    return capture(["adb", "-s", serial, "shell", *command]).replace("\r", "")


def _tool(name: str) -> str:
    from .. import actions

    return actions.binary(actions.BY_ID[name])


def phone_tether_cycle(args: list[str]) -> int:
    """Cycle USB tethering around the internet health check."""
    assume_yes = False
    for value in args:
        if value == "--yes":
            assume_yes = True
        elif value in ("-h", "--help"):
            print(USAGE_CYCLE, end="", file=sys.stderr)
            return 0
        else:
            print(USAGE_CYCLE, end="", file=sys.stderr)
            die(f"unknown argument: {value}")

    net_check = os.environ.get("PHONE_NET_CHECK") or _tool("net-check")
    tether_check = os.environ.get("PHONE_TETHER_CHECK") or _tool(
        "phone-usb-tether-check"
    )
    for tool in (net_check, tether_check):
        if not os.access(tool, os.X_OK):
            die(f"missing helper: {tool}")
    unlock = os.environ.get("PHONE_UNLOCK") or ui.unlock_bin() or ""
    if not unlock or not os.access(unlock, os.X_OK):
        die("phone-unlock not found (set PHONE_UNLOCK)")

    disable_tries = int(os.environ.get("PHONE_DISABLE_TRIES") or "15")
    restore_tries = int(os.environ.get("PHONE_RESTORE_TRIES") or "5")
    restore_wait = float(os.environ.get("PHONE_RESTORE_WAIT") or "2")

    serial = phone.phone_serial()
    if not serial:
        die("no phone attached (see adb devices)")

    def usb_config() -> str:
        output = _phone_shell(serial, "getprop", "sys.usb.config")
        return output.splitlines()[0] if output.splitlines() else ""

    def has_rndis(value: str) -> bool:
        return "rndis" in value.lower()

    if not assume_yes and not _confirm_tty(
        f"Disable USB tethering briefly on {serial}? [y/N] "
    ):
        die("aborted")

    restored = False

    def restore() -> bool:
        nonlocal restored
        if restored:
            return True
        log("restoring USB tethering")
        tries = 0
        while tries < restore_tries:
            # The framework ignores data functions while locked and applies the
            # screen-unlocked ones on unlock, so set that default first, force
            # the keyguard and then unlock.
            status(
                [
                    "adb",
                    "-s",
                    serial,
                    "shell",
                    "svc",
                    "usb",
                    "setScreenUnlockedFunctions",
                    "rndis,adb",
                ]
            )
            status(["adb", "-s", serial, "shell", "svc", "usb", "setFunctions"])
            status(["adb", "-s", serial, "shell", "input", "keyevent", "KEYCODE_SLEEP"])
            waited = 0
            while not ui.keyguard(serial) and waited < 5:
                time.sleep(1)
                waited += 1
            run([unlock])
            time.sleep(restore_wait)
            if status([tether_check]) == 0:
                restored = True
                return True
            tries += 1
        log("warning: USB tethering is still off")
        return False

    try:
        current = usb_config()
        if has_rndis(current):
            log("disabling USB tethering (switching to MTP, adb stays up)")
            tries = 0
            while has_rndis(usb_config()):
                # "adb" alone is rejected here and the adb client may abort
                # while the gadget re-enumerates, so re-issue a function the
                # phone accepts.
                status(
                    ["adb", "-s", serial, "shell", "svc", "usb", "setFunctions", "mtp"]
                )
                time.sleep(1)
                tries += 1
                if tries >= disable_tries:
                    die(f"USB tethering did not turn off (usb={usb_config()})")
            off_config = usb_config()
        else:
            off_config = current
            log(f"USB tethering was already off (usb={current})")

        log("running the internet health check")
        completed = run([net_check], timeout=600)
        if completed != 0:
            log("the internet health check failed")
        else:
            log("the internet health check passed")

        log("enabling USB tethering again")
        if not restore():
            die(
                "could not restore USB tethering (phone-unlock needs PHONE_PIN, "
                "so run with sudo)"
            )

        log(
            f"tether cycle: off (usb={off_config}), health check exit "
            f"{completed}, on (usb={usb_config()}, route healthy)"
        )
        if completed == 0:
            log("the laptop kept internet while tethering was off")
        else:
            log(
                "the laptop had no internet while tethering was off "
                "(expected when the tether is the uplink)"
            )
        return 0
    finally:
        if not restored:
            restore()
