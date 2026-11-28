{ pkgs, fixtures }:
let
  inherit (fixtures)
    on
    relayOn
    fallbackOn
    apOn
    apHairpin
    apFallback
    tunnelConfig
    ;
in
pkgs.runCommand "phone-link-module-check" { } ''
  grep -q '"server": "@PHONE_SOCKS_HOST@"' ${tunnelConfig}
  grep -q '"server_port": "@PHONE_SOCKS_PORT@"' ${tunnelConfig}
  grep -q '"interface_name": "phone-tun"' ${tunnelConfig}
  grep -q '"password": "@PHONE_SOCKS_PASS@"' ${tunnelConfig}
  grep -qF 'sing-box run -c /run/phone-tun/config.json' \
    ${pkgs.writeText "phone-tun-exec-start" on.systemd.services.phone-tun.serviceConfig.ExecStart}
  # The port is not baked into the units: each one reads the file the
  # panel writes, with phoneLink.proxyPort as its fallback.
  grep -qF '/run/phone-link/proxy-port' \
    ${on.systemd.services.phone-tun.serviceConfig.ExecStartPre}
  grep -qF 'PHONE_TUN_PORT_FILE=/run/phone-link/proxy-port' \
    ${on.systemd.services.phone-tun-toggle.serviceConfig.ExecStart}
  grep -qF 'PHONE_TUN_FALLBACK_PORT=1081' \
    ${on.systemd.services.phone-tun-toggle.serviceConfig.ExecStart}
  grep -qF '/run/phone-link/proxy-port 1080' \
    ${relayOn.systemd.services.phone-socks-relay.serviceConfig.ExecStart}
  # The relay starts gost from a root-only config rendered at start, not from
  # an -F URL: the SOCKS password is not in the generated argv (and therefore
  # not in /proc/<pid>/cmdline).  The store template carries placeholders only.
  relay=${relayOn.systemd.services.phone-socks-relay.serviceConfig.ExecStart}
  grep -qF -- '-C /run/phone-link/gost.json' "$relay"
  grep -qF 'phone-gost-config.py' "$relay"
  ! grep -qF 'PHONE_SOCKS_PASS' "$relay"
  ! grep -qF -- '-F ' "$relay"
  ! grep -qF 'socks5://' "$relay"
  template=$(grep -oE '/nix/store/[0-9a-z]+-phone-gost\.json' "$relay")
  test -n "$template"
  grep -qF '@PHONE_SOCKS_PASS@' "$template"
  ! grep -qF 'socks5://' "$template"
  grep -qF '127.0.0.1:1081' "$template"
  grep -qF '127.0.0.1:1082' "$template"
  # The toggle probes in declared order and records the winner for
  # phone-tun-config and the relay.
  toggle=${fallbackOn.systemd.services.phone-tun-toggle.serviceConfig.ExecStart}
  grep -qF '/run/phone-link/proxy-host' "$toggle"
  grep -qF "PHONE_TUN_HOSTS='10.9.9.9 10.23.190.38 10.9.9.8'" "$toggle"
  grep -qF 'phone-tun.service' "$toggle"
  # The rejoin watchdog binds the configured SSID and the runtime
  # throttle file; adb comes from its PATH, not an absolute path.
  rejoin=${apOn.systemd.services.phone-link-ap-rejoin.serviceConfig.ExecStart}
  grep -qF 'PHONE_AP_SSID=TestLink' "$rejoin"
  grep -qF 'PHONE_AP_REJOIN_STATE=/run/phone-link/ap-rejoin.last' "$rejoin"
  grep -qF 'android-tools' "$rejoin"
  grep -qF 'python3 -m phone_link.unit.ap_rejoin' "$rejoin"
  ! grep -qF 'phone-ap-rejoin.sh' "$rejoin"
  # The 2.4 GHz fallback is installed as the executable /etc tool that
  # phone-ap-up calls, and the boot unit runs the same Python module.
  fallback=${apFallback.systemd.services.phone-link-ap-fallback.serviceConfig.ExecStart}
  grep -qF 'python3 -m phone_link.unit.ap_fallback' "$fallback"
  ! grep -qF 'phone-ap-fallback.sh' "$fallback"
  fallback_tool=${apFallback.environment.etc."phone-link/ap-fallback.sh".source}
  test -x "$fallback_tool"
  grep -qF 'python3 -m phone_link.unit.ap_fallback' "$fallback_tool"
  # The fail-open watchdog keeps the hairpin/rules exports and runs the Python
  # module; the deleted shell helper is nowhere in the hook.
  failopen=${apHairpin.systemd.services.phone-link-ap-failopen.serviceConfig.ExecStart}
  grep -qF 'PHONE_AP_CLIENT=192.168.77.232' "$failopen"
  grep -qF 'PHONE_AP_HAIRPIN_RULES=/nix/store/' "$failopen"
  grep -qF 'PHONE_AP_NOFORWARD_RULES=/nix/store/' "$failopen"
  grep -qF 'python3 -m phone_link.unit.ap_failopen' "$failopen"
  ! grep -qF 'phone-ap-failopen.sh' "$failopen"
  # The hairpin ruleset is exactly what the unit loads: the accept
  # comes before the drop, and the NAT is a separate scoped table.
  hairpin=${pkgs.writeText "phone-link-ap-hairpin.nft" apHairpin.phoneLink.ap.ruleset}
  grep -qF 'iifname "wlp110s0" ip saddr 192.168.77.232 accept' "$hairpin"
  grep -qF 'iifname "wlp110s0" drop' "$hairpin"
  grep -qF 'table ip phone_link_hairpin' "$hairpin"
  grep -qF 'oifname "phone-tun" ip saddr 192.168.77.232 masquerade' "$hairpin"
  accept_line=$(grep -nF 'ip saddr 192.168.77.232 accept' "$hairpin" | cut -d: -f1)
  drop_line=$(grep -nF 'iifname "wlp110s0" drop' "$hairpin" | cut -d: -f1)
  test -n "$accept_line" -a -n "$drop_line" -a "$accept_line" -lt "$drop_line"
  # DNS needs no ip rule: rule 9001 already sends the forwarded
  # packet into table 2022/phone-tun (measured with
  # `ip route get 1.1.1.1 from 192.168.77.232 iif wlp110s0`), and
  # sing-box's hijack-dns answers port 53 there.  The DHCP DNS
  # option and the hijack are the whole DNS path.
  grep -q '"action": "hijack-dns"' ${tunnelConfig}
  grep -q '"type": "https"' ${tunnelConfig}
  touch $out
''
