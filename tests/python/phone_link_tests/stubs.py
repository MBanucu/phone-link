"""The fake commands the shared sandbox puts first on PATH.

Each answer is the body of ``bin/.<name>.answer``; the stub that calls it has
already appended the whole argv to ``log/<name>.log``.  The answers are shell
because the commands they impersonate answer with the text a real one would,
and because a bash stub is what the shell suites used: the pilot changes the
suite, not the phone the suite makes up.

``ADB`` is one answer for every adb suite, not one per suite: ``devices`` (with
or without ``-l``), ``connect``, ``tcpip``, ``get-state``, ``shell`` with
``getprop``/``settings``/``cmd wifi``/``ip``, and the suite's own state files
decide which branch is taken.  The wifi commands' ``cmd wifi`` subcommands live
here too, so the Wi-Fi suites share the phone the adb suites make up.
"""

from __future__ import annotations

ADB = r"""
target=""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then target=${args[1]}; args=("${args[@]:2}"); fi
# The serial map: one hardware serial per transport, so a case can give the
# USB and the network transport of the same phone one identity.
if [ "${args[0]:-}" = "shell" ] && [ "${args[1]:-}" = "getprop" ] \
  && [ "${args[2]:-}" = "ro.serialno" ] && [ -f "$LOG/serialno" ]; then
  awk -v serial="$target" -F'\t' '$1 == serial { print $2 }' "$LOG/serialno"
  exit 0
fi

attached() {
  awk -v serial="$target" '$1 == serial && $2 == "device" { found=1 } END { exit !found }' \
    "$LOG/devices"
}

case "${args[0]:-}" in
  devices)
    cat "$LOG/devices"
    # $LOG/connected lists the network transports a connect made reachable.
    # A suite whose `adb devices` shows them touches $LOG/list_connected; the
    # mDNS and doctor suites let connect update $LOG/devices itself instead.
    if [ -f "$LOG/list_connected" ] && [ -s "$LOG/connected" ]; then
      while read -r transport; do
        [ -n "$transport" ] && printf '%s\tdevice\n' "$transport"
      done <"$LOG/connected"
    fi
    ;;
  connect)
    address=${args[1]:-}
    printf 'connect %s\n' "$address" >>"$LOG/actions"
    printf '%s\n' "$address" >>"$LOG/connect.log"
    printf 'connected to %s\n' "$address"
    # $LOG/deny lists addresses adbd does not answer on: a phone that never
    # pinned its adbd, so the mDNS fallback is what the test is about.
    denied=0
    if [ -f "$LOG/deny" ] && grep -qx "$address" "$LOG/deny"; then
      denied=1
    fi
    if [ "$denied" = 0 ]; then
      printf '%s\n' "$address" >>"$LOG/connected"
      if [ -f "$LOG/connect_ok" ]; then
        printf '%s\tdevice\n' "$address" >>"$LOG/devices"
      fi
    fi
    ;;
  tcpip)
    printf 'tcpip %s\n' "${args[1]:-}" >>"$LOG/actions"
    printf '%s' "${args[1]:-}" >"$LOG/tcp_port"
    ;;
  get-state)
    if [ -n "$target" ] && grep -qx "$target" "$LOG/connected" 2>/dev/null; then
      printf 'device\n'
    else
      printf 'unknown\n'
      exit 1
    fi
    ;;
  shell)
    args=("${args[@]:1}")
    cmd="${args[*]}"
    # The mDNS suite's shell: the transport can vanish under a command and the
    # retry has to run on the new one.  Only a suite that touches shell.log
    # asks for this; the other suites dispatch the command below.
    if [ -f "$LOG/shell.log" ]; then
      printf '%s|%s\n' "$target" "$cmd" >>"$LOG/shell.log"
      if [ -f "$LOG/drop" ] && [ "$(cat "$LOG/drop")" = "$target" ]; then
        awk -v serial="$target" '$1 != serial' "$LOG/devices" >"$LOG/devices.new"
        mv "$LOG/devices.new" "$LOG/devices"
        printf "error: device '%s' not found\n" "$target" >&2
        exit 1
      fi
      if attached; then
        printf 'ok %s\n' "$target"
      else
        printf "error: device '%s' not found\n" "$target" >&2
        exit 1
      fi
      exit 0
    fi
    case "$cmd" in
      "ip -4 -o addr show rndis0") cat "$LOG/rndis" ;;
      "ip -4 -o addr show"*)
        if [ -f "$LOG/ips" ]; then
          cat "$LOG/ips"
        else
          printf '2: wlan0    inet 192.0.2.10/24 brd 192.0.2.255 scope global wlan0\n'
        fi
        ;;
      "ip route show default") cat "$LOG/default_route" ;;
      "pm path "*) cat "$LOG/pm" ;;
      "dumpsys package "*) cat "$LOG/dumpsys" ;;
      "dumpsys deviceidle whitelist") cat "$LOG/whitelist" ;;
      "dumpsys activity service "*) cat "$LOG/service_dump" ;;
      "settings get global network_avoid_bad_wifi") cat "$LOG/avoid" ;;
      "settings get global wifi_always_requested") cat "$LOG/always" ;;
      "settings put global network_avoid_bad_wifi "*)
        printf '%s\n' "${args[${#args[@]}-1]}" >"$LOG/avoid" ;;
      "settings put global wifi_always_requested "*)
        printf '%s\n' "${args[${#args[@]}-1]}" >"$LOG/always" ;;
      "settings get global adb_wifi_enabled") cat "$LOG/wifi_enabled" ;;
      "settings put global adb_wifi_enabled 1")
        printf 'settings put adb_wifi_enabled\n' >>"$LOG/actions"
        printf '1\n' >"$LOG/wifi_enabled"
        ;;
      "getprop service.adb.tcp.port") cat "$LOG/tcp_port" ;;
      "getprop ro.build.version.sdk") cat "$LOG/sdk" ;;
      "cmd wifi status")
        if [ -f "$LOG/status" ]; then
          cat "$LOG/status"
        elif [ "$(cat "$LOG/wifi_on" 2>/dev/null)" = 1 ]; then
          printf 'Wifi is enabled\nWifi is not connected\n'
        else
          printf 'Wifi is disabled\n'
        fi
        ;;
      "cmd wifi set-wifi-enabled "*)
        printf 'set-wifi-enabled %s\n' "${args[3]:-}" >>"$LOG/actions"
        # $LOG/wifi_stuck is a radio that accepts the write and never comes up.
        if [ ! -f "$LOG/wifi_stuck" ]; then
          if [ "${args[3]:-}" = enabled ]; then
            printf '1\n' >"$LOG/wifi_on"
          else
            printf '0\n' >"$LOG/wifi_on"
          fi
        fi
        ;;
      "cmd wifi connect-network "*)
        printf '%s\n' "$cmd" >>"$LOG/actions"
        ssid=$(printf '%s' "$cmd" | sed "s/.*connect-network '\([^']*\)'.*/\1/")
        pass=$(printf '%s' "$cmd" | sed "s/.*wpa2 '\(.*\)'$/\1/")
        if [ "$pass" = "$(cat "$LOG/pass")" ]; then
          printf 'Wifi is enabled\nWifi is connected to "%s", frequency: 5180\n' \
            "$ssid" >"$LOG/status"
        fi
        ;;
      "cmd wifi list-networks") cat "$LOG/networks" ;;
      "cmd wifi forget-network "*)
        printf 'forget-network %s\n' "${args[3]:-}" >>"$LOG/actions"
        awk -v id="${args[3]:-}" '$1 != id' "$LOG/networks" >"$LOG/networks.new"
        mv "$LOG/networks.new" "$LOG/networks"
        ;;
      # The app's own facts, for a service that is not running: the doctor
      # reads them from the file under the app's external directory.
      "cat /sdcard/Android/data/"*)
        cat "$LOG/app_state" 2>/dev/null ;;
    esac
    ;;
esac
"""

AVAHI = r"""
printf '%s\n' "$*" >>"$LOG/avahi_calls"
# A phone advertising wireless debugging: the multi-line answer
# phone-adb-wifi parses, on the address its wlan0 holds.  Otherwise the
# semicolon record a suite wrote for avahi-browse -rtp.
if [ -f "$LOG/tls_port" ] && [ -n "$(cat "$LOG/tls_port")" ]; then
  port=$(cat "$LOG/tls_port")
  cat <<ADB_TLS
= wlp110s0 IPv4 adb-XPLO2EEA0001541-test _adb-tls-connect._tcp local
   hostname = [Android.local]
   address = [192.0.2.10]
   port = [$port]
   txt = ["v=ADB_SECURE_SERVICE_VERSION"]
ADB_TLS
else
  cat "$LOG/avahi" 2>/dev/null || true
fi
"""

IP = r"""
case "$*" in
  "-4 -br addr show "*) cat "$LOG/ap_addr" ;;
  "rule show") cat "$LOG/rules" ;;
esac
"""

NMCLI = r"""
case "$*" in
  "-t -f NAME con show") cat "$LOG/nmcli_names" 2>/dev/null || cat "$LOG/nmcli_cons" ;;
  "-t -f NAME,DEVICE con show --active")
    cat "$LOG/nmcli_active" 2>/dev/null || cat "$LOG/nmcli_cons" ;;
  *) cat "$LOG/nmcli_cons" ;;
esac
"""

SYSCTL = r"""
cat "$LOG/forward"
"""

SYSTEMCTL = r"""
case "$*" in
  "is-active phone-tun.service")
    cat "$LOG/tunnel"
    [ "$(cat "$LOG/tunnel")" = active ] ;;
  "is-active phone-link-ap-dhcp.service")
    cat "$LOG/ap_dhcp"
    [ "$(cat "$LOG/ap_dhcp")" = active ] ;;
  "is-active phone-link-ap-noforward.service")
    cat "$LOG/ap_noforward"
    [ "$(cat "$LOG/ap_noforward")" = active ] ;;
  *)
    cat "$LOG/tunnel"
    [ "$(cat "$LOG/tunnel")" = active ] ;;
esac
"""

NFT = r"""
case "$*" in
  "list table inet phone_link_ap")
    [ -f "$LOG/nft" ] && cat "$LOG/nft" ;;
  *) exit 1 ;;
esac
"""

IW = r"""
case "$*" in
  "dev wlp110s0 station dump") cat "$LOG/iw_station" 2>/dev/null ;;
  "dev wlp110s0 info") cat "$LOG/iw_info" 2>/dev/null ;;
  "dev wlp110s0 link") cat "$LOG/iw_link" 2>/dev/null ;;
  "phy") cat "$LOG/iw_phy_dev" 2>/dev/null ;;
  "phy "*) cat "$LOG/iw_phy" 2>/dev/null ;;
  "reg get") cat "$LOG/iw_reg" 2>/dev/null ;;
esac
"""

CURL = r"""
case "$*" in
  *--socks5-hostname*) printf '%s' "$(cat "$LOG/proxy_code")" ;;
  # The release check: no file queued means "could not ask", which is what an
  # offline host sees and what keeps this suite off the network.
  *api.github.com*) cat "$LOG/release_json" 2>/dev/null ;;
  *) printf '%s' "$(cat "$LOG/internet_code")" ;;
esac
"""

GIT = r"""
while [ "${1:-}" = "-C" ]; do shift 2; done
case "$*" in
  "rev-parse HEAD") cat "$LOG/local_head" ;;
  "log -1 --format=%ct") cat "$LOG/head_time" ;;
  "merge-base --is-ancestor "*) [ "$(cat "$LOG/ancestor")" = yes ] ;;
  "ls-remote "*)
    # A queued ref list stands in for the network; the older single-HEAD file
    # is enough for the path-input cases.
    if [ -s "$LOG/remote_refs" ]; then
      cat "$LOG/remote_refs"
    elif [ -n "$(cat "$LOG/remote_head")" ]; then
      printf '%s\tHEAD\n' "$(cat "$LOG/remote_head")"
    else
      exit 128
    fi
    ;;
esac
"""

# phone-tools' state query, shared by the doctor and tether suites. The phone
# they make up keeps its keyguard and screen in the same log files the adb
# answer used before the local parser moved into the toolkit.
PHONE_STATE = r"""
keyguard=unknown
case "$(cat "$LOG/keyguard" 2>/dev/null)" in
  true*) keyguard=showing ;;
  false*) keyguard=dismissed ;;
esac
screen=on
[ "$(cat "$LOG/screen" 2>/dev/null)" = off ] && screen=off
printf '{"serial":"%s","transport":"usb","screen":"%s","keyguard":"%s","bouncer":"hidden","lockout":"unknown","stay_on":"unknown","pin_source":null}\n' \
  "${PHONE_SERIAL:-TESTPHONE}" "$screen" "$keyguard"
"""

# The sandbox's stubs: one call log each, one answer each.
ANSWERS: dict[str, str] = {
    "adb": ADB,
    "phone-state": PHONE_STATE,
    "avahi-browse": AVAHI,
    "ip": IP,
    "nmcli": NMCLI,
    "sysctl": SYSCTL,
    "systemctl": SYSTEMCTL,
    "nft": NFT,
    "iw": IW,
    "curl": CURL,
    "git": GIT,
}

# -- the proxy command suites ---------------------------------------------
#
# The proxy suites need more of adb than the doctor does: install/uninstall,
# pull, forward, and the app's own `am` intents.  One file-driven fake app is
# shared by all twelve instead of one answer per suite: the fixtures write
# `$LOG/dump`, `$LOG/state`, `$LOG/pm` and the markers below, and this answer
# reacts to an intent the way ProxyService would.  The knobs are the ones the
# shell suites documented:
#
#   ADB_STUB_ABSENT=1    `pm path` answers nothing (the app is not installed)
#   ADB_STUB_BAD_SIG=1   install fails the way a different signing key does
#   ADB_STUB_SHELL=FILE  shell calls go to FILE instead of the answers below
#   $LOG/nothing         `adb forward` gives a port nothing answers on
#   $LOG/start_fails     an `action.START` changes nothing (a closed SSID gate)
#   $LOG/boot            compose `dumpsys package` from the boot-suite files
PROXY_ADB = r"""
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
line="${args[*]:-}"
case "${args[0]:-}" in
  devices)
    if [ -f "$LOG/devices" ]; then cat "$LOG/devices"; else
      printf 'List of devices attached\nTESTPHONE\tdevice\n\n'
    fi
    ;;
  connect)
    printf 'connected to %s\n' "${args[1]:-}"
    if [ -f "$LOG/connect_ok" ] && [ -f "$LOG/devices" ]; then
      printf '%s\tdevice\n' "${args[1]:-}" >>"$LOG/devices"
    fi
    ;;
  install | install-multiple)
    if [ "${ADB_STUB_BAD_SIG:-0}" = 1 ]; then
      printf 'Performing Streamed Install\n'
      printf 'Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: Package org.phonelink.proxy signatures do not match previously installed version; ignoring!]\n'
      exit 1
    fi
    : >"$LOG/installed"
    printf 'Performing Streamed Install\nSuccess\n'
    ;;
  uninstall)
    printf 'Success\n'
    rm -f "$LOG/installed" "$LOG/dump" "$LOG/state" "$LOG/running" "$LOG/saved"
    ;;
  pull)
    target=${args[2]:-}
    if [ -n "$target" ]; then
      mkdir -p "$target"
      printf 'apkbytes' >"$target/$(basename "${args[1]:-base.apk}")"
    fi
    ;;
  forward)
    if [ "${args[1]:-}" = "--remove" ]; then
      if [ -s "$LOG/server.pid" ]; then
        kill "$(cat "$LOG/server.pid")" 2>/dev/null || true
      fi
      rm -f "$LOG/server.pid"
      exit 0
    fi
    # A phone that answers nothing on the forwarded port: the command must say
    # to unlock it instead of waiting forever.
    if [ -f "$LOG/nothing" ]; then
      printf '54321\n'
      exit 0
    fi
    rm -f "$LOG/local_port"
    python3 "$LOG/device.py" "$LOG" "$(cat "$LOG/mode" 2>/dev/null)" \
      </dev/null >/dev/null 2>>"$LOG/python.err" &
    printf '%s\n' "$!" >"$LOG/server.pid"
    for _ in $(seq 1 100); do
      [ -s "$LOG/local_port" ] && break
      sleep 0.02
    done
    cat "$LOG/local_port"
    ;;
  shell)
    if [ -n "${ADB_STUB_SHELL:-}" ] && [ -x "$ADB_STUB_SHELL" ]; then
      "$ADB_STUB_SHELL" "${args[@]:1}"
      exit $?
    fi
    words=("${args[@]:1}")
    cmd="${words[*]:-}"
    case "$cmd" in
      "pm path "*)
        if [ "${ADB_STUB_ABSENT:-0}" = 1 ]; then
          :
        elif [ -f "$LOG/pm" ]; then
          cat "$LOG/pm"
        elif [ -f "$LOG/installed" ]; then
          printf 'package:/data/app/x/base.apk\n'
        fi
        ;;
      "pm grant "*)
        perm=${cmd##*android.permission.}
        mkdir -p "$LOG/grants"
        printf 'true\n' >"$LOG/grants/$perm"
        printf '%s\n' "$cmd" >>"$LOG/actions"
        ;;
      "pm clear "*)
        printf 'pm clear %s\n' "${words[2]:-}" >>"$LOG/clear.log"
        if [ -f "$LOG/installed" ]; then
          printf 'Success\n'
          rm -f "$LOG/data"
        else
          printf 'Failed\n'
        fi
        ;;
      "dumpsys package "*)
        if [ -f "$LOG/boot" ]; then
          printf '    versionCode=1302 minSdk=29 targetSdk=%s\n' \
            "$(cat "$LOG/target" 2>/dev/null || printf 35)"
          printf '    versionName=0.13.2\n'
          printf '    flags=[ HAS_CODE ]\n'
          if [ -s "$LOG/direct" ]; then
            printf '    privateFlags=[ %s ]\n' "$(cat "$LOG/direct")"
          fi
          for perm in ACCESS_COARSE_LOCATION ACCESS_FINE_LOCATION \
            ACCESS_BACKGROUND_LOCATION POST_NOTIFICATIONS RECEIVE_BOOT_COMPLETED
          do
            [ -f "$LOG/grants/$perm" ] || continue
            printf '    android.permission.%s: granted=%s\n' \
              "$perm" "$(cat "$LOG/grants/$perm")"
          done
          if [ -s "$LOG/receiver" ]; then
            printf 'Receiver Resolver Table:\n'
            printf '  Non-Data Actions:\n'
            printf '      android.intent.action.LOCKED_BOOT_COMPLETED:\n'
            printf '        38b0d9 org.phonelink.proxy/.BootReceiver filter edb9a9e\n'
          fi
        elif [ -f "$LOG/dumpsys" ]; then
          cat "$LOG/dumpsys"
        else
          printf '        versionName=%s\n' \
            "$(cat "$LOG/version" 2>/dev/null || printf 1.7.4)"
        fi
        ;;
      "dumpsys deviceidle whitelist")
        if [ -f "$LOG/whitelisted" ]; then
          printf 'user,%s,10332\n' \
            "$(cat "$LOG/wl_pkg" 2>/dev/null || printf org.phonelink.proxy)"
        else
          printf 'user,com.example.other,10100\n'
        fi
        ;;
      "cmd deviceidle whitelist +"*)
        : >"$LOG/whitelisted"
        printf '%s\n' "$cmd" >>"$LOG/whitelist.log"
        printf '%s\n' "$cmd" >>"$LOG/actions"
        ;;
      "dumpsys activity service "*)
        if [ -f "$LOG/boot" ]; then
          [ -f "$LOG/service_silent" ] \
            || printf '      auto-start  %s\n' \
              "$(cat "$LOG/auto_start" 2>/dev/null || printf true)"
        else
          cat "$LOG/dump" 2>/dev/null || true
        fi
        ;;
      "cat "*state.txt*)
        if [ -f "$LOG/boot" ]; then
          if [ ! -f "$LOG/state_silent" ]; then
            printf 'auto_start %s\n' \
              "$(cat "$LOG/auto_start" 2>/dev/null || printf true)"
            cat "$LOG/state_extra" 2>/dev/null || true
          fi
        else
          cat "$LOG/state" 2>/dev/null || true
        fi
        ;;
      "ip -4 -o addr show"*)
        cat "$LOG/ips" 2>/dev/null || true
        ;;
      "getprop ro.build.version.sdk")
        cat "$LOG/sdk" 2>/dev/null || printf '35\n'
        ;;
      "am start-foreground-service "*)
        printf '%s\n' "$cmd" >>"$LOG/actions"
        case "$cmd" in
          *".EXPORT"* | *".IMPORT"*)
            case "$cmd" in
              *".EXPORT"*) printf 'export' >"$LOG/mode" ;;
              *".IMPORT"*) printf 'import' >"$LOG/mode" ;;
            esac
            token=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--es token \([^ ]*\).*/\1/p')
            printf '%s' "$token" >"$LOG/token"
            exit 0
            ;;
        esac
        case "$cmd" in
          *"action.START"*)
            # The boot fixer only needs the switch to flip; it re-reads the
            # service (or the state file) to prove it.
            if [ -f "$LOG/boot" ]; then
              printf 'true\n' >"$LOG/auto_start"
              exit 0
            fi
            [ -f "$LOG/start_fails" ] && exit 0
            port=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--ei port \([0-9][0-9]*\).*/\1/p')
            profile=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--es profile \([^ ]*\).*/\1/p')
            if [ -n "$profile" ]; then
              port=$(cat "$LOG/saved-$profile" 2>/dev/null || printf '%s' "$port")
            fi
            [ -n "$port" ] || port=$(cat "$LOG/saved_port" 2>/dev/null)
            [ -n "$port" ] || port=1081
            if [ -f "$LOG/gated" ]; then
              printf '  state       "laptop" not listening: on another network\n' \
                >"$LOG/dump"
              exit 0
            fi
            user=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--es user \([^ ]*\).*/\1/p')
            auto=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--ez auto_start \([a-z]*\).*/\1/p')
            max=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--ei max_connections \([0-9][0-9]*\).*/\1/p')
            [ -n "$auto" ] || auto=true
            if printf '%s\n' "$cmd" | grep -q 'anonymous true'; then
              who="no authentication"
            else
              who="user $user"
            fi
            {
              cat "$LOG/dump" 2>/dev/null | grep -e 'contract_version' || true
              printf '  state       "laptop" listening on 0.0.0.0:%s · 0 clients\n' "$port"
              printf '  running     port %s · ↓ 0 B · ↑ 0 B · 0 clients\n' "$port"
              printf '  using       port %s · SSID PhoneLink · %s\n' "$port" "$who"
              if [ -n "$max" ]; then
                printf '  max_connections %s\n' "$max"
              fi
              printf '  auto-start  %s\n' "$auto"
            } >"$LOG/dump.new"
            mv "$LOG/dump.new" "$LOG/dump"
            printf 'listening on 0.0.0.0:%s · 0 clients' "$port" >"$LOG/state"
            ;;
          *"action.STOP"*)
            [ -f "$LOG/boot" ] && exit 0
            port=$(printf '%s\n' "$cmd" \
              | sed -n 's/.*--ei port \([0-9][0-9]*\).*/\1/p')
            if [ -z "$port" ]; then
              : >"$LOG/dump"
              : >"$LOG/state"
            else
              grep -v -e "port $port ·" "$LOG/dump" >"$LOG/dump.new" 2>/dev/null \
                || true
              mv "$LOG/dump.new" "$LOG/dump"
              if grep -q -e "port $port" "$LOG/state" 2>/dev/null; then
                : >"$LOG/state"
              fi
            fi
            ;;
        esac
        ;;
      "cmd package uninstall "*)
        printf 'Success\n'
        rm -f "$LOG/installed" "$LOG/dump" "$LOG/state"
        ;;
    esac
    ;;
esac
"""

PROXY_CURL = r"""
if [ -f "$LOG/track_curl" ]; then
  printf 'curl %s\n' "$*" >>"$LOG/actions"
fi
case "$*" in
  *--socks5-hostname*)
    if [ -f "$LOG/code" ]; then cat "$LOG/code"
    elif [ -f "$LOG/http_code" ]; then cat "$LOG/http_code"
    else printf '200'
    fi
    ;;
  *api/v1*) cat "$LOG/fdroid_json" ;;
  *api.github.com* | *releases/latest* | *releases/tags/*)
    cat "$LOG/release_json"
    ;;
  *.sha256)
    if [ "${CURL_STUB_BAD_SUM:-0}" = 1 ]; then
      printf '%s  phone-link-proxy-0.1.0.apk\n' \
        "0000000000000000000000000000000000000000000000000000000000000000"
    else
      printf '%s  phone-link-proxy-0.1.0.apk\n' \
        "ecd01b508f94a66f66eace42feeb8f9d3fc24cd7a649be17f9df1a5084f105f9"
    fi
    ;;
  *)
    out=""
    prev=""
    for a in "$@"; do
      [ "$prev" = "-o" ] && out=$a
      prev=$a
    done
    [ -n "$out" ] && printf 'apkbytes' >"$out"
    ;;
esac
"""

PROXY_SYSTEMCTL = r"""
case "${1:-}" in
  is-active)
    case "${2:-}" in
      phone-tun.service) cat "$LOG/tun" 2>/dev/null ;;
      phone-socks-relay.service) cat "$LOG/relay" 2>/dev/null ;;
      *) printf 'inactive\n' ;;
    esac
    ;;
  restart) printf 'systemctl restart %s\n' "${2:-}" >>"$LOG/actions" ;;
esac
"""

PROXY_ID = r"""
printf '0\n'
"""

PROXY_SUDO = r"""
exec "$@"
"""

PROXY_TIMEOUT = r"""
exit 1
"""

PROXY_AVAHI = r"""
cat "$LOG/avahi"
"""

PROXY_STUBS: dict[str, str] = {
    "adb": PROXY_ADB,
    "avahi-browse": PROXY_AVAHI,
    "curl": PROXY_CURL,
    "id": PROXY_ID,
    "sudo": PROXY_SUDO,
    "systemctl": PROXY_SYSTEMCTL,
    "timeout": PROXY_TIMEOUT,
}
