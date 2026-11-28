"""The pure parts of the live measurement: parsers and one statistic.

Every function here is the Python spelling of a seam the bash harness had, so
the hermetic suite in ``tests/python`` can assert the same values without a
phone, root or network.  Nothing runs a command.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Stats:
    """The five numbers ``stats`` printed, and the one line it wrote."""

    n: int
    minimum: float
    median: float
    p95: float
    maximum: float
    mean: float

    def line(self) -> str:
        if self.n == 0:
            return "n=0"
        return (
            f"n={self.n} min={self.minimum:.3f} median={self.median:.3f} "
            f"p95={self.p95:.3f} max={self.maximum:.3f} mean={self.mean:.3f}"
        )


def stats(values: Sequence[float]) -> Stats:
    """Sort the sample and report n/min/median/p95/max/mean like the awk did."""
    ordered = sorted(float(value) for value in values)
    n = len(ordered)
    if n == 0:
        return Stats(0, 0.0, 0.0, 0.0, 0.0, 0.0)
    index = int((n * 95 + 99) / 100)
    index = max(1, min(index, n))
    if n % 2:
        median = ordered[(n + 1) // 2 - 1]
    else:
        median = (ordered[n // 2 - 1] + ordered[n // 2]) / 2
    return Stats(
        n=n,
        minimum=ordered[0],
        median=median,
        p95=ordered[index - 1],
        maximum=ordered[-1],
        mean=sum(ordered) / n,
    )


def mbps_from_ns(size: str | int, nanoseconds: str | int) -> str:
    """Bytes and the phone's own nanosecond delta -> Mbit/s, in one place."""
    body = int(size or 0)
    elapsed = int(nanoseconds or 0)
    if elapsed > 0:
        return f"{(body * 8 * 1000) / elapsed:.2f}"
    return "0"


def mbps_from_seconds(size: str | int, seconds: str | float) -> str:
    """Bytes and curl's ``time_total`` -> Mbit/s, the laptop's formula."""
    body = float(size or 0)
    elapsed = float(seconds or 0)
    if elapsed > 0:
        return f"{(body * 8) / elapsed / 1_000_000:.2f}"
    return "0"


def seconds_from_ms(milliseconds: int) -> str:
    return f"{milliseconds / 1000:.1f}"


def parse_clients(text: str) -> int:
    """Sum every ``N clients`` a running listener line carries.

    The app prints one line per listener, and the ceiling is shared, so the
    total is what matters.  Only lines with ``running`` count, exactly as the
    awk selector did.
    """
    total = 0
    for line in text.splitlines():
        if "running" not in line:
            continue
        match = re.search(r"[0-9]+ clients?", line)
        if match is not None:
            total += int(match.group(0).split()[0])
    return total


def parse_max_connections(text: str) -> str:
    """The first ``max_connections`` value, indentation stripped."""
    for line in text.splitlines():
        match = re.match(r"^[ \t]*max_connections[ \t]*(.*)$", line)
        if match is not None:
            return match.group(1)
    return ""


def parse_ping_times(text: str) -> list[str]:
    """Every ``time=… ms`` from a ping report, in order."""
    times: list[str] = []
    for line in text.splitlines():
        match = re.search(r".*time=([0-9.][0-9.]*) ms.*", line)
        if match is not None:
            times.append(match.group(1))
    return times


@dataclass(frozen=True)
class Url:
    host: str
    port: int
    path: str


_UNSAFE_PATH = set("'\"$`\\; ")


def parse_url(url: str) -> Url | None:
    """Parse the plain ``http://`` URL the phone's ``nc`` can fetch.

    A userinfo, whitespace, a query that survives into the path with a shell
    metacharacter, a non-numeric port or an IPv6 literal is refused: the phone
    side is one shell string, so a URL that cannot be made plain is not usable.
    This is the guard the old harness had, not a general URL parser.
    """
    if not url.startswith("http://"):
        return None
    rest = url[len("http://") :]
    if re.search(r"\s", rest) or "@" in rest:
        return None
    hostport, separator, remainder = rest.partition("/")
    path = "/" + remainder if separator else "/"
    hostport = hostport.split("?", 1)[0]
    if ":" in hostport:
        host, _, port_text = hostport.rpartition(":")
    else:
        host, port_text = hostport, "80"
    if not host or re.fullmatch(r"[A-Za-z0-9.-]+", host) is None:
        return None
    if re.fullmatch(r"[0-9]+", port_text) is None:
        return None
    port = int(port_text)
    if not 1 <= port <= 65535:
        return None
    if any(character in _UNSAFE_PATH for character in path):
        return None
    return Url(host=host, port=port, path=path)


def rules_have_forward(rules: str) -> bool:
    """A scoped client accept in the AP table is the forwarding feature."""
    return re.search(r"ip saddr [0-9.]+ accept", rules) is not None


def rules_have_hairpin_nat(rules: str) -> bool:
    """A ``masquerade`` inside ``table ip phone_link_hairpin``."""
    seen_table = False
    for line in rules.splitlines():
        if "table ip phone_link_hairpin" in line:
            seen_table = True
        if seen_table and "masquerade" in line:
            return True
    return False


def proxy_state_word(text: str) -> str:
    if "listening on" in text:
        return "listening"
    if "waiting" in text:
        return "waiting"
    if "paused" in text:
        return "paused"
    return "stopped"


@dataclass(frozen=True)
class Connectivity:
    """The phone's AP/default-network facts, read from one dumpsys."""

    ap_validated: str
    default_transport: str
    ap_netid: str
    default_netid: str
    ap_created_ms: str
    ap_first_validated_ms: str


def parse_connectivity(dump: str, ssid: str) -> Connectivity:
    """The AP's network record and the default network's transport.

    A phone that did not answer leaves every field empty and the AP
    ``unknown``; the caller turns that into UNAVAILABLE rather than a number.
    """
    default_netid = ""
    for line in dump.splitlines():
        match = re.match(r"^Active default network: ([0-9][0-9]*).*", line)
        if match is not None:
            default_netid = match.group(1)
            break

    ap_validated = "no"
    ap_netid = ""
    created = ""
    first_validated = ""
    ap_line = ""
    for line in dump.splitlines():
        if "InterfaceName: wlan0" in line and f'SSID: "{ssid}"' in line:
            ap_line = line
            break
    if ap_line:
        match = re.search(r"network\{([0-9][0-9]*)\}", ap_line)
        if match is not None:
            ap_netid = match.group(1)
        match = re.search(r" created ([0-9][0-9]*) firstValidated", ap_line)
        if match is not None:
            created = match.group(1)
        match = re.search(r" firstValidated ([0-9][0-9]*)", ap_line)
        if match is not None:
            first_validated = match.group(1)
        match = re.search(r"nc\{[^}]*\}", ap_line)
        ap_validated = (
            "yes" if match is not None and "VALIDATED" in match.group(0) else "no"
        )

    default_transport = "unknown"
    if default_netid:
        if default_netid == ap_netid:
            default_transport = "wifi-ap"
        else:
            default_line = ""
            needle = f"network{{{default_netid}}}"
            for line in dump.splitlines():
                if needle in line:
                    default_line = line
                    break
            if "Transports: CELLULAR" in default_line:
                default_transport = "cellular"
            elif "Transports: USB" in default_line:
                default_transport = "usb"
            elif "Transports: WIFI" in default_line:
                default_transport = "wifi-other"
            elif "Transports: ETHERNET" in default_line:
                default_transport = "ethernet"

    return Connectivity(
        ap_validated=ap_validated,
        default_transport=default_transport,
        ap_netid=ap_netid,
        default_netid=default_netid,
        ap_created_ms=created,
        ap_first_validated_ms=first_validated,
    )


def wifi_temporarily_disabled(dump: str) -> bool:
    return "TEMPORARY_DISABLED" in dump or "NO_INTERNET" in dump


@dataclass(frozen=True)
class Battery:
    level: str
    status: str
    usb: str
    ac: str
    wireless: str
    temperature: str
    voltage: str

    def fields(self) -> str:
        return (
            f"{self.level},{self.status},{self.usb},{self.ac},"
            f"{self.wireless},{self.temperature},{self.voltage}"
        )


def _first_field(dump: str, key: str) -> str:
    pattern = re.compile(r"^ *" + re.escape(key) + r": (.*)$")
    for line in dump.splitlines():
        match = pattern.match(line)
        if match is not None:
            return match.group(1)
    return ""


def parse_battery(dump: str) -> Battery:
    def powered(label: str) -> str:
        return "yes" if f"{label} powered: true" in dump else "no"

    return Battery(
        level=_first_field(dump, "level"),
        status=_first_field(dump, "status"),
        usb=powered("USB"),
        ac=powered("AC"),
        wireless=powered("Wireless"),
        temperature=_first_field(dump, "temperature"),
        voltage=_first_field(dump, "voltage"),
    )


@dataclass(frozen=True)
class Station:
    tx_bytes: str
    rx_bytes: str
    tx_packets: str
    tx_retries: str
    tx_failed: str
    signal: str
    tx_bitrate: str
    rx_bitrate: str
    connected_s: str

    def fields(self) -> str:
        return ",".join(
            (
                self.tx_bytes,
                self.rx_bytes,
                self.tx_packets,
                self.tx_retries,
                self.tx_failed,
                self.signal,
                self.tx_bitrate,
                self.rx_bitrate,
                self.connected_s,
            )
        )


def _station_value(dump: str, key: str) -> str:
    pattern = re.compile(r"^[ \t]*" + re.escape(key) + r":[ \t]*(.*)$")
    for line in dump.splitlines():
        match = pattern.match(line)
        if match is not None:
            return match.group(1).split(" ", 1)[0]
    return ""


def parse_station(dump: str) -> Station | None:
    """One ``iw station dump`` row, or None when no station is associated."""
    if not any(line.startswith("Station") for line in dump.splitlines()):
        return None
    return Station(
        tx_bytes=_station_value(dump, "tx bytes"),
        rx_bytes=_station_value(dump, "rx bytes"),
        tx_packets=_station_value(dump, "tx packets"),
        tx_retries=_station_value(dump, "tx retries"),
        tx_failed=_station_value(dump, "tx failed"),
        signal=_station_value(dump, "signal"),
        tx_bitrate=_station_value(dump, "tx bitrate"),
        rx_bitrate=_station_value(dump, "rx bitrate"),
        connected_s=_station_value(dump, "connected time"),
    )
