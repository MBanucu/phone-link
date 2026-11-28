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
      "dumpsys window policy") printf '  showing=%s\n' "$(cat "$LOG/keyguard")" ;;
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

# The sandbox's stubs: one call log each, one answer each.
ANSWERS: dict[str, str] = {
    "adb": ADB,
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
