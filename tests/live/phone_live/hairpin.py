"""The AP hairpin measurement, ported from ``tests/live/hairpin-measure.sh``.

The command line, the evidence files and the markdown are unchanged; what
changed is that the state machine, the parsers and the arithmetic are Python and
are imported once.  The runbook is ``docs/hairpin-measure.md``.

Read-only modes (``--self-test``, ``--dry-run``, ``--check``, ``--compare``)
need no phone, no root and write nothing.  A measurement reads the feature that
is already live and leaves every network setting as it found it; the one
exception is ``--fallback``, which stops the tunnel and its toggle timer and
restores both with a ``finally``.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from . import parse
from .evidence import Evidence, compare as compare_table
from .runtime import LiveError, Runtime, proxy_password
from .settings import ROOT, Settings

USAGE = """\
usage: tests/live/hairpin-measure.sh --check
       tests/live/hairpin-measure.sh --dry-run
       tests/live/hairpin-measure.sh --self-test
       tests/live/hairpin-measure.sh --compare BEFORE_DIR AFTER_DIR
       sudo tests/live/hairpin-measure.sh --mode before|after|auto [options]

  --check              print what this host and phone can measure; no writes
  --dry-run            print the plan and the commands; no phone, no root
  --self-test          exercise the parsers and summaries; no phone, no root
  --compare A B        render the before/after table from two evidence dirs
  --mode MODE          before (link-only, cellular default), after (hairpin),
                       or auto (hairpin active -> after, otherwise before)
  --out DIR            evidence directory (default result-live/hairpin-<UTC>)
  --via tunnel|socks   laptop requests through the TUN (default) or the
                       SOCKS listener (matches the older 500/200 numbers)
  --fallback           stop phone-tun and time the cellular fallback; needs
                       #46, root, hairpin active and PHONE_MEASURE_ALLOW_FALLBACK=1
  --bootstrap          time AP up -> AP validated; needs #43/#44 and live hairpin
  --battery-minutes N  monitoring window, 0 to skip the 30 minute wait
  --no-battery         same as --battery-minutes 0
  --no-shared          skip the phone+laptop concurrent 8 MB pair
  --quick              short smoke run: 20/20/2 requests, 2 minute window
  -h, --help           this text
"""


def log(message: str) -> None:
    print(message, file=sys.stderr)


def die(message: str) -> None:
    log(f"error: {message}")
    raise SystemExit(2)


def now_ms() -> int:
    return int(time.time() * 1000)


def utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def utc_stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def _terminate(signum: int, _frame: object) -> None:
    """Turn SIGTERM/SIGHUP into an exception, so the `finally` runs."""
    raise SystemExit(128 + signum)


def _trap_termination() -> list[tuple[int, object]]:
    return [
        (number, signal.signal(number, _terminate))
        for number in (signal.SIGTERM, signal.SIGHUP)
    ]


def _restore_termination(previous: list[tuple[int, object]]) -> None:
    for number, handler in previous:
        signal.signal(number, handler)  # type: ignore[arg-type]


class Hairpin:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.runtime = Runtime(settings)
        self.mode = "auto"
        self.run = False
        self.dry_run = False
        self.check = False
        self.self_testing = False
        self.fallback = False
        self.bootstrap = False
        self.compare_before = ""
        self.compare_after = ""
        self.out = ""
        self.shared = 1
        self.phase = ""
        self.started_at = utc_stamp()
        self.started_iso = utc_now_iso()
        self.evidence: Evidence | None = None
        self.monitor: threading.Thread | None = None
        self.monitor_stop = threading.Event()
        self.fallback_restore = False
        self.fallback_timer_was = False
        self.fallback_tunnel_was = False
        self.monitor_started = 0

        self.hairpin_forward = "unknown"
        self.hairpin_nat = "unknown"
        self.hairpin_dhcp = "unknown"
        self.ap_validated = "unknown"
        self.default_transport = "unknown"
        self.ap_netid = ""
        self.default_netid = ""
        self.ap_created_ms = ""
        self.ap_first_validated_ms = ""
        self.temp_disabled = "unknown"

    # -- arguments -----------------------------------------------------
    def parse_args(self, argv: list[str]) -> None:
        overrides: dict[str, object] = {}
        index = 0
        while index < len(argv):
            arg = argv[index]
            if arg == "--check":
                self.check = True
            elif arg == "--dry-run":
                self.dry_run = True
            elif arg == "--self-test":
                self.self_testing = True
            elif arg == "--mode":
                index += 1
                if index >= len(argv):
                    die("--mode needs before, after or auto")
                self.mode = argv[index]
                self.run = True
            elif arg == "--out":
                index += 1
                if index >= len(argv):
                    die("--out needs a directory")
                self.out = argv[index]
            elif arg == "--via":
                index += 1
                if index >= len(argv):
                    die("--via needs tunnel or socks")
                overrides["via"] = argv[index]
            elif arg == "--fallback":
                self.fallback = True
                self.run = True
            elif arg == "--bootstrap":
                self.bootstrap = True
                self.run = True
            elif arg == "--battery-minutes":
                index += 1
                if index >= len(argv):
                    die("--battery-minutes needs a number")
                overrides["battery_minutes"] = argv[index]
            elif arg == "--no-battery":
                overrides["battery_minutes"] = "0"
            elif arg == "--no-shared":
                self.shared = 0
            elif arg == "--quick":
                overrides.update(
                    {
                        "seq": 20,
                        "par": 20,
                        "par_workers": 10,
                        "laptop_downloads": 2,
                        "phone_samples": 3,
                        "phone_downloads": 1,
                        "battery_minutes": 2,
                    }
                )
            elif arg == "--compare":
                if index + 2 >= len(argv):
                    die("--compare needs BEFORE_DIR AFTER_DIR")
                self.compare_before = argv[index + 1]
                self.compare_after = argv[index + 2]
                index += 2
            elif arg in ("-h", "--help"):
                print(USAGE, end="")
                raise SystemExit(0)
            else:
                print(USAGE, end="", file=sys.stderr)
                die(f"unknown option: {arg}")
            index += 1

        if self.out == "":
            self.out = os.environ.get("PHONE_MEASURE_OUT", "")
        if self.mode not in ("before", "after", "auto"):
            die("--mode must be before, after or auto")
        via = str(overrides.get("via", self.s.via))
        if via not in ("tunnel", "socks"):
            die("--via must be tunnel or socks")
        battery = overrides.get("battery_minutes")
        if battery is not None:
            text = str(battery)
            if not text.isdigit():
                die("--battery-minutes must be a non-negative integer")
            overrides["battery_minutes"] = int(text)
        if overrides:
            self.s = replace(self.s, **cast(Any, overrides))
            self.runtime = Runtime(self.s)

    # -- self test -----------------------------------------------------
    def self_test(self) -> int:
        passed = 0
        failed = 0

        def ok(description: str) -> None:
            nonlocal passed
            passed += 1
            print(f"PASS {description}")

        def bad(description: str) -> None:
            nonlocal failed
            failed += 1
            print(f"FAIL {description}")

        line = parse.stats([5, 1, 3, 2, 4]).line()
        if "n=5" in line and "median=3.000" in line and "p95=5.000" in line:
            ok("stats median and p95")
        else:
            bad(f"stats median and p95 ({line})")

        cases = (
            ("8388608", "600751000", "111.71"),
            ("8388608", "1255250692", "53.46"),
        )
        for size, nanoseconds, expected in cases:
            got = parse.mbps_from_ns(size, nanoseconds)
            if got == expected:
                ok(f"mbps_from_ns {nanoseconds} ns = {expected} Mbps")
            else:
                bad(f"mbps_from_ns {nanoseconds} ns (got {got})")

        got = parse.mbps_from_ns(0, 0)
        if got == "0":
            ok("mbps_from_ns zero duration is not a rate")
        else:
            bad(f"mbps_from_ns zero duration (got {got})")

        clients = parse.parse_clients(
            "\n".join(
                (
                    "  running     port 1081 · ↓ 1.0 MB · ↑ 1.0 MB · 32 clients",
                    "  running     port 1082 · ↓ 0.0 MB · ↑ 0.0 MB · 5 clients",
                )
            )
        )
        if clients == 37:
            ok("proxy client counts are summed")
        else:
            bad(f"proxy client counts ({clients})")

        maximum = parse.parse_max_connections("max_connections 256\nport 1081\n")
        if maximum == "256":
            ok("max_connections parses")
        else:
            bad(f"max_connections ({maximum})")

        times = parse.parse_ping_times(
            "64 bytes from 1.1.1.1: icmp_seq=1 ttl=57 time=14.5 ms\n"
        )
        if times == ["14.5"]:
            ok("ping time parses")
        else:
            bad(f"ping time ({times})")

        url = parse.parse_url("http://speed.cloudflare.com/__down?bytes=8388608")
        if (
            url is not None
            and url.host == "speed.cloudflare.com"
            and url.port == 80
            and url.path == "/__down?bytes=8388608"
        ):
            ok("URL host/port/path parse")
        else:
            bad(f"URL parse ({url})")

        if parse.parse_url("https://example.com/") is None:
            ok("https URL is rejected for the nc path")
        else:
            bad("https URL should be rejected for nc")

        if parse.parse_url("http://example.com/x;rm") is None:
            ok("unsafe URL is rejected")
        else:
            bad("semicolon URL should be rejected")

        if parse.rules_have_hairpin_nat(
            "table ip phone_link_hairpin {\n chain postrouting { masquerade }\n}\n"
        ):
            ok("hairpin NAT rule parses")
        else:
            bad("hairpin NAT rule")

        if parse.rules_have_forward(
            'table inet phone_link_ap {\n iifname "wlp110s0" ip saddr '
            "192.168.77.232 accept\n}\n"
        ):
            ok("scoped forward rule parses")
        else:
            bad("scoped forward rule")

        print(f"\n{passed} passed, {failed} failed")
        return 0 if failed == 0 else 1

    # -- check ---------------------------------------------------------
    def check_prereqs(self) -> None:
        print("hairpin measurement check")
        print(f"  root: {self.runtime.capture(['id', '-u']) or os.getuid()}")
        for name in (
            self.s.adb,
            self.s.curl,
            self.s.iw,
            self.s.nft,
            self.s.systemctl,
            self.s.timeout,
        ):
            print(
                f"  tool: {os.path.basename(name):<12} "
                f"{'yes' if self.runtime.have(name) else 'NO'}"
            )
        print(f"  proxy: {self.s.proxy_host}:{self.s.proxy_port} ({self.s.proxy_pkg})")
        print(f"  AP: {self.s.ap_if} {self.s.ap_ssid}")
        print(f"  tunnel: {'active' if self.runtime.tunnel_active() else 'inactive'}")
        print(f"  tunnel route: {'yes' if self.runtime.tunnel_route() else 'no'}")
        if self.require_phone():
            print(f"  phone: {self.runtime.serial}")
            self.detect_network()
            print(
                f"  hairpin: forward={self.hairpin_forward} nat={self.hairpin_nat} "
                f"dhcp={self.hairpin_dhcp} ap_validated={self.ap_validated}"
            )
            print(f"  default network: {self.default_transport}")
            print(f"  proxy listener: {parse.proxy_state_word(self.proxy_dump())}")
            code, _ = self.runtime.adb("shell", "command -v curl >/dev/null 2>&1")
            if code == 0:
                print("  phone TLS client: yes")
            else:
                print("  phone TLS client: no (HTTPS request latency unavailable)")
            print(
                "  fail-open (#46): "
                f"{'present' if self.fail_open_present() else 'absent'}"
            )
        else:
            print("  phone: none (dry-run and self-test still work)")
            print("  phone TLS client: unknown (no phone)")
        print("\navailability")
        if self.hairpin_forward == "yes" and (
            self.hairpin_nat == "yes" or self.ap_validated == "yes"
        ):
            print("  hairpin metrics: yes")
        else:
            print(
                "  hairpin metrics: UNAVAILABLE (needs #43/#44; "
                "no scoped forward/NAT/validated AP)"
            )
        print("  phone 8 MB: yes when adb and nc are present")
        print("  phone HTTPS request: only with a TLS client on the phone")
        print(
            "  laptop soak: "
            f"{'yes' if self.runtime.have(self.s.curl) else 'UNAVAILABLE (no curl)'}"
        )
        print("  proxy peak + battery: yes when adb is present")
        print(
            "  fallback: "
            + (
                "yes (needs #46 + --fallback)"
                if self.fail_open_present()
                else "UNAVAILABLE (needs #46)"
            )
        )
        print(
            "  bootstrap: "
            + (
                "yes"
                if self.hairpin_forward == "yes"
                else "UNAVAILABLE (needs #43/#44)"
            )
        )

    def dry_run_plan(self) -> None:
        mode = self.mode
        if mode == "auto":
            mode = "before or after (decided by read-only feature detection)"
        print(
            f"""\
hairpin measurement dry run — nothing is executed and no network is read

phase: {mode}
evidence: {self.out or "result-live/hairpin-<UTC>"}
laptop requests: {self.s.via}, {self.s.soak_url}
8 MB source: {self.s.bytes_url} ({self.s.bytes_expected} bytes)

1. feature detection (read-only): nft forward accept + phone_link_hairpin NAT,
   dumpsys connectivity AP VALIDATED, DHCP router/DNS, fail-open unit.
   after mode with no hairpin -> all hairpin numbers are UNAVAILABLE (#43/#44).
2. phone, "before" = direct cellular / "after" = hairpin:
   ping {self.s.phone_samples} x {self.s.https_host} (ICMP)
   {self.s.phone_samples} x TCP :{self.s.https_port} on the same target
   HTTPS request only if the phone has curl (otherwise UNAVAILABLE)
   {self.s.phone_downloads} x 8 MB over HTTP with nc, body bytes counted on the phone
3. laptop:
   {self.s.seq} sequential + {self.s.par} at concurrency {self.s.par_workers} through {self.s.via}
   {self.s.laptop_downloads} x 8 MB, exact size from curl
4. proxy: client count every 5 s, max_connections, CPU snapshot
   battery: {self.s.battery_minutes} minutes (0 skips), level/temperature/charging state
   AP: iw station dump before/after, retries and failed frames as deltas
5. shared (after only): phone and laptop 8 MB at the same time
6. fallback (only with --fallback): requires #46, root, PHONE_MEASURE_ALLOW_FALLBACK=1;
   stops the toggle timer then phone-tun, times the first phone TCP :443 success, restores both
7. bootstrap (only with --bootstrap): requires #43/#44; waits for the AP to be
   VALIDATED, reports AP-up age and whether Android set TEMPORARY_DISABLED

Unavailable today (not measured, not guessed):
- hairpin phone latency/throughput, shared bottleneck, bootstrap: needs #43/#44
- fallback: needs #46
- HTTPS request latency: the phone has nc/toybox/ping and no curl, so only
  ICMP and TCP :443 are measured unless a TLS client is present"""
        )

    # -- feature detection ---------------------------------------------
    def require_phone(self) -> bool:
        if self.runtime.serial:
            return True
        if not self.runtime.have(self.s.adb):
            return False
        try:
            serial = self.runtime.phone_serial()
        except LiveError as exc:
            die(str(exc))
        return serial is not None

    def detect_network(self) -> None:
        self.ap_validated = "unknown"
        self.default_transport = "unknown"
        self.ap_netid = ""
        self.default_netid = ""
        self.ap_created_ms = ""
        self.ap_first_validated_ms = ""
        self.temp_disabled = "unknown"

        override = os.environ.get("PHONE_HAIRPIN_ACTIVE")
        if override == "0":
            self.hairpin_forward = "no"
            self.hairpin_nat = "no"
        elif override == "1":
            self.hairpin_forward = "yes"
            self.hairpin_nat = "yes"

        if self.runtime.have(self.s.nft):
            rules = self.runtime.root_capture([self.s.nft, "list", "ruleset"])
            if rules is not None:
                self.hairpin_forward = (
                    "yes" if parse.rules_have_forward(rules) else "no"
                )
                self.hairpin_nat = (
                    "yes" if parse.rules_have_hairpin_nat(rules) else "no"
                )

        if self.runtime.have("ps"):
            processes = self.runtime.capture(["ps", "-eo", "args="])
            needle = f"--interface={self.s.ap_if}"
            if needle in processes and "option:router," in processes:
                self.hairpin_dhcp = "yes"
            elif needle in processes:
                self.hairpin_dhcp = "no"

        if not self.runtime.serial:
            return
        code, dump = self.runtime.adb("shell", "dumpsys", "connectivity")
        if code != 0:
            return
        state = parse.parse_connectivity(dump, self.s.ap_ssid)
        self.ap_validated = state.ap_validated
        self.default_transport = state.default_transport
        self.ap_netid = state.ap_netid
        self.default_netid = state.default_netid
        self.ap_created_ms = state.ap_created_ms
        self.ap_first_validated_ms = state.ap_first_validated_ms

        code, wifi = self.runtime.adb("shell", "dumpsys", "wifi")
        self.temp_disabled = (
            "yes" if code == 0 and parse.wifi_temporarily_disabled(wifi) else "no"
        )

    def hairpin_live(self) -> bool:
        override = os.environ.get("PHONE_HAIRPIN_ACTIVE")
        if override == "0":
            return False
        if override == "1":
            return True
        return self.hairpin_forward == "yes" and (
            self.hairpin_nat == "yes" or self.ap_validated == "yes"
        )

    def fail_open_present(self) -> bool:
        override = os.environ.get("PHONE_MEASURE_FAILOPEN")
        if override == "1":
            return True
        if override == "0":
            return False
        if not self.runtime.have(self.s.systemctl):
            return False
        units = self.runtime.capture(
            [self.s.systemctl, "list-unit-files", "--no-pager"]
        )
        if self.s.failopen_unit in units:
            return True
        return (
            self.runtime.status(
                [self.s.systemctl, "cat", self.s.failopen_unit], timeout=30
            )
            == 0
        )

    def proxy_dump(self) -> str:
        code, output = self.runtime.adb(
            "shell",
            "dumpsys",
            "activity",
            "service",
            f"{self.s.proxy_pkg}/.ProxyService",
        )
        return output if code == 0 else ""

    # -- phone probes --------------------------------------------------
    def phone_reachable(self) -> bool:
        host = os.environ.get("PHONE_MEASURE_REACH_HOST", "1.1.1.1")
        code, _ = self.runtime.adb("shell", f"nc -z -w 3 -4 {host} 443 >/dev/null 2>&1")
        return code == 0

    def phone_ping_series(self, host: str, samples: int) -> list[str] | None:
        code, output = self.runtime.adb(
            "shell", f"ping -c {samples} -i 0.2 -W 2 {host}"
        )
        if code != 0:
            return None
        times = parse.parse_ping_times(output)
        return times or None

    def phone_tcp443_series(self, host: str, samples: int) -> list[int] | None:
        values: list[int] = []
        for _ in range(samples):
            command = (
                "s=$(date +%s%N); "
                f"nc -z -w 5 -4 {host} {self.s.https_port} >/dev/null 2>&1; "
                "r=$?; e=$(date +%s%N); echo $r $((e-s))"
            )
            code, output = self.runtime.adb("shell", command)
            fields = output.replace("\r", "").split()
            if code != 0 or len(fields) < 2 or fields[0] != "0":
                return None
            value = fields[1]
            if not value.isdigit():
                return None
            values.append(int(value) // 1_000_000)
        return values or None

    def phone_https_series(self, host: str, samples: int) -> list[int] | None:
        values: list[int] = []
        for _ in range(samples):
            command = (
                "curl -sS -o /dev/null -w '%{http_code} %{time_total}' "
                f"--max-time 20 https://{host}/ 2>/dev/null"
            )
            code, output = self.runtime.adb("shell", command)
            fields = output.replace("\r", "").split()
            if code != 0 or len(fields) < 2 or fields[0] != "200":
                return None
            try:
                values.append(int(f"{float(fields[1]) * 1000:.0f}"))
            except ValueError:
                return None
        return values or None

    def phone_fetch_bytes(
        self, host: str, port: int, path: str, timeout_s: int
    ) -> tuple[str, str] | None:
        """Fetch one body with the phone's nc, keeping its stdin open.

        The FIFO is the bash harness's trick: the phone's ``nc`` must not see
        EOF before the server closes, or it sends FIN before the response.
        """
        evidence = self.evidence
        if evidence is None or not self.runtime.serial:
            return None
        fifo = evidence.work / f"phone-in.{os.getpid()}"
        try:
            fifo.unlink(missing_ok=True)
            os.mkfifo(fifo)
        except OSError:
            return None
        command = (
            "s=$(date +%s%N); "
            f"n=$(nc -4 -w {timeout_s} -W {timeout_s} {host} {port} "
            "| sed '1,/^\\r$/d' | wc -c); "
            "e=$(date +%s%N); echo $n $((e-s))"
        )
        argv = [
            self.s.timeout,
            str(timeout_s + 15),
            self.s.adb,
            "-s",
            self.runtime.serial,
            "shell",
            command,
        ]
        read_fd = -1
        write_fd = -1
        try:
            write_fd = os.open(fifo, os.O_RDWR)
            read_fd = os.open(fifo, os.O_RDONLY)
            os.write(
                write_fd,
                f"GET {path} HTTP/1.0\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode(),
            )
            done = subprocess.run(
                argv,
                stdin=read_fd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=timeout_s + 20,
                check=False,
            )
            output = done.stdout
        except (OSError, subprocess.TimeoutExpired):
            return None
        finally:
            if read_fd >= 0:
                os.close(read_fd)
            if write_fd >= 0:
                os.close(write_fd)
            fifo.unlink(missing_ok=True)

        lines = [line.strip() for line in output.splitlines() if line.strip()]
        if not lines:
            return None
        fields = lines[0].split()
        if len(fields) < 2 or not fields[0].isdigit() or not fields[1].isdigit():
            return None
        return fields[0], fields[1]

    def measure_phone(self, path: str, target: str, samples: int) -> None:
        evidence = self.evidence
        assert evidence is not None
        self.set_phase("phone")
        self.detect_network()
        evidence.append(
            "phone-state.csv",
            f"{int(time.time())},{path},{self.ap_validated},"
            f"{self.default_transport},{self.temp_disabled},{self.ap_netid},"
            f"{self.default_netid},{self.ap_created_ms},"
            f"{self.ap_first_validated_ms}",
        )

        times = self.phone_ping_series(target, samples)
        if times:
            for index, sample in enumerate(times, 1):
                evidence.append(
                    "phone-latency.csv",
                    f"{path},{self.phase},icmp,{target},{index},1,{sample}",
                )
            median = f"{parse.stats([float(v) for v in times]).median:.3f}"
            evidence.record(
                "phone_icmp_median_ms",
                median,
                "measured",
                f"phone-latency.csv ({path})",
            )
        else:
            evidence.unavailable("phone_icmp_median_ms", "phone did not answer ping")

        tcp = self.phone_tcp443_series(target, samples)
        if tcp:
            for index, latency in enumerate(tcp, 1):
                evidence.append(
                    "phone-latency.csv",
                    f"{path},{self.phase},tcp443,{target},{index},1,{latency}",
                )
            median = f"{parse.stats([float(v) for v in tcp]).median:.3f}"
            evidence.record(
                "phone_tcp443_median_ms",
                median,
                "measured",
                f"phone-latency.csv ({path})",
            )
        else:
            evidence.unavailable(
                "phone_tcp443_median_ms",
                f"phone could not open TCP {self.s.https_port}",
            )

        code, _ = self.runtime.adb("shell", "command -v curl >/dev/null 2>&1")
        if code == 0:
            https = self.phone_https_series(target, samples)
            if https:
                for index, latency in enumerate(https, 1):
                    evidence.append(
                        "phone-latency.csv",
                        f"{path},{self.phase},https,{target},{index},1,{latency}",
                    )
                median = f"{parse.stats([float(v) for v in https]).median:.3f}"
                evidence.record(
                    "phone_https_median_ms",
                    median,
                    "measured",
                    f"phone-latency.csv ({path})",
                )
            else:
                evidence.unavailable(
                    "phone_https_median_ms", "phone curl did not complete"
                )
        else:
            evidence.unavailable(
                "phone_https_median_ms",
                "phone has no curl/wget/openssl; ICMP and TCP :443 recorded instead",
            )

        url = parse.parse_url(self.s.bytes_url)
        if url is None:
            evidence.unavailable(
                "phone_8mb_mbps",
                "PHONE_MEASURE_BYTES_URL is not a plain http:// URL",
            )
            return
        for index in range(1, self.s.phone_downloads + 1):
            fetched = self.phone_fetch_bytes(url.host, url.port, url.path, 60)
            if fetched is None:
                evidence.append(
                    "phone-download.csv",
                    f"{path},{self.phase},{self.s.bytes_url},{index},0,0,"
                    f"{self.s.bytes_expected},0,0",
                )
                evidence.unavailable(
                    f"phone_8mb_mbps_{index}", "phone nc transfer failed"
                )
                continue
            size, nanoseconds = fetched
            mbps = parse.mbps_from_ns(size, nanoseconds)
            ok = "1" if size == self.s.bytes_expected else "0"
            evidence.append(
                "phone-download.csv",
                f"{path},{self.phase},{self.s.bytes_url},{index},{ok},"
                f"{size},{self.s.bytes_expected},{nanoseconds},{mbps}",
            )
            evidence.record(
                f"phone_8mb_mbps_{index}",
                mbps,
                "measured",
                f"phone-download.csv ({path}, {size}/{self.s.bytes_expected} bytes)",
            )

    # -- laptop probes -------------------------------------------------
    def curl_request(self, url: str, mode: str) -> str | None:
        maximum = {"download": "180", "parallel": "120"}.get(mode, "30")
        command = [
            self.s.curl,
            "-4",
            "-sS",
            "--max-time",
            maximum,
            "-o",
            "/dev/null",
            "-w",
            (
                "%{http_code} %{time_total} %{size_download}"
                if mode == "download"
                else "%{http_code} %{time_total}"
            ),
        ]
        if self.s.via == "socks":
            password = proxy_password(self.s)
            if password is None:
                return None
            command += [
                "--socks5-hostname",
                f"{self.s.proxy_user}:{password}@{self.s.proxy_host}:"
                f"{self.s.proxy_port}",
            ]
        command.append(url)
        try:
            done = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=int(maximum) + 20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if done.returncode != 0:
            return None
        return done.stdout.strip()

    def measure_laptop_soak(self) -> None:
        evidence = self.evidence
        assert evidence is not None
        self.set_phase("laptop")
        if not self.runtime.have(self.s.curl):
            evidence.unavailable("laptop_soak", "curl is not installed on the laptop")
            return
        if self.s.via == "tunnel" and not self.runtime.tunnel_route():
            evidence.unavailable(
                "laptop_soak",
                f"1.1.1.1 does not resolve via {self.s.tun_if} (tunnel down)",
            )
            return
        if self.s.via == "socks" and proxy_password(self.s) is None:
            evidence.unavailable(
                "laptop_soak",
                f"no proxy password in PHONE_SOCKS_PASS or {self.s.secrets}",
            )
            return

        log(f"laptop soak: {self.s.seq} sequential through {self.s.via}")
        sequential: list[tuple[str, str]] = []
        for index in range(1, self.s.seq + 1):
            result = self.curl_request(self.s.soak_url, "short")
            if result is None:
                code, elapsed = "000", "0"
            else:
                fields = result.split()
                code = fields[0] if fields else "000"
                elapsed = fields[1] if len(fields) > 1 else "0"
            sequential.append((code, elapsed))
            evidence.append(
                "laptop-soak-seq.csv",
                f"{self.phase},{self.s.via},{self.s.soak_url},{index},{code},{elapsed}",
            )
        failures = sum(1 for code, _ in sequential if code != "200")
        values = parse.stats([float(elapsed) for _, elapsed in sequential])
        p95 = f"{values.p95:.3f}" if values.n else ""
        evidence.record(
            "laptop_seq_requests",
            str(self.s.seq),
            "measured",
            "laptop-soak-seq.csv",
        )
        evidence.record(
            "laptop_seq_failures",
            str(failures),
            "measured",
            "laptop-soak-seq.csv",
        )
        evidence.record("laptop_seq_p95_s", p95, "measured", "laptop-soak-seq.csv")

        log(
            f"laptop soak: {self.s.par} at concurrency "
            f"{self.s.par_workers} through {self.s.via}"
        )

        def worker(index: int) -> tuple[int, str, str]:
            result = self.curl_request(self.s.soak_url, "parallel")
            if result is None:
                return index, "000", "0"
            fields = result.split()
            code = fields[0] if fields else "000"
            elapsed = fields[1] if len(fields) > 1 else "0"
            return index, code, elapsed

        parallel: list[tuple[str, str]] = []
        with ThreadPoolExecutor(max_workers=self.s.par_workers) as pool:
            futures = [pool.submit(worker, i) for i in range(1, self.s.par + 1)]
            for future in as_completed(futures):
                index, code, elapsed = future.result()
                parallel.append((code, elapsed))
                evidence.append(
                    "laptop-soak-par.csv",
                    f"{self.phase},{self.s.via},{self.s.soak_url},{index},"
                    f"{code},{elapsed}",
                )
        failures = sum(1 for code, _ in parallel if code != "200")
        values = parse.stats([float(elapsed) for _, elapsed in parallel])
        p95 = f"{values.p95:.3f}" if values.n else ""
        evidence.record(
            "laptop_par_requests",
            str(self.s.par),
            "measured",
            "laptop-soak-par.csv",
        )
        evidence.record(
            "laptop_par_failures",
            str(failures),
            "measured",
            "laptop-soak-par.csv",
        )
        evidence.record("laptop_par_p95_s", p95, "measured", "laptop-soak-par.csv")

        log(f"laptop downloads: {self.s.laptop_downloads} x 8 MB")
        for index in range(1, self.s.laptop_downloads + 1):
            result = self.curl_request(self.s.bytes_url, "download")
            if result is None:
                evidence.append(
                    "laptop-download.csv",
                    f"{self.phase},{self.s.via},{self.s.bytes_url},{index},"
                    f"000,0,0,{self.s.bytes_expected}",
                )
                evidence.unavailable(
                    f"laptop_8mb_mbps_{index}", "laptop curl download failed"
                )
                continue
            fields = result.split()
            code = fields[0] if fields else "000"
            elapsed = fields[1] if len(fields) > 1 else "0"
            size = fields[2] if len(fields) > 2 else "0"
            mbps = parse.mbps_from_seconds(size, elapsed)
            evidence.append(
                "laptop-download.csv",
                f"{self.phase},{self.s.via},{self.s.bytes_url},{index},"
                f"{code},{elapsed},{size},{self.s.bytes_expected}",
            )
            evidence.record(
                f"laptop_8mb_mbps_{index}",
                mbps,
                "measured",
                f"laptop-download.csv ({size}/{self.s.bytes_expected} bytes)",
            )

    # -- telemetry -----------------------------------------------------
    def battery_sample(self) -> str:
        code, dump = self.runtime.adb("shell", "dumpsys", "battery")
        if code != 0:
            return ""
        return parse.parse_battery(dump).fields()

    def _phase_name(self) -> str:
        evidence = self.evidence
        if evidence is None:
            return "unknown"
        try:
            return (evidence.out / "phase").read_text(encoding="utf-8").strip()
        except OSError:
            return "unknown"

    def monitor_loop(self) -> None:
        evidence = self.evidence
        if evidence is None:
            return
        tick = 0
        while not self.monitor_stop.is_set():
            phase = self._phase_name()
            state = self.proxy_dump()
            clients = parse.parse_clients(state)
            maximum = parse.parse_max_connections(state)
            if not maximum:
                code, saved = self.runtime.adb(
                    "shell",
                    "cat",
                    f"/sdcard/Android/data/{self.s.proxy_pkg}/files/state.txt",
                )
                if code == 0:
                    maximum = parse.parse_max_connections(saved.replace("\r", ""))
            evidence.append(
                "proxy-samples.csv",
                f"{int(time.time())},{phase},{clients},{maximum},"
                f"{parse.proxy_state_word(state)}",
            )
            if tick % 12 == 0:
                battery = self.battery_sample()
                if battery:
                    evidence.append(
                        "battery.csv",
                        f"{int(time.time())},{phase},{battery}",
                    )
            tick += 1
            if self.monitor_stop.wait(5):
                break

    def start_monitor(self) -> None:
        self.monitor_stop.clear()
        self.monitor = threading.Thread(target=self.monitor_loop, daemon=True)
        self.monitor.start()

    def stop_monitor(self) -> None:
        self.monitor_stop.set()
        if self.monitor is not None:
            self.monitor.join(timeout=10)
            self.monitor = None

    def phone_cpu_snapshot(self, path: Path) -> None:
        code, output = self.runtime.adb(
            "shell", f"dumpsys cpuinfo 2>/dev/null | grep -F '{self.s.proxy_pkg}'"
        )
        path.write_text(output + ("\n" if output else ""), encoding="utf-8")

    def ap_sample(self) -> bool:
        evidence = self.evidence
        if evidence is None:
            return False
        code, dump = self.runtime.both(
            [self.s.iw, "dev", self.s.ap_if, "station", "dump"]
        )
        if code != 0:
            return False
        station = parse.parse_station(dump)
        if station is None:
            return False
        evidence.append("ap-samples.csv", f"{int(time.time())},{station.fields()}")
        return True

    # -- shared and fallback ------------------------------------------
    def measure_shared(self) -> None:
        evidence = self.evidence
        assert evidence is not None
        if self.shared != 1:
            return
        self.detect_network()
        if (
            not self.hairpin_live()
            or self.ap_validated != "yes"
            or self.default_transport != "wifi-ap"
        ):
            evidence.unavailable(
                "shared_bottleneck",
                "needs #43/#44 (hairpin not live or the AP is not the phone's default)",
            )
            return
        if not self.runtime.have(self.s.curl):
            evidence.unavailable(
                "shared_bottleneck", "curl is not installed on the laptop"
            )
            return
        url = parse.parse_url(self.s.bytes_url)
        if url is None:
            evidence.unavailable(
                "shared_bottleneck",
                "PHONE_MEASURE_BYTES_URL is not a plain http:// URL",
            )
            return
        self.set_phase("shared")
        self.ap_sample()
        log("shared bottleneck: phone and laptop download 8 MB at the same time")

        result: list[tuple[str, str, str]] = [("0", "0", "0")]

        def phone_side() -> None:
            fetched = self.phone_fetch_bytes(url.host, url.port, url.path, 90)
            if fetched is None:
                return
            size, nanoseconds = fetched
            result[0] = (size, nanoseconds, parse.mbps_from_ns(size, nanoseconds))

        thread = threading.Thread(target=phone_side, daemon=True)
        thread.start()
        laptop = self.curl_request(self.s.bytes_url, "download")
        if laptop is None:
            code, elapsed, size, mbps = "000", "0", "0", "0"
        else:
            fields = laptop.split()
            code = fields[0] if fields else "000"
            elapsed = fields[1] if len(fields) > 1 else "0"
            size = fields[2] if len(fields) > 2 else "0"
            mbps = parse.mbps_from_seconds(size, elapsed)
        thread.join(timeout=200)
        phone_size, phone_ns, phone_mbps = result[0]
        evidence.append(
            "shared.csv",
            f"{self.phase},{phone_size},{phone_ns},{phone_mbps},"
            f"{code},{elapsed},{size},{mbps}",
        )
        if phone_size == self.s.bytes_expected:
            evidence.record("shared_phone_mbps", phone_mbps, "measured", "shared.csv")
        else:
            evidence.unavailable(
                "shared_phone_mbps",
                f"phone transfer was {phone_size}/{self.s.bytes_expected} bytes",
            )
        evidence.record("shared_laptop_mbps", mbps, "measured", "shared.csv")
        self.ap_sample()

    def restore_after_fallback(self) -> None:
        if not self.fallback_restore:
            return
        log("restoring phone-tun and its toggle timer")
        if self.fallback_timer_was:
            self.runtime.root_status(
                [self.s.systemctl, "start", self.s.toggle_timer], timeout=60
            )
        if self.fallback_tunnel_was:
            self.runtime.root_status(
                [self.s.systemctl, "start", "phone-tun.service"], timeout=60
            )
        self.fallback_restore = False

    def measure_fallback(self) -> None:
        evidence = self.evidence
        assert evidence is not None
        self.detect_network()
        if os.environ.get("PHONE_MEASURE_ALLOW_FALLBACK", "0") != "1":
            evidence.unavailable(
                "fallback_seconds",
                "pass PHONE_MEASURE_ALLOW_FALLBACK=1 as well: this stops the tunnel",
            )
            return
        if not self.fail_open_present():
            evidence.unavailable(
                "fallback_seconds", f"needs #46 (no {self.s.failopen_unit})"
            )
            return
        if (
            not self.hairpin_live()
            or self.ap_validated != "yes"
            or self.default_transport != "wifi-ap"
        ):
            evidence.unavailable(
                "fallback_seconds",
                "needs #43/#44 (hairpin not live or the AP is not the phone's default)",
            )
            return
        if not self.runtime.tunnel_active():
            evidence.unavailable(
                "fallback_seconds",
                "phone-tun is not active, so there is no fallback to measure",
            )
            return
        if (
            self.runtime.root_status(
                [self.s.systemctl, "is-active", "--quiet", "phone-tun.service"],
                timeout=30,
            )
            != 0
        ):
            evidence.unavailable(
                "fallback_seconds", "cannot stop phone-tun (run with sudo)"
            )
            return
        self.set_phase("fallback")
        self.fallback_restore = True
        self.fallback_tunnel_was = True
        self.fallback_timer_was = False
        timer_was = 0
        if (
            self.runtime.root_status(
                [self.s.systemctl, "is-active", "--quiet", self.s.toggle_timer],
                timeout=30,
            )
            == 0
        ):
            timer_was = 1
            self.fallback_timer_was = True
            self.runtime.root_status(
                [self.s.systemctl, "stop", self.s.toggle_timer], timeout=60
            )
        started = now_ms()
        if (
            self.runtime.root_status(
                [self.s.systemctl, "stop", "phone-tun.service"], timeout=60
            )
            != 0
        ):
            evidence.unavailable("fallback_seconds", "could not stop phone-tun")
            self.restore_after_fallback()
            return
        ok = False
        for _ in range(90):
            if self.phone_reachable():
                ok = True
                break
            time.sleep(1)
        finished = now_ms()
        self.detect_network()
        delta = finished - started if ok else -1
        evidence.append(
            "fallback.csv",
            f"{self.phase},{started},{finished},{delta},{self.ap_validated},"
            f"{self.default_transport},{timer_was}",
        )
        if ok:
            evidence.record(
                "fallback_seconds",
                parse.seconds_from_ms(delta),
                "measured",
                "fallback.csv",
            )
        else:
            evidence.unavailable("fallback_seconds", "no phone TCP :443 within 90 s")
        self.restore_after_fallback()

    def measure_bootstrap(self) -> None:
        evidence = self.evidence
        assert evidence is not None
        if not self.hairpin_live():
            evidence.unavailable(
                "bootstrap_seconds", "needs #43/#44 (hairpin not live)"
            )
            return
        self.set_phase("bootstrap")
        ap_epoch = ""
        if self.runtime.have(self.s.systemctl):
            timestamp = self.runtime.capture(
                [
                    self.s.systemctl,
                    "show",
                    "-p",
                    "ActiveEnterTimestamp",
                    "--value",
                    "phone-link-ap-dhcp.service",
                ],
                timeout=30,
            )
            if timestamp:
                value = self.runtime.capture(["date", "-d", timestamp, "+%s"])
                if value.isdigit():
                    ap_epoch = value
        started = int(time.time())
        failures = 0
        for _ in range(120):
            self.detect_network()
            if self.ap_validated == "yes":
                break
            if not self.phone_reachable():
                failures += 1
            time.sleep(1)
        finished = int(time.time())
        if self.ap_validated != "yes":
            evidence.unavailable("bootstrap_seconds", "AP not validated within 120 s")
            return
        temporary = self.temp_disabled
        age = -1
        source = "harness"
        if ap_epoch and finished >= int(ap_epoch):
            age = finished - int(ap_epoch)
            if age <= 300:
                source = "ap-up"
        evidence.append(
            "bootstrap.csv",
            f"{self.phase},{source},{finished - started},{age},{failures},"
            f"{temporary},{self.ap_first_validated_ms}",
        )
        if source == "ap-up":
            evidence.record(
                "bootstrap_seconds",
                str(age),
                "measured",
                "bootstrap.csv (AP up to validated)",
            )
        else:
            evidence.record(
                "bootstrap_seconds",
                str(finished - started),
                "measured",
                "bootstrap.csv (harness start to validated; start soon after reboot)",
            )
        evidence.record(
            "bootstrap_harness_probe_failures",
            str(failures),
            "measured",
            "bootstrap.csv (this harness's reachability checks)",
        )
        evidence.unavailable(
            "bootstrap_android_probe_failures",
            "Android does not expose its own validation probe count in dumpsys",
        )
        evidence.record(
            "bootstrap_temporary_disable",
            temporary,
            "measured",
            "bootstrap.csv",
        )

    # -- run -----------------------------------------------------------
    def set_phase(self, phase: str) -> None:
        self.phase = phase
        if self.evidence is not None:
            self.evidence.set_phase(phase)

    def cleanup(self) -> None:
        self.restore_after_fallback()
        self.stop_monitor()
        if self.evidence is not None:
            self.evidence.close()

    def measure(self) -> int:
        if not self.require_phone():
            die("no phone attached (see adb devices), or use --check/--dry-run")
        out = (
            Path(self.out)
            if self.out
            else (ROOT / "result-live" / f"hairpin-{self.started_at}")
        )
        self.evidence = Evidence(
            out,
            started_at=self.started_at,
            started_iso=self.started_iso,
            phase=self.phase,
            host=socket.gethostname(),
            serial=self.runtime.serial,
            ap_if=self.s.ap_if,
            proxy_host=self.s.proxy_host,
            proxy_port=self.s.proxy_port,
            proxy_pkg=self.s.proxy_pkg,
        )
        self.evidence.prepare()
        previous = _trap_termination()
        try:
            self.set_phase("setup")
            self.detect_network()
            if self.mode == "auto":
                self.mode = "after" if self.hairpin_live() else "before"
            self.set_phase(self.mode)
            self.evidence.append_meta(f"phase={self.mode}\nmode={self.mode}\n")
            if self.mode == "after" and not self.hairpin_live():
                self.evidence.unavailable(
                    "hairpin",
                    "needs #43/#44 (no scoped forward/NAT; set "
                    "PHONE_HAIRPIN_ACTIVE=1 only if the rules really are)",
                )
                self.evidence.write_summary()
                log(
                    "nothing hairpin-shaped was measured; falling back to "
                    "the before run is safe"
                )
                return 2
            if (
                self.mode == "after"
                and not self.bootstrap
                and (self.ap_validated != "yes" or self.default_transport != "wifi-ap")
            ):
                self.evidence.unavailable(
                    "hairpin",
                    "needs #43/#44 (the AP is not validated and the phone's "
                    "default; use --bootstrap only for the boot measurement)",
                )
                self.evidence.write_summary()
                log(
                    "nothing hairpin-shaped was measured; falling back to "
                    "the before run is safe"
                )
                return 2
            if self.mode == "before":
                if self.fallback or self.bootstrap:
                    die(
                        "--fallback and --bootstrap measure the hairpin; "
                        "use --mode after"
                    )
                if self.ap_validated == "yes":
                    log(
                        "warning: the AP is validated in a before run; the "
                        "phone path is labelled by its default network"
                    )

            self.set_phase(self.mode)
            self.phone_cpu_snapshot(out / "phone-cpu-before.txt")
            self.monitor_started = int(time.time())
            self.start_monitor()

            if self.bootstrap:
                self.measure_bootstrap()
                self.detect_network()

            if self.mode == "after":
                if self.ap_validated == "yes" and self.default_transport == "wifi-ap":
                    phone_path = "hairpin"
                else:
                    phone_path = ""
            elif self.default_transport == "cellular":
                phone_path = "direct-cellular"
            else:
                phone_path = f"direct-{self.default_transport}"
            if phone_path:
                self.evidence.record(
                    "phone_path", phone_path, "measured", "phone-state.csv"
                )
                self.measure_phone(phone_path, self.s.https_host, self.s.phone_samples)
            else:
                self.evidence.unavailable(
                    "phone_hairpin",
                    "AP not validated/default after bootstrap; "
                    "phone numbers were not taken",
                )
            self.ap_sample()
            self.measure_laptop_soak()
            self.ap_sample()
            self.measure_shared()
            if self.fallback:
                self.measure_fallback()

            if self.s.battery_minutes > 0:
                deadline = self.monitor_started + self.s.battery_minutes * 60
                while int(time.time()) < deadline:
                    time.sleep(min(10, deadline - int(time.time())))

            self.set_phase("done")
            self.stop_monitor()
            self.ap_sample()
            self.detect_network()
            self.phone_cpu_snapshot(out / "phone-cpu-after.txt")
            self.evidence.write_summary()
            log(f"done: {out}")
            return 0
        finally:
            self.cleanup()
            _restore_termination(previous)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    driver = Hairpin(Settings.load())
    driver.parse_args(args)

    if driver.self_testing:
        return driver.self_test()
    if driver.compare_before:
        try:
            print(
                compare_table(Path(driver.compare_before), Path(driver.compare_after))
            )
        except OSError as exc:
            path = Path(exc.args[0]) if exc.args else Path(".")
            die(f"no results.csv in {path.parent}")
        return 0
    if driver.dry_run:
        driver.dry_run_plan()
        return 0
    if driver.check:
        driver.check_prereqs()
        return 0
    if not driver.run:
        print(USAGE, end="", file=sys.stderr)
        return 2
    return driver.measure()


if __name__ == "__main__":
    raise SystemExit(main())
