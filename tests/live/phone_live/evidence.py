"""The evidence directory: its CSV files, its summary and the compare table.

The file names, the headers and the markdown are the contract the runbook and
the before/after table use, so they are reproduced here rather than redesigned.
A number that was not measured is written as ``UNAVAILABLE`` with the issue that
owns it; nothing here substitutes a plausible value.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

# The files `prepare_out` created, in the order the bash did.
CSV_HEADERS: tuple[tuple[str, str], ...] = (
    ("results.csv", "metric,value,state,evidence\n"),
    ("phone-latency.csv", ""),
    ("phone-download.csv", ""),
    (
        "phone-state.csv",
        (
            "epoch,phase,ap_validated,default_transport,temp_disabled,ap_netid,"
            "default_netid,ap_created_ms,ap_first_validated_ms\n"
        ),
    ),
    ("laptop-soak-seq.csv", "phase,via,url,i,code,time\n"),
    ("laptop-soak-par.csv", "phase,via,url,i,code,time\n"),
    ("laptop-download.csv", "phase,via,url,i,code,time,bytes,expected\n"),
    ("proxy-samples.csv", "epoch,phase,clients,max_connections,state\n"),
    ("battery.csv", "epoch,phase,level,status,usb,ac,wireless,temp,voltage\n"),
    (
        "ap-samples.csv",
        (
            "epoch,tx_bytes,rx_bytes,tx_packets,tx_retries,tx_failed,signal,"
            "tx_bitrate,rx_bitrate,connected_s\n"
        ),
    ),
    (
        "shared.csv",
        (
            "phase,phone_bytes,phone_ns,phone_mbps,laptop_code,laptop_time,"
            "laptop_bytes,laptop_mbps\n"
        ),
    ),
    (
        "fallback.csv",
        (
            "phase,start_ms,end_ms,delta_ms,ap_validated_after,default_after,"
            "timer_was_active\n"
        ),
    ),
    (
        "bootstrap.csv",
        (
            "phase,source,seconds,ap_up_age_s,failed_probes,temp_disabled,"
            "ap_first_validated_ms\n"
        ),
    ),
)


class Evidence:
    """One run's directory, created only after the phone is known to be there."""

    def __init__(
        self,
        out: Path,
        *,
        started_at: str,
        started_iso: str,
        phase: str,
        host: str,
        serial: str,
        ap_if: str,
        proxy_host: str,
        proxy_port: str,
        proxy_pkg: str,
        mode: str = "",
    ) -> None:
        self.out = out
        self.started_at = started_at
        self.started_iso = started_iso
        self.phase = phase
        self.mode = mode
        self.host = host
        self.serial = serial
        self.ap_if = ap_if
        self.proxy_host = proxy_host
        self.proxy_port = proxy_port
        self.proxy_pkg = proxy_pkg
        self.work = Path(tempfile.mkdtemp(prefix="hairpin-measure."))

    def prepare(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        for name, header in CSV_HEADERS:
            (self.out / name).write_text(header, encoding="utf-8")
        self.set_phase(self.phase)
        self.write_meta(
            "\n".join(
                (
                    f"started={self.started_iso}",
                    f"phase={self.phase}",
                    f"host={self.host}",
                    f"serial={self.serial}",
                    f"ap_if={self.ap_if}",
                    f"proxy_host={self.proxy_host}",
                    f"proxy_port={self.proxy_port}",
                    f"proxy_pkg={self.proxy_pkg}",
                    "",
                )
            )
        )

    def write_meta(self, text: str) -> None:
        (self.out / "meta.env").write_text(text, encoding="utf-8")

    def append_meta(self, text: str) -> None:
        with (self.out / "meta.env").open("a", encoding="utf-8") as handle:
            handle.write(text)

    def close(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    def append(self, name: str, row: str) -> None:
        with (self.out / name).open("a", encoding="utf-8") as handle:
            handle.write(row + "\n")

    def record(self, metric: str, value: str, state: str, evidence: str) -> None:
        self.append("results.csv", f"{metric},{value},{state},{evidence}")

    def unavailable(self, metric: str, reason: str) -> None:
        self.record(metric, "n/a", f"UNAVAILABLE ({reason})", "-")
        print(f"UNAVAILABLE {metric}: {reason}", file=sys.stderr)

    def set_phase(self, phase: str) -> None:
        self.phase = phase
        (self.out / "phase").write_text(phase + "\n", encoding="utf-8")

    def set_mode(self, mode: str) -> None:
        """The resolved run mode: the summary's title, not the transient phase."""
        self.mode = mode

    # -- reading back --------------------------------------------------
    def lines(self, name: str) -> list[str]:
        try:
            return (self.out / name).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []

    def data(self, name: str) -> list[str]:
        lines = self.lines(name)
        return lines[1:] if lines else []

    def has_rows(self, name: str) -> bool:
        return len(self.lines(name)) > 1

    def value(self, metric: str) -> str:
        for line in self.data("results.csv"):
            fields = line.split(",")
            if fields and fields[0] == metric:
                return fields[1] if len(fields) > 1 else ""
        return ""

    def state(self, metric: str) -> str:
        for line in self.data("results.csv"):
            fields = line.split(",")
            if fields and fields[0] == metric:
                return fields[2] if len(fields) > 2 else ""
        return ""

    def _battery_summary(self) -> str:
        rows = self.lines("battery.csv")
        data = rows[1:] if rows else []
        first = data[0].split(",")[2] if data and len(data[0].split(",")) > 2 else ""
        last_fields = rows[-1].split(",") if rows else []
        last = last_fields[2] if len(last_fields) > 2 else ""
        if first and last:
            return f"{first}->{last}"
        return "n/a"

    def write_summary(self) -> None:
        peak = "unknown"
        maximum = "unknown"
        headroom = "unknown"
        charging = "unknown"
        if self.has_rows("proxy-samples.csv"):
            clients = [
                int(fields[2])
                for line in self.data("proxy-samples.csv")
                if len(fields := line.split(",")) > 2 and fields[2] != ""
            ]
            peak = str(max(clients)) if clients else "0"
            maximum = ""
            for line in self.data("proxy-samples.csv"):
                fields = line.split(",")
                if len(fields) > 3 and fields[3] != "":
                    maximum = fields[3]
                    break
            if maximum and maximum.isdigit() and int(maximum) > 0:
                headroom = str(int(maximum) - int(peak))
            self.record("proxy_peak_clients", peak, "measured", "proxy-samples.csv")
            self.record(
                "proxy_max_connections",
                maximum or "unknown",
                "measured",
                "proxy-samples.csv",
            )
            self.record(
                "proxy_connection_headroom",
                headroom,
                "measured",
                "proxy-samples.csv",
            )
            for phase in ("phone", "laptop", "shared"):
                rows = [
                    line
                    for line in self.data("proxy-samples.csv")
                    if len(line.split(",")) > 2 and line.split(",")[1] == phase
                ]
                if not rows:
                    continue
                values = [
                    int(line.split(",")[2]) for line in rows if line.split(",")[2] != ""
                ]
                self.record(
                    f"proxy_peak_clients_{phase}",
                    str(max(values)) if values else "0",
                    "measured",
                    f"proxy-samples.csv ({phase} phase)",
                )
        else:
            self.unavailable(
                "proxy_peak_clients",
                "no proxy samples (the run stopped before monitoring)",
            )

        if self.has_rows("battery.csv"):
            powered = any(
                len(fields := line.split(",")) > 6 and ("yes" in fields[4:7])
                for line in self.data("battery.csv")
            )
            charging = "yes" if powered else "no"
            self.record(
                "battery_level",
                self._battery_summary(),
                f"measured (charging={charging})",
                "battery.csv",
            )
        else:
            self.unavailable(
                "battery_level",
                "no battery samples (the run stopped before monitoring)",
            )

        if self.has_rows("ap-samples.csv"):
            station_rows = [line.split(",") for line in self.data("ap-samples.csv")]
            first = station_rows[0]
            last = station_rows[-1]
            base_packets = int(first[3] or 0) if len(first) > 3 else 0
            base_retries = int(first[4] or 0) if len(first) > 4 else 0
            base_failed = int(first[5] or 0) if len(first) > 5 else 0
            last_packets = int(last[3] or 0) if len(last) > 3 else 0
            last_retries = int(last[4] or 0) if len(last) > 4 else 0
            last_failed = int(last[5] or 0) if len(last) > 5 else 0
            retry_pct = (
                ((last_retries - base_retries) / base_packets) * 100
                if base_packets > 0
                else 0.0
            )
            self.record(
                "ap_tx_packets_delta",
                str(last_packets - base_packets),
                "measured",
                "ap-samples.csv",
            )
            self.record(
                "ap_tx_retries_delta",
                str(last_retries - base_retries),
                "measured",
                "ap-samples.csv",
            )
            self.record(
                "ap_tx_retry_pct", f"{retry_pct:.2f}", "measured", "ap-samples.csv"
            )
            self.record(
                "ap_tx_failed_delta",
                str(last_failed - base_failed),
                "measured",
                "ap-samples.csv",
            )
        else:
            self.unavailable(
                "ap_tx_retries_delta",
                "no AP station samples (phone not associated during the run)",
            )

        rows = []
        unavailable = []
        for line in self.data("results.csv"):
            fields = line.split(",")
            metric = fields[0] if fields else ""
            value = fields[1] if len(fields) > 1 else ""
            state = fields[2] if len(fields) > 2 else ""
            rows.append(f"| {metric} | {value} | {state} |")
            if state.startswith("UNAVAILABLE"):
                unavailable.append(f"- **{metric}** — {state}")

        summary = [
            f"# Hairpin measurement — {self.mode or self.phase}",
            "",
            f"Started {self.started_iso}. Evidence: `{self.out}`.",
            "",
            "| measurement | value | state |",
            "|---|---|---|",
            *rows,
            "",
            "## Proxy and battery",
            "",
            "| measurement | value | note |",
            "|---|---|---|",
            f"| peak proxy clients | {peak} | sampled every 5 s |",
            f"| max_connections | {maximum or 'unknown'} | from the app state |",
            f"| connection headroom | {headroom} | max_connections minus peak |",
            f"| battery level | {self._battery_summary()} | percent |",
            (
                "| charging during run | "
                f"{charging} | a level delta is not a battery number while charging |"
            ),
            "",
            "## AP telemetry",
            "",
            "```",
            *self.lines("ap-samples.csv"),
            "```",
            "",
            "## Unavailable until the feature lands",
            "",
            *(unavailable or ["_None._"]),
            "",
            "## Reproduce",
            "",
            "```sh",
            "tests/live/hairpin-measure.sh --compare BEFORE_DIR AFTER_DIR",
            "```",
            "",
        ]
        (self.out / "summary.md").write_text("\n".join(summary), encoding="utf-8")
        print(f"\nsummary: {self.out / 'summary.md'}", file=sys.stderr)


def compare(before: Path, after: Path) -> str:
    """The before/after markdown table, first-seen metric order preserved."""
    before_lines = _data_lines(before)
    after_lines = _data_lines(after)
    keys: list[str] = []
    for line in before_lines + after_lines:
        key = line.split(",")[0]
        if key not in keys:
            keys.append(key)

    def lookup(lines: list[str], key: str, index: int) -> str:
        for line in lines:
            fields = line.split(",")
            if fields and fields[0] == key:
                return fields[index] if len(fields) > index else ""
        return ""

    rows = [
        "| measurement | before | after |",
        "|---|---|---|",
    ]
    for key in keys:
        before_value = lookup(before_lines, key, 1)
        after_value = lookup(after_lines, key, 1)
        before_state = lookup(before_lines, key, 2)
        after_state = lookup(after_lines, key, 2)
        if not before_value:
            before_value = "—"
        if not after_value:
            after_value = "—"
        if before_state.startswith("UNAVAILABLE"):
            before_value = before_state
        if after_state.startswith("UNAVAILABLE"):
            after_value = after_state
        rows.append(f"| {key} | {before_value} | {after_value} |")
    return "\n".join(rows)


def _data_lines(directory: Path) -> list[str]:
    path = directory / "results.csv"
    if not os.access(path, os.R_OK):
        raise FileNotFoundError(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    return lines[1:] if lines else []


__all__ = ["Evidence", "compare"]
