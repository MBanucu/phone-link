#!/usr/bin/env bash
# Hermetic tests for bin/phone-proxy-start: stub adb with the app's service
# dump and its intents. No phone, no screen, no keyguard.
set -u

BASH_BIN=$(command -v bash)
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SCRIPT=$ROOT/bin/phone-proxy-start
. "$ROOT/tests/lib/harness.sh"
suite


# The app as adb sees it: a start makes it listen (unless its SSID gate says
# otherwise), a stop takes the service away, and the dump is what it says.
stub adb
answer adb <<'EOF'
args=("$@")
if [ "${args[0]:-}" = "-s" ]; then args=("${args[@]:2}"); fi
cmd="${args[*]}"
case $cmd in
  "devices") printf 'List of devices attached\nXPLO2EEA0001541\tdevice\n' ;;
  "shell pm path "*) cat "$LOG/pm" ;;
  "shell dumpsys activity service "*) cat "$LOG/dump" ;;
  "shell cat "*) cat "$LOG/state" ;;
  "shell am start-foreground-service "*)
    printf '%s\n' "$cmd" >>"$LOG/actions"
    case $cmd in
      *action.STOP*) : >"$LOG/dump" ;;
      *action.START*)
        if [ -f "$LOG/gated" ]; then
          printf '  state       "laptop" not listening: on another network\n' >"$LOG/dump"
        else
          printf '  state       "laptop" listening on 0.0.0.0:1081 · 0 clients\n' >"$LOG/dump"
        fi
        ;;
    esac
    ;;
esac
EOF

run() {
  "$BASH_BIN" "$SCRIPT" "$@" >"$LOG/out" 2>&1
}

fresh() {
  printf 'package:/data/app/base.apk\n' >"$LOG/pm"
  : >"$LOG/dump"
  : >"$LOG/state"
  : >"$LOG/actions"
  rm -f "$LOG/gated"
}

# 1. --check says it is stopped, and changes nothing.
fresh
if run --check; then bad "--check on a stopped proxy exits 1"; else ok "--check on a stopped proxy exits 1"; fi
grep -q 'proxy is not listening (stopped)' "$LOG/out" && ok "says it is not listening" \
  || bad "says it is not listening" "$(cat "$LOG/out")"
[ -s "$LOG/actions" ] && bad "--check sends nothing" || ok "--check sends nothing"

# 2. --check on a listening proxy is 0.
fresh
printf '  state       "laptop" listening on 0.0.0.0:1081 · 2 clients\n' >"$LOG/dump"
if run --check; then ok "--check on a listening proxy exits 0"; else bad "--check on a listening proxy exits 0" "$(cat "$LOG/out")"; fi
grep -q 'already listening ("laptop" listening on 0.0.0.0:1081' "$LOG/out" \
  && ok "quotes what the service says" || bad "quotes what the service says" "$(cat "$LOG/out")"

# 3. A start is the app's own intent, naming the service by its component.
fresh
printf '  saved       "laptop" — port 1081 · SSID PhoneLink · user proxy · auto-start on · wireless debugging off\n' \
  >"$LOG/dump"
if run; then ok "start exits 0"; else bad "start exits 0" "$(cat "$LOG/out")"; fi
grep -q 'am start-foreground-service -n org.phonelink.proxy/org.phonelink.proxy.ProxyService -a org.phonelink.proxy.action.START$' \
  "$LOG/actions" && ok "sends START to the app's service" || bad "sends START to the app's service" "$(cat "$LOG/actions")"
grep -q 'proxy started ("laptop" listening' "$LOG/out" && ok "says it started" \
  || bad "says it started" "$(cat "$LOG/out")"

# 3b. A fresh install has no saved proxy: say so and name the setup command
#     instead of sending a START that can only answer with no state.
fresh
if run; then bad "a fresh start exits 1"; else ok "a fresh start exits 1"; fi
grep -q 'no saved proxy configuration' "$LOG/out" \
  && ok "a fresh install names the missing configuration" \
  || bad "a fresh install names the missing configuration" "$(cat "$LOG/out")"
grep -q 'phone-proxy-setup' "$LOG/out" \
  && ok "a fresh install points at phone-proxy-setup" \
  || bad "a fresh install points at phone-proxy-setup" "$(cat "$LOG/out")"
[ -s "$LOG/actions" ] && bad "a fresh install sends no bare START" \
  || ok "a fresh install sends no bare START"

# 3c. A stopped service prints no saved lines, but the app's non-secret index
#     still names them. The bare START resumes the stored configuration, so it
#     is exactly what this case needs — not a reason to refuse.
fresh
cat >"$LOG/state" <<'STATE'
auto_start true
saved_index_version 1
saved_index_count 1
saved_index UGhvbmVMaW5r 1081 cHJveHk= 0 1 UGhvbmVMaW5r 0
STATE
if run; then ok "a stopped app with a saved index starts"; else bad "a stopped app with a saved index starts" "$(cat "$LOG/out")"; fi
grep -q 'am start-foreground-service -n org.phonelink.proxy/org.phonelink.proxy.ProxyService -a org.phonelink.proxy.action.START$' \
  "$LOG/actions" && ok "a stopped app gets the bare START" \
  || bad "a stopped app gets the bare START" "$(cat "$LOG/actions")"
grep -q 'proxy started ("laptop" listening' "$LOG/out" && ok "the stopped app reports it started" \
  || bad "the stopped app reports it started" "$(cat "$LOG/out")"

# 3d. The index is present but empty: that is still nothing to start, and the
#     message must not turn into a START the app cannot answer.
fresh
printf 'saved_index_version 1\nsaved_index_count 0\nsaved_index none\n' >"$LOG/state"
if run; then bad "an empty index exits 1"; else ok "an empty index exits 1"; fi
grep -q 'no saved proxy configuration' "$LOG/out" \
  && ok "an empty index names the missing configuration" \
  || bad "an empty index names the missing configuration" "$(cat "$LOG/out")"
[ -s "$LOG/actions" ] && bad "an empty index sends no bare START" \
  || ok "an empty index sends no bare START"

# 4. Starting something already listening sends nothing.
fresh
printf '  state       "laptop" listening on 0.0.0.0:1081 · 0 clients\n' >"$LOG/dump"
if run; then ok "starting a running proxy exits 0"; else bad "starting a running proxy exits 0" "$(cat "$LOG/out")"; fi
[ -s "$LOG/actions" ] && bad "a running proxy is not restarted" || ok "a running proxy is not restarted"

# 5. A gate that says "another network" is the reason, not a mystery.
fresh
printf '  saved       "laptop" — port 1081 · SSID PhoneLink · user proxy · auto-start on · wireless debugging off\n' \
  >"$LOG/dump"
: >"$LOG/gated"
if run; then bad "a gated start exits 1"; else ok "a gated start exits 1"; fi
grep -q 'SSID gate does not match' "$LOG/out" && ok "names the SSID gate" \
  || bad "names the SSID gate" "$(cat "$LOG/out")"

# 6. An app that is not installed is said plainly.
fresh
: >"$LOG/pm"
if run; then bad "a missing app exits 1"; else ok "a missing app exits 1"; fi
grep -q 'org.phonelink.proxy is not installed; run phone-proxy-install first' "$LOG/out" \
  && ok "says which app and how to install it" || bad "says which app and how to install it" "$(cat "$LOG/out")"

# 7. --help and unknown arguments.
fresh
if run --help; then ok "--help exits 0"; else bad "--help exits 0"; fi
if run --bogus; then bad "unknown argument exits 1"; else ok "unknown argument exits 1"; fi

finish
