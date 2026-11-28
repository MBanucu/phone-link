"""Settings for the live harness, with the same names and defaults as before.

``tests/live/lib/phone-net.sh`` used to be sourced by both drivers.  It read
``/etc/phone-link/env`` first (the NixOS module's non-secret values), then let
the environment win, then fell back to the same built-in defaults.  This module
does that through :mod:`phone_link.config`, so the live harness and the commands
share one reader and a deployed non-default ``phoneLink`` configuration reaches
both.

The measurement's own knobs are ``PHONE_MEASURE_*`` and never come from the
module file: they are choices about one run, not part of the deployment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from phone_link import config

# tests/live/phone_live/settings.py -> the checkout (or the store copy).
ROOT = Path(__file__).resolve().parents[3]


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def _int_env(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return int(value)


def _port(config_values: dict[str, str]) -> str:
    """The port the laptop uses: environment, then /run, then the module default.

    ``phone-net.sh`` let ``PHONE_PROXY_PORT`` (from the environment or the module
    file) win, otherwise read the port ``phone-proxy-switch`` wrote, and fell
    back to 1080 when neither was a number.  ``phone_link.settings.active_port``
    is the same order; this keeps it visible here because the harness reports the
    value in the dry-run plan and in ``meta.env``.
    """
    explicit = os.environ.get("PHONE_PROXY_PORT") or config_values.get(
        "PHONE_PROXY_PORT", ""
    )
    if explicit.isdigit() and 1 <= int(explicit) <= 65535:
        return explicit
    runtime = os.environ.get("PHONE_RUNTIME_PORT_FILE") or config_values.get(
        "PHONE_RUNTIME_PORT_FILE", "/run/phone-link/proxy-port"
    )
    try:
        with open(runtime, encoding="utf-8") as handle:
            value = handle.read().strip()
    except OSError:
        return "1080"
    if value.isdigit() and 1 <= int(value) <= 65535:
        return value
    return "1080"


@dataclass(frozen=True)
class Settings:
    """One run's inputs: the deployment, the phone and the measurement knobs."""

    root: Path
    bin_dir: Path
    adb: str
    curl: str
    iw: str
    nft: str
    systemctl: str
    sudo: str
    timeout: str
    https_host: str
    https_port: int
    bytes_url: str
    bytes_expected: str
    soak_url: str
    seq: int
    par: int
    par_workers: int
    laptop_downloads: int
    phone_samples: int
    phone_downloads: int
    battery_minutes: int
    via: str
    failopen_unit: str
    toggle_timer: str
    ap_if: str
    tun_if: str
    serial: str
    ap_ip: str
    ap_ssid: str
    ap_con: str
    ap_subnet: str
    proxy_host: str
    proxy_port: str
    proxy_user: str
    proxy_pkg: str
    secrets: str
    apk_cache: str

    @classmethod
    def load(cls) -> Settings:
        configured = config.values()
        ap_ip = config.get("PHONE_AP_IP", "192.168.77.232", config=configured)
        return cls(
            root=ROOT,
            bin_dir=ROOT / "bin",
            adb=_env("PHONE_MEASURE_ADB", "adb"),
            curl=_env("PHONE_MEASURE_CURL", "curl"),
            iw=_env("PHONE_MEASURE_IW", "iw"),
            nft=config.get(
                "PHONE_NFT",
                _env("PHONE_MEASURE_NFT", "nft"),
                config=configured,
            ),
            systemctl=_env("PHONE_MEASURE_SYSTEMCTL", "systemctl"),
            sudo=_env("PHONE_MEASURE_SUDO", "sudo"),
            timeout=_env("PHONE_MEASURE_TIMEOUT", "timeout"),
            https_host=_env("PHONE_MEASURE_HTTPS_HOST", "speed.cloudflare.com"),
            https_port=_int_env("PHONE_MEASURE_HTTPS_PORT", 443),
            bytes_url=_env(
                "PHONE_MEASURE_BYTES_URL",
                "http://speed.cloudflare.com/__down?bytes=8388608",
            ),
            bytes_expected=_env("PHONE_MEASURE_BYTES", "8388608"),
            soak_url=_env("PHONE_MEASURE_SOAK_URL", "https://example.com/"),
            seq=_int_env("PHONE_MEASURE_SEQ", 500),
            par=_int_env("PHONE_MEASURE_PAR", 200),
            par_workers=_int_env("PHONE_MEASURE_PAR_WORKERS", 40),
            laptop_downloads=_int_env("PHONE_MEASURE_LAPTOP_DOWNLOADS", 5),
            phone_samples=_int_env("PHONE_MEASURE_PHONE_SAMPLES", 10),
            phone_downloads=_int_env("PHONE_MEASURE_PHONE_DOWNLOADS", 3),
            battery_minutes=_int_env("PHONE_MEASURE_BATTERY_MINUTES", 30),
            via=_env("PHONE_MEASURE_VIA", "tunnel"),
            failopen_unit=_env(
                "PHONE_MEASURE_FAILOPEN_UNIT", "phone-link-ap-failopen.service"
            ),
            toggle_timer=_env("PHONE_MEASURE_TOGGLE_TIMER", "phone-tun-toggle.timer"),
            ap_if=config.get("PHONE_AP_IF", "wlp110s0", config=configured),
            tun_if=_env("PHONE_MEASURE_TUN_IF", "phone-tun"),
            serial=os.environ.get("PHONE_SERIAL", ""),
            ap_ip=ap_ip,
            ap_ssid=config.get("PHONE_AP_SSID", "PhoneLink", config=configured),
            ap_con=config.get("PHONE_AP_CON", "phonelink", config=configured),
            ap_subnet=config.get(
                "PHONE_AP_SUBNET", "192.168.77.0/24", config=configured
            ),
            proxy_host=config.get("PHONE_PROXY_HOST", ap_ip, config=configured),
            proxy_port=_port(configured),
            proxy_user=config.get("PHONE_PROXY_USER", "proxy", config=configured),
            proxy_pkg=config.get(
                "PHONE_PROXY_PKG", "org.phonelink.proxy", config=configured
            ),
            secrets=config.get(
                "PHONE_SECRETS",
                "/etc/nixos/phone-socks-secrets",
                config=configured,
            ),
            apk_cache=config.get(
                "PHONE_APK_CACHE", "/var/cache/phone-link", config=configured
            ),
        )
