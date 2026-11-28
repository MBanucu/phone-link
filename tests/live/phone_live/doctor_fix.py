"""The live repair run, ported from ``tests/live/doctor-fix-proxy.sh``.

It still breaks the setup on purpose and requires `phone-doctor-fix` to restore
it, runs as the test package so the daily app keeps its saved proxies, refuses
the daily package, and refuses to start unless the adb route survives the AP
drop.  What changed is that it imports once: editing it during a run no longer
re-reads a half-written file.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from .runtime import LiveError, Runtime
from .settings import Settings

USAGE = """\
usage: sudo tests/live/doctor-fix-proxy.sh
       tests/live/doctor-fix-proxy.sh -h | --help

Break the laptop AP and uninstall the test proxy app, then require
phone-doctor-fix to restore both from the parked test build. It runs as
org.phonelink.proxy.test (port 18080), so the daily app keeps its saved proxies.

Needs the phone, root, a USB tether and an adb route that is not on the AP this
test drops. Nothing is downloaded: the APK comes from PHONE_PROXY_APK or a build
of PHONE_PROXY_APP (default: the sibling phone-link-proxy checkout).

  -h, --help  this text
"""


def log(message: str) -> None:
    print(message, file=sys.stderr)


def _terminate(signum: int, _frame: object) -> None:
    """Turn SIGTERM/SIGHUP into an exception, so the `finally` restores."""
    raise SystemExit(128 + signum)


def names_failure(output: str, identifier: str) -> bool:
    """Whether the ``--analyze`` output names ``identifier`` as a failure.

    Only a ``fail <id> `` line counts.  The human report spells its verdict
    ``FAIL`` and its summary says ``failed``, so a caller that skipped
    ``--analyze`` matches nothing here.
    """
    prefix = f"fail {identifier} "
    return any(line.startswith(prefix) for line in output.splitlines())


def route_survives(serial: str, subnet: str) -> bool:
    """Whether the adb transport is off the AP this harness drops.

    A bare serial is a cable.  A ``host:port`` serial is on a network, and if
    that network is the AP, every adb call after the drop is addressed to
    nothing — including the ones that would put things back.
    """
    if ":" not in serial:
        return True
    address = serial.rsplit(":", 1)[0]
    if subnet.endswith(".0/24"):
        prefix = subnet[: -len(".0/24")] + "."
    else:
        prefix = subnet.rsplit(".", 1)[0] + "."
    return not address.startswith(prefix)


class DoctorFix:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.runtime = Runtime(settings)
        self.passed = 0
        self.failed = 0
        self.doctor = os.environ.get(
            "PHONE_DOCTOR", str(settings.bin_dir / "phone-doctor")
        )
        self.fixer = os.environ.get(
            "PHONE_DOCTOR_FIX", str(settings.bin_dir / "phone-doctor-fix")
        )
        self.serial = ""
        self.app = ""
        self.app_apk = ""
        self.tmp: Path | None = None
        self.daily_pkg = os.environ.get("PHONE_DAILY_PKG", "org.phonelink.proxy")
        self.live_pkg = os.environ.get("PHONE_LIVE_PKG", "org.phonelink.proxy.test")

    def ok(self, description: str) -> None:
        self.passed += 1
        print(f"PASS {description}")

    def bad(self, description: str, detail: str = "") -> None:
        self.failed += 1
        if detail:
            print(f"FAIL {description} ({detail})")
        else:
            print(f"FAIL {description}")

    @staticmethod
    def step(description: str) -> None:
        print(f"\n== {description}")

    # -- commands the run drives --------------------------------------
    def script(self, name: str, *args: str, quiet: bool = False) -> int:
        command = [str(self.s.bin_dir / name), *args]
        try:
            done = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL if quiet else None,
                stderr=subprocess.DEVNULL if quiet else None,
                check=False,
            )
        except OSError:
            return 127
        return done.returncode

    def command(self, path: str, *args: str, quiet: bool = False) -> int:
        try:
            done = subprocess.run(
                [path, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL if quiet else None,
                stderr=subprocess.DEVNULL if quiet else None,
                check=False,
            )
        except OSError:
            return 127
        return done.returncode

    def host(self, *args: str) -> int:
        try:
            done = subprocess.run(
                list(args),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            return 127
        return done.returncode

    def analyze(self) -> str:
        try:
            done = subprocess.run(
                [self.doctor, "--analyze"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                check=False,
            )
        except OSError:
            return ""
        return done.stdout.rstrip("\n")

    def doctor_report(self) -> tuple[int, str]:
        try:
            done = subprocess.run(
                [self.doctor, "--analyze"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
        except OSError:
            return 127, ""
        return done.returncode, done.stdout.rstrip("\n")

    def installed(self) -> bool:
        code, output = self.runtime.adb("shell", "pm", "path", self.s.proxy_pkg)
        return code == 0 and any(
            line.startswith("package:") for line in output.splitlines()
        )

    def ap_up(self) -> bool:
        return self.runtime.ap_up()

    def daily_state(self) -> str:
        code, output = self.runtime.adb(
            "shell",
            "dumpsys",
            "activity",
            "service",
            f"{self.daily_pkg}/.ProxyService",
        )
        if code != 0:
            return ""
        for line in output.replace("\r", "").splitlines():
            if line.lstrip().startswith("state "):
                return line.lstrip()
        return ""

    def daily_path(self) -> str:
        code, output = self.runtime.adb("shell", "pm", "path", self.daily_pkg)
        if code != 0:
            return ""
        for line in output.replace("\r", "").splitlines():
            return line
        return ""

    def restore(self) -> None:
        if self.tmp is None:
            return
        if not self.installed():
            log(f"restoring the proxy app from {self.app_apk}")
            if self.script("phone-proxy-install", self.app_apk) != 0:
                log("restore install failed")
        if not self.ap_up():
            log("restoring the AP")
            if self.script("phone-ap-up") != 0:
                log("restore AP failed")
        left = self.analyze()
        if names_failure(left, "phone_address"):
            log("rejoining the phone to the AP")
            if self.script("phone-wifi-connect") != 0:
                log("restore phone link failed")
        left = self.analyze()
        if names_failure(left, "proxy_request"):
            log("restoring the proxy settings and start")
            if self.script("phone-proxy-setup") != 0:
                log("restore setup failed")
        if self.daily_state() and self.installed():
            self.script("phone-proxy-stop", quiet=True)

    # -- the run -------------------------------------------------------
    def run(self) -> int:
        # The test build, so breaking the setup costs the phone nothing: the
        # daily app keeps its saved proxies, its listener and its port.  The
        # daily package is refused before anything else, including --help.
        if self.live_pkg == self.daily_pkg:
            log(
                "refusing to break the daily app: this harness runs "
                "org.phonelink.proxy.test"
            )
            return 2

        if any(arg in ("-h", "--help") for arg in sys.argv[1:]):
            print(USAGE, end="")
            return 0

        os.environ["PHONE_PROXY_PKG"] = self.live_pkg
        os.environ["PHONE_PROXY_PORT"] = os.environ.get("PHONE_LIVE_PORT", "18080")
        self.s = replace(
            self.s,
            proxy_pkg=self.live_pkg,
            proxy_port=os.environ["PHONE_PROXY_PORT"],
        )
        self.runtime = Runtime(self.s)

        if not self.runtime.root():
            log(f"run this with sudo: it reads {self.s.secrets} and changes the AP")
            return 2
        if not os.access(self.doctor, os.X_OK):
            log(f"phone-doctor not found at {self.doctor}")
            return 2
        if not os.access(self.fixer, os.X_OK):
            log(f"phone-doctor-fix not found at {self.fixer}")
            return 2

        try:
            serial = self.runtime.phone_serial()
        except LiveError as exc:
            log(str(exc))
            return 2
        if serial is None:
            log("no phone attached (see adb devices)")
            return 2
        self.serial = serial
        os.environ["PHONE_SERIAL"] = serial

        self.app = os.environ.get(
            "PHONE_PROXY_APP", str(self.s.root.parent / "phone-link-proxy")
        )
        if self.live_pkg == "org.phonelink.proxy.test":
            built = str(Path(self.app) / "build" / "phone-link-proxy-test.apk")
        else:
            built = str(Path(self.app) / "build" / "phone-link-proxy.apk")
        self.app_apk = os.environ.get("PHONE_PROXY_APK", built)
        self.tmp = Path(tempfile.mkdtemp())

        previous = [
            (number, signal.signal(number, _terminate))
            for number in (signal.SIGTERM, signal.SIGHUP)
        ]
        try:
            return self._measured_run()
        finally:
            self.restore()
            shutil.rmtree(self.tmp, ignore_errors=True)
            for number, handler in previous:
                signal.signal(number, handler)  # type: ignore[arg-type]

    def _measured_run(self) -> int:
        assert self.tmp is not None
        self.step("preconditions")
        if route_survives(self.serial, self.s.ap_subnet):
            self.ok(f"the adb route is not on the AP ({self.serial})")
        else:
            self.bad(f"the adb route is on the AP this test drops ({self.serial})")
            log("  plug the cable (adb over USB), or run phone-adb-wifi so the phone")
            log(
                f"  is reachable another way; the drop cuts every call to "
                f"{self.serial.rsplit(':', 1)[0]}"
            )
            return 2

        if os.path.isfile(self.app_apk):
            self.ok(f"the app checkout's APK is here ({self.app_apk})")
        else:
            self.bad(f"no app APK at {self.app_apk}")
            if os.environ.get("PHONE_PROXY_APK"):
                log("PHONE_PROXY_APK has to name a file")
            else:
                log(f"build it first: (cd {self.app} && nix develop -c ./build.sh)")
            return 2

        if self.script("phone-fix-apk", "--refresh") == 0:
            self.ok("the ambulance box took the build")
        else:
            self.bad("cannot park the app APK in the ambulance box")
            return 2
        parked = Path(self.s.apk_cache) / Path(self.app_apk).name
        try:
            same = parked.read_bytes() == Path(self.app_apk).read_bytes()
        except OSError:
            same = False
        if same:
            self.ok("the parked APK is byte for byte the build")
        else:
            self.bad(f"the parked APK is not the build ({parked})")

        os.environ["PHONE_PROXY_APK"] = self.app_apk
        log(f"APK for the repair: {self.app_apk}")

        if self.installed():
            self.ok(f"the test app is installed ({self.s.proxy_pkg})")
        else:
            if self.script("phone-proxy-install", self.app_apk) == 0:
                self.ok("installed the test app")
            else:
                self.bad("cannot install the test app")
                return 1

        if self.script("phone-proxy-boot") != 0:
            log("adding the test app to the allowlist failed")
        problems = self.analyze()
        if names_failure(problems, "proxy_request"):
            if self.script("phone-proxy-setup", "--port", self.s.proxy_port) != 0:
                log("setup of the test app failed")
            problems = self.analyze()
        if any(line.startswith("fail ") for line in problems.splitlines()):
            self.bad("the test app already has required failures; fix it first")
            log(problems)
            return 1
        self.ok(f"doctor reports no required failures (for {self.s.proxy_pkg})")

        daily_before = self.daily_state()
        daily_apk_before = self.daily_path()
        match = re.search(r"listening on [0-9.]*:([0-9][0-9]*)", daily_before)
        daily_port = match.group(1) if match else ""
        if daily_before:
            self.ok(f"the daily app is listening before the run ({daily_before})")
        else:
            self.ok("the daily app is not running; nothing to preserve")

        code, tether_output = self.runtime.adb(
            "shell", "ip", "-4", "-o", "addr", "show", "rndis0"
        )
        tether = ""
        if code == 0 and tether_output.strip():
            fields = tether_output.replace("\r", "").splitlines()[0].split()
            if len(fields) >= 4:
                tether = fields[3]
        if tether:
            self.ok(f"USB tether is up ({tether})")
        else:
            self.bad(
                "USB tether must be up: the proxy has to answer while the AP is down"
            )
            return 1

        self.step("drop the laptop AP")
        if self.host("nmcli", "connection", "down", self.s.ap_con) == 0:
            self.ok(f"nmcli connection down {self.s.ap_con}")
        else:
            self.bad(f"could not drop {self.s.ap_con}")
            return 1
        tries = 0
        while tries < 10:
            if not self.ap_up():
                break
            time.sleep(1)
            tries += 1
        if self.ap_up():
            self.bad("the AP still has an address")
            return 1
        self.ok("AP is down")
        problems = self.analyze()
        if names_failure(problems, "ap_address"):
            self.ok("doctor names ap_address")
        else:
            self.bad("doctor does not name ap_address")
            log(problems)

        self.step("uninstall the proxy app")
        if self.script("phone-proxy-uninstall", "--yes") == 0:
            self.ok("phone-proxy-uninstall exited 0")
        else:
            self.bad("phone-proxy-uninstall failed")
            return 1
        if self.installed():
            self.bad("the app is still installed after uninstall")
            return 1
        self.ok("proxy app is gone")

        self.step("doctor sees the broken setup")
        code, problems = self.doctor_report()
        if code == 0:
            self.bad("doctor still exits 0 with the proxy app missing")
        else:
            self.ok("doctor exits 1 with the proxy app missing")
        for identifier in ("ap_address", "proxy_app", "proxy_request"):
            if names_failure(problems, identifier):
                self.ok(f"doctor names {identifier}")
            else:
                self.bad(f"doctor does not name {identifier}")

        self.step("phone-doctor-fix repairs it (AP and phone link last)")
        if self.command(self.fixer, "--yes", "--required") == 0:
            self.ok("phone-doctor-fix exited 0")
        else:
            self.bad("phone-doctor-fix exited non-zero")

        self.step("the AP and the phone are back")
        if self.ap_up():
            self.ok("AP has an address again")
        else:
            self.bad("AP is still down")
        if self.s.ap_ip in self.runtime.phone_ips():
            self.ok(f"phone rejoined the AP ({self.s.ap_ip})")
        else:
            self.bad("phone did not rejoin the AP")
        code, report = self.doctor_report()
        if code == 0:
            self.ok("doctor exits 0")
        else:
            self.bad("doctor still exits non-zero")
            log(report)
        problems = self.analyze()
        if any(line.startswith("fail ") for line in problems.splitlines()):
            self.bad("required problems remain after the fix")
            log(problems)
        else:
            self.ok("no required failures remain")
        if self.installed():
            self.ok("the test app is installed again")
        else:
            self.bad("the test app is still missing")
        if re.search(r"^ok +proxy version +[0-9]", report, re.MULTILINE):
            self.ok("the doctor reports the installed app's version")
        else:
            self.bad("the doctor does not report an app version")
            log(
                "\n".join(
                    line for line in report.splitlines() if "proxy version" in line
                )
            )

        daily_apk_after = self.daily_path()
        if daily_apk_after and daily_apk_after == daily_apk_before:
            self.ok(f"the daily app was never uninstalled ({daily_apk_after})")
        else:
            self.bad(
                "the daily app's install changed",
                f"{daily_apk_before or 'gone'} -> {daily_apk_after or 'gone'}",
            )
        if daily_port:
            daily_after = ""
            for _ in range(30):
                daily_after = self.daily_state()
                if f"listening on 0.0.0.0:{daily_port}" in daily_after:
                    break
                time.sleep(2)
            if f"listening on 0.0.0.0:{daily_port}" in daily_after:
                self.ok(f"the daily app came back on port {daily_port} by itself")
            else:
                self.bad(
                    f"the daily app is not back on port {daily_port} without a command",
                    daily_after or "stopped",
                )
                environment = dict(os.environ)
                environment["PHONE_PROXY_PKG"] = self.daily_pkg
                try:
                    subprocess.run(
                        [
                            str(self.s.bin_dir / "phone-proxy-setup"),
                            "--port",
                            daily_port,
                        ],
                        env=environment,
                        stdin=subprocess.DEVNULL,
                        check=False,
                    )
                except OSError:
                    log("putting the daily proxy back failed")

        print(f"\n{self.passed} passed, {self.failed} failed")
        return 0 if self.failed == 0 else 1


def main(argv: list[str] | None = None) -> int:
    if argv is not None:
        sys.argv = [sys.argv[0], *argv]
    return DoctorFix(Settings.load()).run()


if __name__ == "__main__":
    raise SystemExit(main())
