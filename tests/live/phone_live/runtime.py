"""The thin edge over adb, curl, systemctl, nft and the host's tools.

Every caller reports its own verdict: a missing binary, a timeout or a non-zero
exit is an empty answer, exactly like ``2>/dev/null`` and ``|| true`` in the
bash harness.  Nothing here decides what a number means.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Sequence

from phone_link import config

from .settings import Settings


class LiveError(RuntimeError):
    """A refusal the operator has to fix; the driver prints it and exits."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Runtime:
    settings: Settings
    serial: str = field(default="")

    def __post_init__(self) -> None:
        self.serial = self.settings.serial

    # -- tools ---------------------------------------------------------
    @staticmethod
    def have(name: str) -> bool:
        return shutil.which(name) is not None

    @staticmethod
    def root() -> bool:
        done = Runtime._run(["id", "-u"])
        if done is None:
            return os.getuid() == 0
        return done.stdout.strip() == "0"

    @staticmethod
    def _run(
        argv: Sequence[str],
        *,
        timeout: float = 120.0,
        stdin: str | None = None,
    ) -> subprocess.CompletedProcess[str] | None:
        try:
            if stdin is None:
                return subprocess.run(
                    list(argv),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            return subprocess.run(
                list(argv),
                input=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None

    def capture(
        self, argv: Sequence[str], *, timeout: float = 120.0, stdin: str | None = None
    ) -> str:
        done = self._run(argv, timeout=timeout, stdin=stdin)
        return done.stdout.rstrip("\n") if done is not None else ""

    def status(self, argv: Sequence[str], *, timeout: float = 120.0) -> int:
        done = self._run(argv, timeout=timeout)
        return done.returncode if done is not None else 127

    def both(
        self, argv: Sequence[str], *, timeout: float = 120.0, stdin: str | None = None
    ) -> tuple[int, str]:
        done = self._run(argv, timeout=timeout, stdin=stdin)
        if done is None:
            return 127, ""
        return done.returncode, done.stdout.rstrip("\n")

    # -- root ----------------------------------------------------------
    def root_capture(
        self, argv: Sequence[str], *, timeout: float = 120.0
    ) -> str | None:
        if self.root():
            return self.capture(argv, timeout=timeout)
        if (
            self.have(self.settings.sudo)
            and self.status([self.settings.sudo, "-n", "true"], timeout=10) == 0
        ):
            return self.capture([self.settings.sudo, "-n", *argv], timeout=timeout)
        return None

    def root_status(self, argv: Sequence[str], *, timeout: float = 120.0) -> int | None:
        if self.root():
            return self.status(argv, timeout=timeout)
        if (
            self.have(self.settings.sudo)
            and self.status([self.settings.sudo, "-n", "true"], timeout=10) == 0
        ):
            return self.status([self.settings.sudo, "-n", *argv], timeout=timeout)
        return None

    # -- adb -----------------------------------------------------------
    def adb(self, *args: str, timeout: float = 120.0) -> tuple[int, str]:
        serial = self.serial or self.phone_serial() or ""
        if not serial:
            return 127, ""
        return self.both([self.settings.adb, "-s", serial, *args], timeout=timeout)

    def phone_serial(self) -> str | None:
        """The one attached phone, or None; two phones are a refusal.

        ``PHONE_SERIAL`` wins.  This keeps ``phone-net.sh``'s rule: choosing one
        of two devices silently is how a destructive command hits the wrong
        phone.
        """
        if self.serial:
            return self.serial
        if not self.have(self.settings.adb):
            return None
        code, output = self.both([self.settings.adb, "devices"], timeout=30)
        if code != 0:
            return None
        serials = [
            fields[0]
            for fields in (line.split() for line in output.splitlines())
            if len(fields) >= 2 and fields[1] == "device"
        ]
        if not serials:
            return None
        if len(serials) == 1:
            self.serial = serials[0]
            os.environ["PHONE_SERIAL"] = serials[0]
            return serials[0]
        raise LiveError(
            "more than one adb device is attached "
            f"({' '.join(serials)}); set PHONE_SERIAL to the one to use"
        )

    def phone_ips(self) -> list[str]:
        code, output = self.adb("shell", "ip -4 -o addr show 2>/dev/null")
        if code != 0:
            return []
        addresses: list[str] = []
        for line in output.replace("\r", "").splitlines():
            fields = line.split()
            if len(fields) < 4:
                continue
            address = fields[3].split("/")[0]
            if address and not address.startswith("127."):
                addresses.append(address)
        return addresses

    # -- host state ----------------------------------------------------
    def ap_up(self) -> bool:
        code, output = self.both(
            ["ip", "-4", "-br", "addr", "show", self.settings.ap_if]
        )
        return code == 0 and re.search(r" [0-9]+\.[0-9]+", output) is not None

    def tunnel_active(self) -> bool:
        if not self.have(self.settings.systemctl):
            return False
        return (
            self.status(
                [self.settings.systemctl, "is-active", "--quiet", "phone-tun.service"],
                timeout=30,
            )
            == 0
        )

    def tunnel_route(self) -> bool:
        return self.settings.tun_if in self.capture(["ip", "route", "get", "1.1.1.1"])


def proxy_password(settings: Settings) -> str | None:
    """PHONE_SOCKS_PASS from the environment or the root-only secrets file.

    Unlike the bash, a missing key is ``None`` rather than an empty password: a
    socks run then says it has no password instead of sending ``user:@host``.
    """
    if os.environ.get("PHONE_SOCKS_PASS"):
        return os.environ["PHONE_SOCKS_PASS"]
    if not os.path.isfile(settings.secrets) or not os.access(settings.secrets, os.R_OK):
        return None
    return config.read_env_file(settings.secrets).get("PHONE_SOCKS_PASS") or None
