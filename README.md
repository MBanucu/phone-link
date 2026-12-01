# phone-link

Nix flake with scripts and a NixOS module for using an unrooted Android phone as
the laptop's internet uplink and as an adb target over Wi-Fi, without a USB
cable.

**Start here:** [`docs/architecture.md`](docs/architecture.md) maps the layers,
the first file to open for each task, and the units the module options create.

- `packages.<system>.phone-link` — the diagnostic/control scripts, with every
  runtime tool wrapped onto their `PATH`
- `packages.<system>.phone-link-gui` — the GTK4/libadwaita control panel
- `nixosModules.default` — the tunnel, the declarative access-point profile and
  its firewall holes
- `devShells.default`, `formatter`, `checks`
- the proxy app itself is not here any more: it is
  [`MBanucu/phone-link-proxy`](https://github.com/MBanucu/phone-link-proxy),
  with its own flake, tests, release workflow and store metadata, and
  `phone-proxy-install` fetches its releases

## Install the module

```nix
# flake.nix
{
  inputs.phone-link.url = "github:MBanucu/phone-link";

  outputs = { self, nixpkgs, phone-link, ... }: {
    nixosConfigurations.nixos = nixpkgs.lib.nixosSystem {
      modules = [
        phone-link.nixosModules.default
        {
          environment.systemPackages = [
            phone-link.packages.${pkgs.system}.phone-link
          ];

          phoneLink = {
            enable = true;
            ap.enable = true;
            apInterface = "wlp110s0";
            proxyHost = "192.168.77.232";
            secretsFile = "/etc/nixos/phone-socks-secrets";
          };
        }
      ];
    };
  };
}
```

`version` in `flake.nix` is this repository's version; the proxy version is
whatever the phone reports, or the latest release of the proxy app. Pin a
reviewed tag or revision in the input URL to stay on it; the bare URL tracks
`main`. The module declares the tunnel and the AP but installs no packages, so
without the `environment.systemPackages` line there is no `phone-ap-up`,
`phone-doctor` or `phone-proxy-*` on the machine. It never starts the tunnel at
boot: a 5 s probe keeps `phone-tun` running only while the proxy answers, so a
missing phone or a stopped proxy app cannot blackhole traffic. The pinning
detail and the one-time setup are in
[operations](docs/operations.md#install-the-module).

The access point is local to this laptop: `phoneLink.ap.enable` declares the
profile, its DHCP server and the forward drop. The chosen topology, the hairpin
that keeps the AP validated, and the rejected alternatives are in
[ap-topology](docs/ap-topology.md).

A 5 GHz AP needs a regulatory country even when the laptop has not joined a
Wi-Fi network as a client: a fresh boot stays in `country 00`, where channel 149
is passive-scan only and wpa_supplicant cannot start AP mode. Set
`phoneLink.ap.country = "DE"` (your country) to add
`cfg80211.ieee80211_regdom=DE` to the kernel command line; it applies on the
next boot, and `iw reg set DE` changes the running domain now. Without it,
`phone-ap-up` refuses a channel the domain does not allow instead of waiting
for the supplicant timeout, and `phone-doctor` reports `ap channel`.

A 5 GHz AP can also fail for reasons the country does not explain: a stale
wpa_supplicant state, a driver that refuses the channel, or a card that cannot
beacon there. `phoneLink.ap.fallback.enable = true` keeps a link instead of
leaving the phone with none: `phone-ap-up` tries 2.4 GHz channel 1 at 20 MHz
once after the 5 GHz attempt fails, and with `ap.autoconnect` a boot unit makes
the same one attempt after `ap.fallback.delay` seconds (`30` by default). The
declared 5 GHz profile is not rewritten, so the next boot — or `phone-ap-down`,
which restores it — tries 5 GHz again. This is availability, not throughput:
2.4 GHz is limited to 40 MHz and is slower. Set `ap.fallback.channel` to 6 or
11 if 1 is crowded, and keep `ap.band = "a"`; the fallback is local-role only.

## Three commands

```sh
phone-net-status   # links, routes, resolver, proxy probes, adb transports, phone state
phone-doctor       # every required condition; exits non-zero if one is unmet
sudo phone-ap-up   # activate the AP profile
```

Unlock and reboot come from the shared
[`phone-tools`](https://github.com/MBanucu/phone-link-tools) package, pinned by
this flake: `phone-unlock` reads `$PHONE_PIN` or the `PHONE_PIN=` line in
`$PHONE_SECRETS` (default `/etc/nixos/phone-socks-secrets`) and deliberately
has no `--pin` argument. The same package backs `phone-reboot-unlock` and the
lock state `phone-doctor` reports; `phone-unlock --check` is its `phone-state`
query.

From a checkout, `nix run` runs `phone-net-status`, `nix build` writes the
scripts to `./result/bin/`, and `nix develop` is a shell with the scripts and
their tools. `nix run .#gui` opens the panel; its Status page reads
`phone-doctor --json-stream`, so a re-check keeps the rows on screen and fills
each one in as its result arrives. Every other command and flag is in
[scripts](docs/scripts.md).

## Checks

`bash tests/check.sh fast` runs format, shellcheck, python, python-lint,
python-tests, module and script in order before a push. `nix flake check` is
the gate, and `bash tests/check.sh all` runs exactly that; `bash tests/check.sh
--list` names every target.

## Documentation

- [docs/architecture.md](docs/architecture.md) — the layers, the first file for
  each task, and the units each option group creates
- [docs/options.md](docs/options.md) — every module option and its default
- [docs/scripts.md](docs/scripts.md) — every command, the GUI and the
  screenshots runbook
- [docs/commands.md](docs/commands.md) — the shell/Python split and the recipe
  for adding a command
- [docs/checks.md](docs/checks.md) — what each `checks.*` target proves and the
  timing history
- [docs/operations.md](docs/operations.md) — install detail, the laptop AP,
  one-time setup, uninstall and troubleshooting
- [docs/ap-topology.md](docs/ap-topology.md) — the chosen topology and the
  rejected alternatives
- [docs/phone-network.md](docs/phone-network.md) — measured behaviour, evidence
  and the traps
- [docs/hairpin-measure.md](docs/hairpin-measure.md) — the before/after runbook
  for the AP hairpin (#47)
- [docs/proxy-boundary.md](docs/proxy-boundary.md) — which repository owns the
  app contract, build, install and live harnesses, and the change order
- [CHANGELOG.md](CHANGELOG.md) — released changes, Keep a Changelog format
