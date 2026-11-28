#!/usr/bin/env bash
# Hermetic tests for bin/phone-ap-down: stub id/nmcli, no phone, no network, no
# root. Stopping the AP is the whole command: it must leave the radio free and
# never join the phone's hotspot. The AP-state parser the Status page's switch
# uses is covered here too, without GTK.
set -u

BASH_BIN=$(command -v bash)
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SCRIPT=$ROOT/bin/phone-ap-down

. "$ROOT/tests/lib/harness.sh"
suite

export PHONE_AP_CON=phonelink
# The removed hotspot join must not come back through an inherited override.
unset PHONE_HOTSPOT_CON

stub_cmd id "$STUBS" <<'EOF'
printf '0\n'
EOF

# Every nmcli call is logged. FAIL_DOWN makes the AP stop fail, so the command
# has to report it instead of claiming success.
stub_cmd nmcli "$STUBS" <<'EOF'
printf '%s\n' "$*" >>"$LOG/nmcli"
case "$*" in
  "connection down phonelink")
    [ "${FAIL_DOWN:-0}" = 1 ] && exit 1
    ;;
  "-t -f NAME,DEVICE con show --active") printf 'phonelink:wlp110s0\n' ;;
esac
exit 0
EOF

run() {
  "$BASH_BIN" "$SCRIPT" "$@" >"$LOG/out" 2>&1
}

# 1. Default: stop the AP, leave the radio free and join nothing.
rm -f "$LOG/nmcli"
if run; then ok "the default run exits 0"; else
  bad "the default run exits 0" "$(cat "$LOG/out")"
fi
grep -qx 'connection down phonelink' "$LOG/nmcli" \
  && ok "the default run stops the AP" \
  || bad "the default run stops the AP" "$(cat "$LOG/nmcli" 2>/dev/null)"
if grep -q '^connection up ' "$LOG/nmcli"; then
  bad "the default run never joins a network" "$(cat "$LOG/nmcli")"
else
  ok "the default run never joins a network"
fi
grep -q 'Wi-Fi is free for NetworkManager to scan and join' "$LOG/out" \
  && ok "the default run reports the free radio" \
  || bad "the default run reports the free radio" "$(cat "$LOG/out")"

# 2. A runtime 2.4 GHz fallback is undone while the profile is down, so the
#    next phone-ap-up tries 5 GHz again.
rm -f "$LOG/nmcli"
export PHONE_AP_FALLBACK=1
export PHONE_AP_FALLBACK_STATE=$TMP/fallback.state
export PHONE_AP_BAND=a PHONE_AP_CHANNEL=149 PHONE_AP_CHANNEL_WIDTH=80
printf 'attempted=now\n' >"$PHONE_AP_FALLBACK_STATE"
if run; then ok "a fallback run still stops the AP"; else
  bad "a fallback run still stops the AP" "$(cat "$LOG/out")"
fi
grep -qx 'connection modify phonelink 802-11-wireless.band a 802-11-wireless.channel 149 802-11-wireless.channel-width 80' "$LOG/nmcli" \
  && ok "down restores the declared band and channel" \
  || bad "down restores the declared band and channel" "$(cat "$LOG/nmcli" 2>/dev/null)"
[ -e "$PHONE_AP_FALLBACK_STATE" ] && bad "down clears the fallback state" \
  || ok "down clears the fallback state"
grep -q 'next phone-ap-up tries 5 GHz again' "$LOG/out" \
  && ok "down says the next up retries 5 GHz" \
  || bad "down says the next up retries 5 GHz" "$(cat "$LOG/out")"
unset PHONE_AP_FALLBACK PHONE_AP_FALLBACK_STATE PHONE_AP_BAND PHONE_AP_CHANNEL PHONE_AP_CHANNEL_WIDTH

# 3. A failed AP stop is reported and exits non-zero; nothing else runs.
rm -f "$LOG/nmcli"
if FAIL_DOWN=1 run; then bad "a failed AP stop exits non-zero"; else
  ok "a failed AP stop exits non-zero"
fi
grep -q 'could not stop phonelink' "$LOG/out" \
  && ok "a failed AP stop is reported" \
  || bad "a failed AP stop is reported" "$(cat "$LOG/out")"
if grep -q '^connection up ' "$LOG/nmcli"; then
  bad "a failed AP stop still joins nothing" "$(cat "$LOG/nmcli")"
else
  ok "a failed AP stop still joins nothing"
fi

# 4. --help prints the usage without touching the radio.
rm -f "$LOG/nmcli"
if run --help; then ok "--help exits 0"; else bad "--help exits 0"; fi
grep -q '^usage: phone-ap-down' "$LOG/out" && ok "--help prints the usage" \
  || bad "--help prints the usage" "$(cat "$LOG/out")"
if grep -q -- '--client' "$LOG/out"; then
  bad "--help does not mention the removed flag" "$(cat "$LOG/out")"
else
  ok "--help does not mention the removed flag"
fi
[ -e "$LOG/nmcli" ] && bad "--help changes nothing" || ok "--help changes nothing"

# 5. An unknown flag is refused before anything is stopped, and the removed
#    --client is just another unknown flag now.
for flag in --bogus --client; do
  rm -f "$LOG/nmcli"
  if run "$flag"; then bad "$flag exits non-zero"; else
    ok "$flag exits non-zero"
  fi
  grep -q "unknown argument: $flag" "$LOG/out" \
    && ok "$flag is named" \
    || bad "$flag is named" "$(cat "$LOG/out")"
  [ -e "$LOG/nmcli" ] && bad "$flag changes nothing" \
    || ok "$flag changes nothing"
done

# 6. The pure AP-state parser the Status page uses.
if PYTHONPATH="$ROOT/lib/python" python3 - <<'PY'
from phone_link.ap_state import ap_is_on

assert ap_is_on("phonelink:wlp110s0\n", "", "phonelink")
assert ap_is_on("", "Interface wlp110s0\n\ttype AP\n", "phonelink")
assert not ap_is_on("Wired connection 1:eth0\n", "", "phonelink")
assert not ap_is_on("", "Interface wlp110s0\n\ttype managed\n", "phonelink")
assert not ap_is_on("", "", "phonelink")
PY
then ok "the AP-state parser reads the profile and iw"; else
  bad "the AP-state parser reads the profile and iw"
fi

finish
