# Tests

The suites in this directory are hermetic: they stub `adb`, `curl`, `iw`,
`nmcli`, `systemctl` and friends, and need no phone, no root and no network. The
harness also points `PHONE_CONFIG_FILE` at a path that does not exist, so a
deployed `/etc/phone-link/env` cannot change a run; a suite that tests config
loading sets its own file after `suite`. The drivers in `tests/live/` are the
exception: they drive real hardware and are never part of `nix flake check`.
Their pure parts are tested here.

There are no shell suites today. `tests/run` remains the runner the flake's
`script` check calls, and prints `0 shell suites` when the glob is empty; a new
`tests/*.test.sh` is picked up automatically. The ported suites live under
`tests/python/` and run as the `python-tests` check: the doctor and its repair
path, the twelve proxy command suites, the five repair suites, the adb and
Wi-Fi suites, the five tether and unlock suites, the link, GUI, registry and net
suites, the nine AP and unit-helper suites, and the live harness's parsers and
read-only modes. Their sections below say so. The check runs them through
`tests/python/run.py`, which starts each module as its own process and keeps one
per CPU in flight; the modules share no state, so the output and assertions are
the same and only the wall clock changes.

## Which suite for this change?

The index below reads as *suite → what it proves → the first file it guards*.
Start from the file you changed and read across; a suite that guards a `bin/`
command is usually the first one to run.

### Tunnel

These four suites are Python now, in
`tests/python/phone_link_tests/test_fix.py` (the `python-tests` check). The
table names the module, the command in `test_fix.py` it replaces, and what it
proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_fix.py` | `phone-fix-tunnel` restarts a stopped tunnel and reports its state | `bin/phone-fix-tunnel` |
| `test_fix.py` | `phone-fix-forwarding` writes `ip_forward` and reads it back | `bin/phone-fix-forwarding` |
| `test_fix.py` | `phone-fix-internet` tries routing, DNS and the per-path fixes in order and reports | `bin/phone-fix-internet` |
| `test_fix.py` | `phone-fix-mobile-data` enables mobile data and waits for the default route | `bin/phone-fix-mobile-data` |

### Proxy and app

These thirteen suites are Python now, in
`tests/python/phone_link_tests/test_proxy_*.py` and `test_fix.py` (the
`python-tests` check). The table names the module and what it proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_proxy_install.py` | the newest release is fetched by versionCode, cached, checksummed and installed with the exact adb argv | `bin/phone-proxy-install` |
| `test_proxy_uninstall.py` | `--check` never uninstalls and `--yes` sends the uninstall argv | `bin/phone-proxy-uninstall` |
| `test_proxy_setup.py` | the app's intents, dump and LAN address are read, and the listener is requested | `bin/phone-proxy-setup` |
| `test_proxy_start.py` | a stopped proxy is started and the listening state is observed | `bin/phone-proxy-start` |
| `test_proxy_stop.py` | a running proxy is stopped and a proxy that keeps listening fails | `bin/phone-proxy-stop` |
| `test_proxy_switch.py` | a listening port is probed, used, then the old one is dropped after the tunnel restart | `bin/phone-proxy-switch` |
| `test_proxy_list.py` | a stopped service still shows its saved proxies from the app's index, while a live dump wins | `bin/phone-proxy-switch` |
| `test_proxy_boot.py` | grants, the boot receiver and the idle whitelist are checked and applied | `bin/phone-proxy-boot` |
| `test_proxy_transfer.py` | saved proxies export and import over the one-shot adb-forward socket | `bin/phone-proxy-export`, `bin/phone-proxy-import` |
| `test_proxy_contract.py` | the app's contract version gates export/import, warns on a newer app, and appears in `--list` | `lib/python/phone_link/contract.py` |
| `test_proxy_data_clear.py` | the app's data is cleared only when installed, with `--yes` | `bin/phone-proxy-data-clear` |
| `test_proxy_battery_whitelist.py` | the app is put on the device-idle whitelist, read-only under `--check` | `bin/phone-proxy-battery-whitelist` |
| `test_fix.py` | `phone-fix-apk` copies a stand-in build into the cache and rejects a wrong checksum | `bin/phone-fix-apk` |

### Link, GUI, registry and net

These eight suites are Python now, in `tests/python/phone_link_tests/` (the
`python-tests` check). The table names the module and what it proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_as_root.py` | sudo re-runs the shim that was invoked and keeps the PHONE_* overrides | `lib/python/phone_link/phone.py` |
| `test_cli.py` | the registry covers every script, unknown ids fail, and `run` passes argv and exit status | `bin/phone-link` |
| `test_escalation.py` | one password prompt is reused by sudo's timestamp for the following root actions | `lib/python/phone_link/actions.py` |
| `test_gui_status_stream.py` | the status page's stream parser and row state machine, without GTK | `lib/python/phone_link_gui/status_model.py` |
| `test_net_check.py` | curl, Chrome and Nix each fetch a fresh URL, and each failure is named | `bin/net-check` |
| `test_net_status.py` | the tether interface comes from the route to the phone, not a hard-coded name | `bin/phone-net-status` |
| `test_registry.py` | the rendered shims, COMMANDS map and docs table agree with the actions table, and each drift is caught | `lib/python/phone_link/registry_gen.py` |
| `test_uninstall.py` | the AP, cache and generated profiles are removed in the documented order | `bin/phone-link-uninstall` |

### adb and Wi-Fi

These seven suites are Python now, in
`tests/python/phone_link_tests/test_adb_*.py` and `test_wifi_*.py` (the
`python-tests` check). The table names the module and what it proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_adb_serial.py` | PHONE_SERIAL wins, two devices are an error, and a missing `-s` gets the resolved serial | `lib/python/phone_link/adb.py` |
| `test_adb_mdns.py` | a pinned adbd port is tried first and mDNS rediscovers the wireless-debugging port | `lib/python/phone_link/adb.py` |
| `test_adb_wifi.py` | wireless debugging is enabled through settings/props and one advertised TLS service | `bin/phone-adb-wifi` |
| `test_wifi_connect.py` | a saved network is joined with the passphrase the handler expects | `bin/phone-wifi-connect` |
| `test_wifi_enable.py` | the radio is enabled and polled until it reports on | `bin/phone-wifi-enable` |
| `test_wifi_forget.py` | exactly the named saved network is forgotten | `bin/phone-wifi-forget` |
| `test_wifi_reconnect.py` | the two global Wi-Fi settings are checked, applied and read back | `bin/phone-wifi-reconnect` |

### Tether and unlock

These five suites are Python now, in
`tests/python/phone_link_tests/test_usb_tether_default.py`,
`test_tether_cycle.py`, `test_unlock.py`, `test_usb_tether_check.py` and
`test_reboot_unlock.py` (the `python-tests` check). The table names the module
and what it proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_usb_tether_default.py` | `svc usb setFunctions` is applied, retried and read back | `bin/phone-usb-tether-default` |
| `test_tether_cycle.py` | an unhealthy tether is disabled, unlocked, restored and verified, or reported | `bin/phone-tether-cycle` |
| `test_unlock.py` | the shim forwards the toolkit's statuses 0–5 and `--json`, maps `--check` to `phone-state`, and the real state query exits 3 on two TCP transports with no USB | `bin/phone-unlock`, the `phone-tools` `phone-state` |
| `test_usb_tether_check.py` | host routes and the phone side agree that USB tethering works | `bin/phone-usb-tether-check` |
| `test_reboot_unlock.py` | the shim adds `--unlock` and forwards the toolkit's statuses 0–5 and `--json` | `bin/phone-reboot-unlock` |

### AP and unit helpers

These nine suites are Python now, in
`tests/python/phone_link_tests/test_ap_*.py` and `test_tun_toggle.py` (the
`python-tests` check). The table names the module and what it proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_ap_up.py` | the link-only AP activates without forwarding, preflights the regulatory domain, and nudges the rejoin unit | `bin/phone-ap-up` |
| `test_ap_down.py` | the AP is stopped, the radio is left free, and nothing is joined; a failed stop is reported | `bin/phone-ap-down` |
| `test_ap_create.py` | the profile is created link-only with the secret PSK, and only with the module's DHCP/drop units | `bin/phone-ap-create` |
| `test_ap_delete.py` | `--check` is read-only and `--yes` downs then deletes the profile | `bin/phone-ap-delete` |
| `test_ap_rejoin.py` | a missing station is rejoined through adb, with a throttle and a wait for the station | `lib/python/phone_link/unit/ap_rejoin.py` |
| `test_ap_failopen.py` | a dead tunnel drops the hairpin and leaves the AP drop, without rewriting nft twice | `lib/python/phone_link/unit/ap_failopen.py` |
| `test_ap_fallback.py` | the one 2.4 GHz attempt changes only band/channel/width, records the reason, and waits at boot | `lib/python/phone_link/unit/ap_fallback.py` |
| `test_ap_regdomain.py` | channel 149 is passive-only in country 00 and allowed in DE, for the command and the doctor | `lib/python/phone_link/regdomain.py` |
| `test_tun_toggle.py` | the unit state and the rendered sing-box config follow the TCP probe and the route source | `lib/python/phone_link/unit/tun_toggle.py` |

### Doctor

`phone-doctor` and its repair path run on the Python harness, in
`tests/python/phone_link_tests` (the `python-tests` check). `test_doctor.py`
keeps the shell suite's 48 numbered sections, with its own inventory check, and
the four modules beside it cover context, parallel, stream and fix. The table
names each module and what it proves.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_doctor.py` | the report's checks and verdict, the flake lock and the release notice | `bin/phone-doctor` |
| `test_doctor_context.py` | the secrets parser matches `read_secrets`, the port fallback, the module configuration and the one-time caches | `lib/python/phone_doctor/context.py` |
| `test_doctor_parallel.py` | fast results stream before a slow one, the report order stays canonical, a raised check survives, and `--jobs` parses | `lib/python/phone_doctor/parallel.py` |
| `test_doctor_stream.py` | `--json-stream` flushes section/result/done events, equals `--json`, and forwards `--jobs` | `lib/python/phone_doctor/cli.py` |
| `test_doctor_fix.py` | the doctor's problems become ordered fixes, and one failed fix does not stop the rest | `bin/phone-doctor-fix` |

### Live harness

The live drivers are Python under `tests/live/phone_live/` (#144); the two
`.sh` files there are launchers. Their hermetic coverage is in
`tests/python/phone_link_tests/` and runs as `python-tests`.

| Suite | Proves | Guards |
| --- | --- | --- |
| `test_live_parsers.py` | the self-test's twelve parser/URL/rule values, plus the URL guard, connectivity, station/battery and adb-route checks | `tests/live/phone_live/parse.py`, `doctor_fix.py` |
| `test_live_hairpin.py` | the removed shell suite's thirty assertions: self-test, dry-run plan and evidence default, read-only check, before/after table, usage, captured start | `tests/live/phone_live/hairpin.py`, `evidence.py` |
| `test_live_doctor_fix.py` | the repair harness's refusals: help without root, root guard, daily-package refusal, missing doctor/fixer, no phone | `tests/live/phone_live/doctor_fix.py` |

### Module and live

| Target | Proves | Guards |
| --- | --- | --- |
| `module` check (`tests/module`) | the NixOS module's generated config and units | `modules/phone-link.nix` |
| `tests/live/doctor-fix-proxy.sh` | the doctor's repair against a real phone (sudo, USB tether; not in CI); the driver is `phone_live.doctor_fix` | `bin/phone-doctor-fix` |
| `tests/live/hairpin-measure.sh` | the AP hairpin measurement on real hardware (not in CI); the driver is `phone_live.hairpin` | `lib/python/phone_link/unit/ap_failopen.py` |

A new suite goes under `tests/python/phone_link_tests/`, beside the module for
its command group. Adding a case is covered below; the shell skeleton is only
for a shell suite an issue justifies.

## Commands

```sh
# The shell-suite runner: prints 0 suites today, and picks up a new one.
./tests/run
./tests/run --list                 # nothing to list

# The Python suite, a module per process, four at a time.
python3 tests/python/run.py --jobs 4

# One Python module, or a selection of modules.
python3 -m unittest tests.python.phone_link_tests.test_doctor
python3 -m unittest tests.python.phone_link_tests.test_live_hairpin
python3 tests/python/run.py 'test_live_*'

# The cheap set before a push: format, shellcheck, python, python-lint,
# python-tests, module, script.
bash tests/check.sh fast

# The same build, keeping per-suite times in result-checks/timings.csv and
# printing each suite beside its last measurement.
bash tests/check-timings.sh

# The live doctor repair. Root, a phone and a USB tether; see below.
sudo tests/live/doctor-fix-proxy.sh
```

`tests/run` prints each suite's own output, then `PASS`/`FAIL` and its seconds,
and exits non-zero if any suite failed. `--parallel N` keeps N suites in flight
and still prints in suite order. `--timings` adds a slowest-first table;
`--timings-file FILE` (or `PHONE_RUN_TIMINGS=FILE`) writes the
`suite,part,ms` rows the flake check publishes, folding in a suite's own
`PHONE_TEST_TIMINGS` rows.

`tests/python/run.py` is the Python side: it runs each module as its own
process, `--jobs` at a time (default one per CPU), prints the modules in
discovery order, and exits non-zero naming every module that failed. A pattern
filters modules the way `tests/run` filters suites. `--jobs 1` is the serial
order, for a comparison; `PHONE_TEST_JOBS` does the same as `--jobs`.

`bash tests/check-timings.sh` writes one `total` row per suite, plus any rows a
suite reports itself through `PHONE_TEST_TIMINGS`. A suite that stops appearing
in `timings.csv` is a suite the glob stopped finding.

## The shared harness

`tests/lib/harness.sh` is sourced, never executed. Sourcing it prints nothing,
changes no shell option and installs no trap. It is bash and coreutils only.

```sh
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib/harness.sh"
suite
stub nmcli
answer nmcli <<'EOF'
case "$*" in
  "-t -f NAME con show") cat "$LOG/names" ;;
esac
EOF
```

| Helper | Use |
| --- | --- |
| `ok DESCRIPTION` | record a passing assertion |
| `bad DESCRIPTION [DETAIL]` | record a failure, with captured output as the detail |
| `finish` | print `N passed, M failed` and exit non-zero if any failed |
| `suite [TMPVAR]` | create the temp directory, export `LOG`/`STUBS`/`HOME`, put the stubs first on `PATH`, trap cleanup and locate `ROOT` |
| `stub NAME [DIR]` | write a stub that logs its argv to `LOG/NAME.log` and answers through `DIR/.NAME.answer` |
| `answer NAME [FILE]` | write that answer from stdin (or FILE); it runs with the original argv |
| `stub_adb [DIR]` | the common device/install/shell/dumpsys adb stub |
| `stub_cmd NAME [DIR]` | write a wholly suite-specific stub from stdin |

`suite` takes `--log DIR`, `--stubs DIR`, `--home DIR` and `--no-home`; a
relative DIR is under the temporary directory, so a suite that wants `WORK` as
its log root and `WORK/stub` on `PATH` writes `suite WORK --log . --stubs stub`.
`ROOT` is the checkout root; `suite` locates it from the suite's own path when
the suite has not set it.

Every stub has one call log. `stub adb` logs to `$LOG/adb.log`; `stub iw` to
`$LOG/iw.log`; and so on. An answer only decides what to print and which status
to return. `stub adb` also honours `answer adb`, for a suite that needs a
different phone, while still writing the one log. Its built-in knobs are
documented in the file: `ADB_SERIAL`, `ADB_STUB_DEVICES`, `ADB_STUB_ABSENT`,
`ADB_STUB_VERSION`, `ADB_STUB_BAD_SIG` and `ADB_STUB_SHELL`.

Prefer `suite` over `TMP=$(mktemp -d)`: it is where the trap lives. Do not roll
a local `mktemp`, `trap`, `chmod +x` or `PATH` block; a suite with a genuinely
unique need may keep a small local addition, not the whole scaffold.

## New shell suite skeleton

A new suite is normally a Python module under `tests/python/phone_link_tests/`;
this skeleton is for the exceptional shell suite that an issue justifies. It is
under 30 lines to the first assertion. Copy it to
`tests/phone-example.test.sh` and replace the command and first case. No stub
is declared until the suite needs one.

```sh
#!/usr/bin/env bash
# Hermetic tests for bin/phone-example: stub adb, no phone, no network.
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
SCRIPT=$ROOT/bin/phone-example

. "$ROOT/tests/lib/harness.sh"
suite
stub adb

run() {
  "$BASH_BIN" "$SCRIPT" "$@" >"$LOG/out" 2>&1
}

# 1. What the first case proves.
if run --check; then ok "--check exits 0"; else bad "--check exits 0" "$(cat "$LOG/out")"; fi

finish
```

## Migrating a suite

1. Source the harness after `ROOT` is known and replace `mktemp`/`trap` and the
   `LOG`/`STUBS`/`HOME`/`PATH`/`mkdir` block with `suite`.
2. Delete the local `pass`/`fail`, `ok` and `bad`; replace the final count and
   `[ "$fail" -eq 0 ]` with `finish`.
3. Replace each `cat >"$STUBS/name"` stub with `stub name` + `answer name`;
   keep the case body and drop its shebang and logging, because the stub logs.
4. Replace the adb stub with `stub_adb` when it has the common shape, or keep
   it as `answer adb` when the phone behaviour is the point.
5. Do not change an assertion, its description, or what it proves. Run the
   suite before and after and diff the `ok` lines and exit status.
6. `shellcheck -S warning tests/<suite>.test.sh tests/lib/harness.sh tests/run`.

## Live tests

`tests/live/doctor-fix-proxy.sh` is the real-phone test of the doctor's repair.
The `.sh` file is a launcher; the run is `tests/live/phone_live/doctor_fix.py`.
It is not part of `nix flake check`, and its `python-tests` module only exercises
the refusals.

- **Run it with `sudo`**: it reads the root-only secrets and changes the AP.
- **Preconditions**: a phone attached over adb on a route that does not depend
  on the AP, a USB tether so the proxy can answer while the AP is down, and the
  app's checkout built once (`PHONE_PROXY_APP`, default `../phone-link-proxy`)
  or an APK in `PHONE_PROXY_APK`.
- **Cost**: it runs the test package (`org.phonelink.proxy.test`, port 18080),
  so the daily app's saved proxies, listener and port are left alone. It is
  still destructive: the test app's data is lost and the AP is dropped until
  the fixer restores it. Nothing is downloaded; the repair installs a file that
  is already in the checkout.

`tests/live/hairpin-measure.sh` measures the AP hairpin. Its launcher runs
`tests/live/phone_live/hairpin.py`; the hermetic coverage is
`tests/python/phone_link_tests/test_live_hairpin.py` and `test_live_parsers.py`.
Run the live script directly only when the measurement is the point. Its
settings come from `phone_link.config` (the same `/etc/phone-link/env` the
commands read), so `tests/live/lib/phone-net.sh` is gone.
