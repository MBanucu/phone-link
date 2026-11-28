"""The shared fixtures, in one place.

``install`` puts the fake commands and the secrets file in the sandbox;
``fresh_state`` writes the two transports, the AP, the app and the flake the
way a healthy host has them, exactly as the doctor's shell suite did.  A case
then changes the one file it is about.

The adb, Wi-Fi and proxy fixtures below are the same idea for the suites
ported from shell: each one installs only the stubs its command reads and
writes the state file that command asks first, so no suite defines a second
sandbox or another answer for ``adb``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .harness import BASH, ROOT, Case, Run, Sandbox
from .stubs import ANSWERS, PROXY_STUBS

FIXTURES = ROOT / "tests" / "fixtures"

DEVICES = (
    "List of devices attached\nXPLO2EEA0001541\tdevice\n192.168.77.232:5555\tdevice\n"
)
DEVICES_ONE = "List of devices attached\nXPLO2EEA0001541\tdevice\n"
PINNED = "192.168.77.232:5555\n10.244.108.165:5555\n"
WIFI_STATUS_NOT_CONNECTED = "Wifi is enabled\nWifi is not connected\n"
WIFI_STATUS_CONNECTED = (
    'Wifi is enabled\nWifi is connected to "PhoneLink", frequency: 5180\n'
)
NETWORKS_SAVED = (
    "Network Id      SSID                         Security type\n"
    "0            FRITZ!Box 7530 XJ                wpa2-psk\n"
    "0            FRITZ!Box 7530 XJ                wpa3-sae^\n"
    "4            PhoneLink                        wpa2-psk\n"
    "4            PhoneLink                        wpa3-sae^\n"
)
NETWORKS_AFTER_FORGET = (
    "Network Id      SSID                         Security type\n"
    "0            FRITZ!Box 7530 XJ                wpa2-psk\n"
    "0            FRITZ!Box 7530 XJ                wpa3-sae^\n"
)
IPS = (
    "2: wlan0    inet 192.168.77.232/24 brd 192.168.77.255 scope global wlan0\n"
    "3: rndis0    inet 10.9.9.9/24 brd 10.9.9.255 scope global rndis0\n"
)
RNDIS = "3: rndis0    inet 10.9.9.9/24 brd 10.9.9.255 scope global rndis0\n"
NFT_DROP = (
    "table inet phone_link_ap {\n"
    "\tchain forward {\n"
    '\t\tiifname "wlp110s0" drop\n'
    "\t}\n"
    "}\n"
)
DUMPSYS = (
    "    versionCode=1 minSdk=26 targetSdk=34\n"
    "    versionName=0.1.0\n"
    "    flags=[ HAS_CODE ]\n"
    "    privateFlags=[ PARTIALLY_DIRECT_BOOT_AWARE ]\n"
    "    android.permission.ACCESS_FINE_LOCATION: granted=true\n"
    "    android.permission.ACCESS_COARSE_LOCATION: granted=true\n"
    "    android.permission.ACCESS_BACKGROUND_LOCATION: granted=true\n"
    "    android.permission.POST_NOTIFICATIONS: granted=true\n"
    "    android.permission.RECEIVE_BOOT_COMPLETED: granted=true\n"
    "Receiver Resolver Table:\n"
    "  Non-Data Actions:\n"
    "      android.intent.action.LOCKED_BOOT_COMPLETED:\n"
    "        38b0d9 org.phonelink.proxy/.BootReceiver filter edb9a9e\n"
)
SERVICE_DUMP = "      running     port 1080 · 0 clients\n      auto-start  true\n"
APP_STATE = (
    "auto_start true\n"
    "adb_wifi true\n"
    "port 1080\n"
    "ssid PhoneLink\n"
    "any_network false\n"
    "in_use \n"
    "oem_autostart unreadable\n"
)


def install_answers(sandbox: Sandbox, *names: str) -> None:
    """Install NAME's logging stub and its shared answer."""
    for name in names:
        sandbox.stub(name)
        sandbox.answer(name, ANSWERS[name])


def install(sandbox: Sandbox) -> None:
    """The stubs every doctor case runs against, and the secrets file."""
    install_answers(sandbox, *ANSWERS)
    sandbox.secrets(
        "PHONE_SOCKS_PASS=pass\nPHONE_PIN=1234\nPHONE_AP_PASS=pass\n",
    )


def flake_lock(sandbox: Sandbox, ref: str, rev: str) -> None:
    """Write the installed lock, tracking REF at REV (a GitHub input)."""
    if ref:
        original = (
            '"original": {"owner": "MBanucu", "repo": "phone-link", '
            f'"type": "github", "ref": "{ref}"}},'
        )
    else:
        original = (
            '"original": {"owner": "MBanucu", "repo": "phone-link", "type": "github"},'
        )
    lock = (
        f'{{ "nodes": {{ "phone-link": {{ {original} "locked": '
        f'{{"lastModified": 100, "rev": "{rev}", "type": "github"}} }} }} }}\n'
    )
    (sandbox.root / "nixos").mkdir(parents=True, exist_ok=True)
    (sandbox.root / "nixos" / "flake.lock").write_text(lock, encoding="utf-8")


def fresh_state(sandbox: Sandbox) -> None:
    """The healthy host, as the shell suite wrote it before each case."""
    sandbox.env["PHONE_SERIAL"] = "XPLO2EEA0001541"
    sandbox.write_log("devices", DEVICES)
    sandbox.write_log("keyguard", "false\n")
    sandbox.write_log("ips", IPS)
    sandbox.write_log("default_route", "default via 10.0.0.1 dev wlan0\n")
    sandbox.write_log("rndis", RNDIS)
    sandbox.write_log("pm", "package:/data/app/base.apk\n")
    sandbox.write_log("ap_addr", "wlp110s0 UP 192.168.77.1/24\n")
    sandbox.write_log("nmcli_cons", "phonelink\n")
    sandbox.write_log("ap-profile", "phonelink\n")
    sandbox.write_log("ap_dhcp", "active\n")
    sandbox.write_log("ap_noforward", "active\n")
    sandbox.write_log("nft", NFT_DROP)
    sandbox.write_log("iw_station", "Station aa:bb:cc:dd:ee:ff (on wlp110s0)\n")
    sandbox.write_log("iw_info", "Interface wlp110s0\n\twiphy 0\nssid PhoneLink\n")
    # The healthy host permits the configured 5 GHz channel: DE allows 149, and
    # the per-phy list agrees.  A case about the regulatory domain overwrites
    # these with the country-00 fixture.
    sandbox.write_log(
        "iw_phy", (FIXTURES / "iw-phy-channels-country-de.txt").read_text()
    )
    sandbox.write_log("iw_reg", (FIXTURES / "iw-reg-country-de.txt").read_text())
    sandbox.write_log(
        "iw_link",
        "Connected to aa:bb:cc:dd:ee:ff (on wlp110s0)\n\tSSID: PhoneLink\n",
    )
    sandbox.write_log("avoid", "0\n")
    sandbox.write_log("always", "1\n")
    sandbox.write_log("forward", "1\n")
    sandbox.write_log("tunnel", "active\n")
    sandbox.write_log("rules", "2022: from all fwmark 0x7e6 lookup 2022\n")
    sandbox.write_log("proxy_code", "200")
    sandbox.write_log("internet_code", "200")
    sandbox.write_log("resolv.conf", "nameserver 1.1.1.1\nnameserver 9.9.9.9\n")
    sandbox.write_log("dumpsys", DUMPSYS)
    sandbox.write_log("service_dump", SERVICE_DUMP)
    sandbox.write_log("app_state", APP_STATE)
    sandbox.write_log("whitelist", "user,org.phonelink.proxy,10332\n")
    sandbox.write_log("sdk", "35\n")
    # The APK a repair would use is a file here, so the check reports what it
    # was given and nothing else; the version is whatever the phone says.
    (sandbox.root / "app.apk").write_text("", encoding="utf-8")
    sandbox.touch_log("avahi")
    sandbox.touch_log("connected")
    sandbox.touch_log("connect_ok")
    # By default the phone has not pinned adbd: the pinned probe is a connect
    # that fails, and the case that wants a pinned phone removes this file.
    sandbox.write_log("deny", "192.168.77.232:5555\n10.244.108.165:5555\n")
    sandbox.write_log("local_head", "abc\n")
    sandbox.write_log("remote_head", "abc\n")
    sandbox.write_log("ancestor", "no\n")
    sandbox.remove_log("remote_refs")
    sandbox.write_log("head_time", "200\n")


# -- the adb suites ----------------------------------------------------


def adb_serial(sandbox: Sandbox) -> None:
    """One phone, no mDNS: the serial resolution suite's starting point."""
    sandbox.env["PHONE_ADB_MDNS"] = "0"
    install_answers(sandbox, "adb")
    fresh_adb_serial(sandbox)


def fresh_adb_serial(sandbox: Sandbox) -> None:
    """No attached device and no serial map, as the shell ``fresh`` left it."""
    sandbox.write_log("devices", "List of devices attached\n")
    sandbox.remove_log("serialno")
    sandbox.remove_log("connected")


def listed(sandbox: Sandbox, devices: str) -> None:
    """What ``adb devices`` reports, with the state column already written."""
    body = f"{devices}\n" if devices else ""
    sandbox.write_log("devices", f"List of devices attached\n{body}")


def serials(sandbox: Sandbox, *pairs: tuple[str, str]) -> None:
    """The hardware serial (ro.serialno) each transport reports."""
    sandbox.write_log(
        "serialno",
        "".join(f"{transport}\t{hardware}\n" for transport, hardware in pairs),
    )


def adb_mdns(sandbox: Sandbox) -> None:
    """adb plus avahi: the rediscovery suite's starting point."""
    sandbox.env["PHONE_ADB_MDNS"] = "1"
    install_answers(sandbox, "adb", "avahi-browse")
    fresh_adb_mdns(sandbox)


def fresh_adb_mdns(sandbox: Sandbox) -> None:
    """One USB transport, nothing advertised, nothing connected."""
    sandbox.write_log("devices", DEVICES_ONE)
    sandbox.touch_log("avahi")
    sandbox.touch_log("avahi_calls")
    sandbox.touch_log("connected")
    sandbox.touch_log("connect.log")
    sandbox.touch_log("shell.log")
    sandbox.remove_log("connect_ok")
    sandbox.remove_log("drop")
    sandbox.remove_log("deny")
    sandbox.remove_log("list_connected")
    sandbox.remove_log("tls_port")


def unpinned(sandbox: Sandbox) -> None:
    """A phone whose adbd never answered on its pinned port."""
    sandbox.write_log("deny", PINNED)


def advertise(sandbox: Sandbox, *endpoints: tuple[str, str]) -> None:
    """The ``_adb-tls-connect._tcp`` records avahi-browse -rtp prints."""
    records = "".join(
        "=;wlp110s0;IPv4;adb-XPLO2EEA0001541-D1gkYk;_adb-tls-connect._tcp;"
        f'local;Android.local;{host};{port};"v=ADB_SECURE_SERVICE_VERSION"\n'
        for host, port in endpoints
    )
    sandbox.write_log("avahi", records)


def adb_wifi(sandbox: Sandbox) -> None:
    """adb plus avahi for phone-adb-wifi, with no wait on the adbd restart."""
    sandbox.env["PHONE_ADB_MDNS"] = "0"
    sandbox.env["PHONE_ADB_POLL"] = "0"
    install_answers(sandbox, "adb", "avahi-browse")
    fresh_adb_wifi(sandbox)


def fresh_adb_wifi(sandbox: Sandbox) -> None:
    """Wireless debugging off, nothing on the legacy port, one TLS service."""
    sandbox.write_log("devices", DEVICES_ONE)
    sandbox.write_log("wifi_enabled", "0\n")
    sandbox.write_log("tcp_port", "")
    sandbox.write_log("tls_port", "43571")
    sandbox.write_log("deny", PINNED)
    sandbox.touch_log("connected")
    sandbox.touch_log("list_connected")
    sandbox.remove_log("actions")
    sandbox.remove_log("connect_ok")


# -- the Wi-Fi command suites -----------------------------------------


def wifi_connect(sandbox: Sandbox) -> None:
    """The Wi-Fi client with a stored passphrase and no tty to prompt on."""
    sandbox.env["PHONE_ADB_MDNS"] = "0"
    sandbox.env["PHONE_AP_PASS"] = "ap-secret"
    sandbox.env["PHONE_SECRETS"] = str(sandbox.root / "absent-secrets")
    install_answers(sandbox, "adb")
    fresh_wifi_connect(sandbox)


def fresh_wifi_connect(sandbox: Sandbox) -> None:
    sandbox.write_log("devices", DEVICES_ONE)
    sandbox.write_log("status", WIFI_STATUS_NOT_CONNECTED)
    sandbox.write_log("pass", "ap-secret\n")
    sandbox.remove_log("actions")


def wifi_connected(sandbox: Sandbox) -> None:
    """The association a successful ``phone-wifi-connect`` left behind."""
    sandbox.write_log("status", WIFI_STATUS_CONNECTED)


def wifi_enable(sandbox: Sandbox) -> None:
    """The radio's state, which ``phone-wifi-enable`` reads and writes."""
    sandbox.env["PHONE_ADB_MDNS"] = "0"
    install_answers(sandbox, "adb")
    fresh_wifi_enable(sandbox)


def fresh_wifi_enable(sandbox: Sandbox) -> None:
    sandbox.write_log("devices", DEVICES_ONE)
    sandbox.write_log("wifi_on", "1\n")
    sandbox.remove_log("actions")
    sandbox.remove_log("wifi_stuck")


def wifi_forget(sandbox: Sandbox) -> None:
    """The saved-network table ``phone-wifi-forget`` reads and rewrites."""
    sandbox.env["PHONE_ADB_MDNS"] = "0"
    install_answers(sandbox, "adb")
    sandbox.write_log("devices", DEVICES_ONE)
    sandbox.write_log("networks", NETWORKS_SAVED)
    sandbox.remove_log("actions")


def wifi_networks(sandbox: Sandbox, table: str) -> None:
    """A saved-network table, usually the one a previous case left."""
    sandbox.write_log("networks", table)


def wifi_reconnect(sandbox: Sandbox) -> None:
    """The two Android globals ``phone-wifi-reconnect`` applies."""
    sandbox.env["PHONE_ADB_MDNS"] = "0"
    install_answers(sandbox, "adb")
    sandbox.write_log("devices", DEVICES_ONE)
    sandbox.write_log("avoid", "0\n")
    sandbox.write_log("always", "1\n")
    sandbox.remove_log("adb.log")


# -- the proxy command suites ---------------------------------------------

PROXY_DEVICES = "List of devices attached\nXPLO2EEA0001541\tdevice\n"
TEST_DEVICES = "List of devices attached\nTESTPHONE\tdevice\n\n"
PROXY_IPS = "2: wlan0    inet 192.168.77.232/24 brd 192.168.77.255 scope global wlan0\n"
PROXY_PM = "package:/data/app/base.apk\n"


def proxy_document() -> str:
    """The app's ProfileDocument, exactly as the shell suites wrote it."""
    return (
        '{"app": "phone-link-proxy", "version": 1, "in_use": "daily", '
        '"selected": "daily",\n'
        ' "active": {"name": "daily", "port": 1080, "max_connections": 256, '
        '"user": "proxy",\n'
        '            "password": "dummy-pass", "ssid": "PhoneLink", '
        '"anonymous": false,\n'
        '            "any_network": false, "auto_start": true, '
        '"adb_wifi": true,\n'
        '            "wifi_lock": false, "tile": false},\n'
        ' "saved": [{"name": "daily", "port": 1080, "max_connections": 256, '
        '"user": "proxy",\n'
        '            "password": "dummy-pass", "ssid": "PhoneLink", '
        '"anonymous": false,\n'
        '            "any_network": false, "auto_start": true, '
        '"adb_wifi": true,\n'
        '            "wifi_lock": false, "tile": false}]}\n'
    )


# The fake device: accept the one connection adb forward delivers, check the
# one-time token, and answer EXPORT/IMPORT the way ProfileTransfer does.
PROXY_DEVICE = """\
import os
import socket
import sys

log, mode = sys.argv[1], sys.argv[2]
server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(("127.0.0.1", 0))
server.listen(1)
with open(os.path.join(log, "local_port"), "w") as handle:
    handle.write(str(server.getsockname()[1]))

conn, _ = server.accept()
with conn:
    stream = conn.makefile("rb")
    token = open(os.path.join(log, "token")).read().strip()
    hello = stream.readline().decode("ascii", "replace").strip()
    if hello != "PLX1 " + token:
        conn.sendall(b"ERR bad-token the token does not match this transfer\\n")
        raise SystemExit(0)
    if mode == "export":
        body = open(os.path.join(log, "doc.json"), "rb").read()
        conn.sendall(b"OK %d\\n" % len(body) + body)
    else:
        header = stream.readline().decode("ascii", "replace").split()
        length = int(header[1])
        body = stream.read(length)
        with open(os.path.join(log, "imported.json"), "wb") as handle:
            handle.write(body)
        count = int(open(os.path.join(log, "import_count")).read().strip())
        conn.sendall(b"OK %d\\n" % count)
"""


def _python() -> str:
    import sys

    return sys.executable or "python3"


def bash() -> str:
    """The bash a fixture's helper script should name."""
    return BASH


def proxy_install(sandbox: Sandbox) -> None:
    """The proxy suite's stubs, secrets and per-run environment."""
    for name, body in PROXY_STUBS.items():
        sandbox.stub(name)
        sandbox.answer(name, body)
    sandbox.secrets("PHONE_SOCKS_PASS=s3cret\n")
    sandbox.write_script(sandbox.log / "device.py", f"#!{_python()}\n{PROXY_DEVICE}")
    sandbox.env.update(
        {
            "PHONE_APK_DIR": str(sandbox.cache),
            "PHONE_PROXY_BACKUP": str(sandbox.root / "backup.json"),
            "PHONE_PROXY_TRANSFER_WAIT": "0",
            "PHONE_PROXY_WAIT": "0",
            "PHONE_PROXY_SETTLE": "0",
        }
    )


def proxy_app(
    sandbox: Sandbox,
    *,
    devices: str = PROXY_DEVICES,
    installed: bool = True,
    pm: bool | str = True,
    version: str = "1.7.4",
    dump: str = "",
    state: str | None = None,
    ips: str = PROXY_IPS,
    whitelisted: bool = False,
) -> None:
    """The fake phone's files: what is attached, installed, saved and running."""
    sandbox.write_log("devices", devices)
    if installed:
        sandbox.touch_log("installed")
    if isinstance(pm, str):
        sandbox.write_log("pm", pm)
    elif pm and installed:
        sandbox.write_log("pm", PROXY_PM)
    sandbox.write_log("version", f"{version}\n")
    sandbox.write_log("dump", dump)
    if state is not None:
        sandbox.write_log("state", state)
    else:
        sandbox.remove_log("state")
    sandbox.write_log("ips", ips)
    if whitelisted:
        sandbox.touch_log("whitelisted")
    else:
        sandbox.remove_log("whitelisted")


class ProxyCase(Case):
    """A proxy command suite: the shared stubs and one command runner."""

    def setUp(self) -> None:
        super().setUp()
        proxy_install(self.sandbox)

    def run_proxy(
        self, name: str, *args: str, env: dict[str, str] | None = None
    ) -> Run:
        return self.sandbox.run_bin(name, *args, env=env)

    def json_stdout(self, run: Run) -> Any:
        try:
            return json.loads(run.stdout)
        except json.JSONDecodeError:
            self.fail(f"stdout is not JSON:\n{run.stdout}\n{run.stderr}")

    def line_of(self, name: str, pattern: str) -> int:
        """The 1-based line in log/NAME matching PATTERN, or 0."""
        for number, line in enumerate(self.sandbox.read_log(name).splitlines(), 1):
            if re.search(pattern, line):
                return number
        return 0
