# Architecture: start here

This page maps a task to the file to open first and the check that proves the
change. It names paths, options and units, never line numbers. Defaults and
flags live in the [options page](options.md), not here.

## Layers

```text
flake.nix  →  modules/*.nix  →  lib/python/*  →  bin/*  →  tests/  →  docs/
```

- `flake.nix` — the only entry point: `packages`, `nixosModules` (its `default`
  imports both modules below), `checks`, `apps`, `devShells` and `formatter`.
- `modules/` — `phone-link/` declares the options, systemd units and the
  generated sing-box config; `options/` holds one file per option group,
  `config/` one file per group of units or generated configuration, and
  `derived.nix` the values both sides share. `phone-link-failopen.nix` adds the
  fail-open watchdog. Neither contains a shell implementation.
- `lib/` — `python/phone_link/` is the action registry and the command bodies,
  one module per feature under `commands/` (`adb`, `wifi`, `usb`, `ap`,
  `tunnel`, `repair`, `install`, `proxy`; shared helpers in `common`),
  `python/phone_doctor/` the checker (one module per symptom group),
  `python/phone_link_gui/` the GTK4 panel, and `python/phone_link/unit/` the
  decisions the systemd units run (tunnel toggle, AP rejoin, 2.4 GHz fallback,
  hairpin fail-open). `tests/live/phone_live/` is the Python live harness; its
  two `.sh` files are launchers. Nothing under `lib/` is shell. The unlock,
  reboot and keyguard mechanism is not here: it is the pinned `phone-tools`
  package, called through `exec` shims.
- `bin/` — one shim per command. A Python-action shim only resolves
  `PYTHONPATH` and hands over to `phone_link.commands`; an `exec` shim hands
  over to the `phone-tools` command (and maps `phone-unlock --check` to
  `phone-state`). The implementation is never here.
- `pyproject.toml` — tooling and the runtime dependency pin, no build: the ruff
  rule set (the default `E4`/`E7`/`E9`/`F` plus the GI import exception),
  mypy's paths and `ignore_missing_imports`, read by the `python-lint` check,
  and `phone-tools==0.1.4`, the same release the flake packages for the Nix
  closure. The packages are imported through `PYTHONPATH`, never installed from
  a wheel.
- `tests/` — `tests/python/phone_link_tests/` holds the ported suites and runs
  as the `python-tests` check; `tests/live/` is the Python live harness, whose
  launchers are the only shell left there and whose pure parts are tested by
  `test_live_*` modules. No shell suite remains, so `script` runs the empty
  runner; nothing under `tests/live/phone_live/` is part of `nix flake check`.
- `docs/` — this map, `options.md`, `scripts.md`, `commands.md`, `checks.md`,
  `operations.md`, `phone-network.md` (measured behaviour and traps) and
  `hairpin-measure.md` (the live runbook).

## I want to…

| Task | First file | Test to run |
|---|---|---|
| Change the tunnel | `modules/phone-link/config/tunnel.nix` (`phone-tun`, `phone-tun-toggle`) and `modules/phone-link/derived.nix` (generated config) | `nix build .#checks.x86_64-linux.module` and `python3 -m unittest tests.python.phone_link_tests.test_tun_toggle` |
| Change the AP profile | `modules/phone-link/config/networkmanager.nix` (`networking.networkmanager.ensureProfiles`); the imperative path is `lib/python/phone_link/commands/ap.py` | `nix build .#checks.x86_64-linux.module` and `python3 -m unittest tests.python.phone_link_tests.test_ap_create` |
| Change the hairpin or fail-open | `modules/phone-link/options/ap.nix` (`ap.uplink`, the `ap.*Rules` values) and `derived.nix` (the rulesets); `modules/phone-link-failopen.nix` + `lib/python/phone_link/unit/ap_failopen.py` for the watchdog | `nix build .#checks.x86_64-linux.module` and `python3 -m unittest tests.python.phone_link_tests.test_ap_failopen` |
| Change or add a command | `lib/python/phone_link/commands/<group>.py`, then one `Action` in `actions.py` (its `module:function` or `exec` command, usage, docs row and flags); `registry_gen --write` writes the shim, `COMMANDS` entry and docs row. Full recipe in [commands](commands.md) | the module that covers it under `tests/python/phone_link_tests/`, plus `nix build .#checks.x86_64-linux.registry` |
| Change unlock, reboot or the lock-state read | the pinned `phone-tools` package, then the `exec` entries for `phone-unlock`/`phone-reboot-unlock` in `actions.py`; this repo keeps only the shims and the `$PHONE_SECRETS` path | `test_unlock` and `test_reboot_unlock` under `tests/python/phone_link_tests/`, plus `nix build .#checks.x86_64-linux.python-tests` |
| Change a module option | `modules/phone-link/options/<group>.nix` (or `options/ap.nix` for `ap.*` and its rulesets); document it in the [options table](options.md) | `nix build .#checks.x86_64-linux.module` |
| Add or change a test | a module under `tests/python/phone_link_tests/`; `test_doctor.py` also needs its `CASES` row and assertion count | the module itself with `python3 -m unittest tests.python.phone_link_tests.test_<name>`; then `bash tests/check.sh fast` for the cheap set |
| Change the GUI | `lib/python/phone_link_gui/app.py` (pages beside it); argv still comes from `lib/python/phone_link/actions.py` | `nix build .#checks.x86_64-linux.gui` and `.#checks.x86_64-linux.gui-registry` |
| Change the proxy install | `lib/python/phone_link/commands/install.py` (`phone_proxy_install`); the app itself is `MBanucu/phone-link-proxy` | `python3 -m unittest tests.python.phone_link_tests.test_proxy_install` |
| Change the live harness | `tests/live/phone_live/` (parsers, evidence, drivers); the `.sh` files are launchers only | `python3 -m unittest tests.python.phone_link_tests.test_live_hairpin` and `test_live_parsers`; the live run is a maintenance window, never CI |

[`nix build .#checks.x86_64-linux.format`](checks.md) guards the Nix files,
[`shellcheck`](checks.md) guards `bin/` and every `*.sh` under `tests/`,
[`python`](checks.md) compiles `lib/python/`, and
[`python-lint`](checks.md) runs ruff and mypy over it against `pyproject.toml`.
Every ported suite, including the live harness's hermetic `test_live_*`
modules, runs through the `python-tests` check inside `nix flake check`;
`script` is the empty shell runner today. [checks.md](checks.md) has the full
table and how to run one target.

## Add a case to the Python doctor suite

`tests/python/phone_link_tests/test_doctor.py` holds one test method per
numbered section of the shell suite it replaced. To add a case: write
`test_case_NN_*`, use `self.sandbox` (the fixtures come from
`fixtures.fresh_state`) and the `assert_*` helpers on the run it returns, then
add a `ShellCase` row to `CASES` with the section label and how many assertions
it makes. Run one with
`python3 -m unittest discover -s tests/python -t . -k test_case_NN`; the
`test_case_inventory` case fails if a method has no row, or if the declared
counts no longer total 179.

## Module layout

`modules/phone-link/` is split by responsibility, not by line count:

| Path | Holds |
|---|---|
| `default.nix` | the imports; the module the flake exposes |
| `derived.nix` | values shared by options and units: runtime paths, generated sing-box config, unit scripts, nftables rulesets |
| `options/tunnel.nix` | `enable`, `interfaceName`, `tunAddress`, `logLevel`, `manageResolver`, `configFile` |
| `options/proxy.nix` | `proxyHost`, `proxyHosts`, `effectiveProxyHosts`, `proxyPort`, `enableRelay`, `relaySocksPort`, `relayHttpPort` |
| `options/ap.nix` | `apInterface`, `ap.*` including the read-only rule values, `openApFirewall` |
| `options/secrets.nix` | `proxyUser`, `secretsFile` |
| `options/packaging.nix` | `cacheProxyApk` |
| `config/base.nix` | `ap.country` kernel parameter and the assertions |
| `config/tunnel.nix` | `phone-tun.service`, `phone-tun-toggle.service` + `.timer`, tmpfiles and `/etc/phone-link/env` |
| `config/networkmanager.nix` | the AP profile, its migration `preStart` and `/etc/phone-link/ap-profile` |
| `config/ap-dhcp.nix` | `phone-link-ap-dhcp.service` and the hairpin's `ip_forward` |
| `config/firewall.nix` | `phone-link-ap-noforward.service` and the DHCP firewall hole |
| `config/rejoin.nix` | `phone-link-ap-rejoin.service` + `.timer` |
| `config/relay.nix` | `phone-socks-relay.service` |
| `config/resolver.nix` | `/etc/resolv.conf` and resolver pinning |
| `config/packaging.nix` | `system.activationScripts.phone-apk-cache` |

`phone-link-failopen.nix` stays a separate top-level module; the flake imports
it next to `phone-link/` for `nixosModules.default` and
`nixosModules.phone-link`.

## Module options and the units they create

All option defaults and descriptions are in the [options table](options.md).

| Group | Options | Units and generated files |
|---|---|---|
| Tunnel | `enable`, `proxyHost`, `proxyHosts`, `proxyPort`, `proxyUser`, `interfaceName`, `tunAddress`, `logLevel`, `manageResolver`, `enableRelay`, `relaySocksPort`, `relayHttpPort` | `phone-tun.service`, `phone-tun-toggle.service` + `.timer`, `phone-socks-relay.service` (with `enableRelay`); `/etc/phone-link/env` and the `/run/phone-link` tmpfiles — in `modules/phone-link/config/tunnel.nix` and `config/relay.nix` |
| AP | `apInterface`, `ap.*`, `openApFirewall` | the `NetworkManager-ensure-profiles` AP profile, `phone-link-ap-dhcp.service`, `phone-link-ap-noforward.service`, the DHCP firewall hole and `phone-link-ap-rejoin.service` + `.timer` — in `modules/phone-link/config/networkmanager.nix`, `ap-dhcp.nix`, `firewall.nix` and `rejoin.nix` |
| Fail-open | `apFailOpen.enable`, `apFailOpen.client`, `apFailOpen.grace`, `apFailOpen.throttle`, `apFailOpen.nat` | `phone-link-ap-failopen.service` + `.timer` — in `modules/phone-link-failopen.nix` |
| Packaging | `cacheProxyApk` | `system.activationScripts.phone-apk-cache` (an activation script, not a unit) — in `modules/phone-link/config/packaging.nix` |
| Secrets | `secretsFile`, `proxyUser` | no unit of its own: the file is the `EnvironmentFile` of `phone-tun`, `phone-socks-relay` and `phone-link-ap-rejoin`, and supplies the AP profile's PSK placeholder — options in `modules/phone-link/options/secrets.nix` |

`configFile`, `effectiveProxyHosts` and `ap.noForwardRules` / `forwardRules` /
`hairpinRules` / `ruleset` are read-only generated values, not settings.

## `result*` at the repo root

- `result`, `result-script`, `result-checks`, `result-live`, … are what
  `nix build -o` leaves behind. A symlink such as `result` points into the Nix
  store, is disposable, and is recreated by the next build; `result-checks/` and
  `result-live/` are real directories.
- `result-checks/timings.csv` is the append-only suite-time history:
  `tests/check-timings.sh` appends one run's rows and compares the next build
  against the previous one. It is not a build output.
- The [checks page](checks.md) describes the same run-keyed history for live
  runs as `result-live/timings.csv`; live harnesses also keep per-run evidence
  under `result-live/` (for example `hairpin-*` from
  `tests/live/hairpin-measure.sh`).
- `.gitignore` covers the whole family with `result-*`. The symlinks can be
  rebuilt; the timing history cannot, so do not commit or delete it.

## Read next

- [README](../README.md) — what it is, the short install and the three commands.
- [docs/options.md](options.md) — every module option and its default; the
  module is authoritative.
- [docs/scripts.md](scripts.md) — every command, the GUI and the screenshots
  runbook.
- [docs/commands.md](commands.md) — the shell/Python split, the action table and
  the exact files a new command touches.
- [docs/checks.md](checks.md) — what each target proves, how to run one and the
  timing history.
- [docs/operations.md](operations.md) — install detail, the laptop AP,
  one-time setup, uninstall and troubleshooting.
- [docs/phone-network.md](phone-network.md) — measured topology, DNS and the
  traps that cost time.
- [docs/ap-topology.md](ap-topology.md) — the chosen topology and the rejected
  alternatives.
- [docs/hairpin-measure.md](hairpin-measure.md) — the before/after live runbook.
- [docs/proxy-boundary.md](proxy-boundary.md) — which repository owns the app
  contract, build, install and live harnesses, and the change order.
- [AGENTS.md](../AGENTS.md) — the repository rules and the wishlist workflow.
- [MBanucu/phone-link-proxy](https://github.com/MBanucu/phone-link-proxy) — the
  proxy app, its adb contract, its tests and its releases.
