# The AP topology: laptop-hosted, phone as client

**Decision:** the laptop hosts the access point `PhoneLink`, the phone joins it
as a Wi-Fi client, and the phone's proxy carries the laptop's traffic to
cellular. The AP is kept validated by the hairpin (`ap.uplink = "tunnel"`),
which sends the phone's own traffic through `phone-tun` so Android's
connectivity check succeeds and Android does not drop a no-internet AP. There
is no second supported topology.

This records the answer to #134, part of #135. The alternatives were closed as
not planned: [external always-on AP](#external-always-on-ap-37),
[phone hotspot](#phone-hotspot-38) and
[cellular overlay](#cellular-overlay-40).

## The shape

```
phone   wlan0      192.168.77.232   client of PhoneLink
laptop  wlp110s0   192.168.77.1     AP and DHCP, 5 GHz channel 149/80 MHz
        phone-tun                  the laptop's uplink
        proxy      192.168.77.232:1080   the tunnel's exit, cellular in the app
```

- **The laptop runs the AP.** `phoneLink.ap.enable` declares the `phonelink`
  NetworkManager profile, its address and its DHCP server. The module owns it;
  there is no role option.
- **The phone is the client.** It joins `PhoneLink` at the reserved address.
  That association is what lets the app's listener open (it is gated on the
  configured SSID) and what gives wireless debugging a link.
- **The laptop's uplink is the phone's proxy.** `phone-tun` reaches the SOCKS
  listener on the AP link, and the app opens that traffic on an explicit
  cellular request rather than on the phone's default network. The AP is not an
  internet-sharing hotspot.
- **The hairpin keeps the AP validated.** With `ap.uplink = "tunnel"` the
  phone's own traffic is accepted into the tunnel, so Android sees a working
  connection instead of a no-internet network.

The single radio forces the shape: the card cannot be an AP and a client on
different channels, so an AP-mode laptop has no client link of its own and
`phone-tun` is its only way out. The app's SSID gate and the module's forward
drop then assume the phone is the client of this laptop's AP. Every measurement
of the link, the proxy and the failure modes is in
[phone-network](phone-network.md).

### The phone drops a no-internet AP: the hairpin is the answer

An AP with no uplink fails Android's connectivity check. The phone keeps mobile
data as its default, then marks the saved network no-internet and temporarily
disables auto-join (#33), so a link-only AP does not stay associated on its own.

`phoneLink.ap.uplink = "tunnel"` is the chosen answer. It accepts forwarding
from the one client in `ap.forwardClient` (the phone's reservation), advertises
the AP address and `ap.uplinkDns` over DHCP, and masquerades that client into
`phone-tun`; every other AP source is still dropped. Android's probe therefore
leaves over the AP, enters the tunnel, and is answered through the proxy:
`PhoneLink` is validated and stays associated. The module default remains
`uplink = "none"`, the link-only AP; `"tunnel"` is the validated form of the
same topology. The packet path, the DNS hijack and the double crossing of the
AP link are in
[the hairpin section of phone-network](phone-network.md#the-ap-hairpin-apuplink--tunnel).

A validated AP takes the phone's default route, so a dead tunnel would be a
blackhole. `phoneLink.apFailOpen.enable` defaults to true with the hairpin: it
removes the hairpin when `phone-tun` is unhealthy and restores it after the
tunnel has been healthy again, so Android falls back to cellular. The checks
and the timing are in
[failing open](operations.md#failing-open-when-the-tunnel-is-down).

### A laptop reboot is an AP reboot

The AP disappears with the laptop, so the phone loses the association. When the
AP comes back, the hairpin makes the link validated again and the phone can
rejoin; until then Android may have disabled auto-join for the saved network
(#33). With USB adb the rejoin watchdog narrows that to seconds; without it the
phone returns when Android's temporary-disable window expires. This is the
trade the project accepts: one radio, no always-on extra access point. The
recovery path is in
[rejoining the AP after a restart](operations.md#rejoining-the-ap-after-a-restart).

## Rejected alternatives

### External always-on AP (#37)

An AP on another host would survive a laptop reboot, but it changes the
topology the project is built around: the laptop becomes a client, it needs a
second radio or Ethernet, and `phone-tun`, the app's SSID gate and the hairpin
all assume this laptop owns the AP. The extra hardware buys only the reboot
case, which the rejoin watchdog covers. [#37](https://github.com/MBanucu/phone-link/issues/37)
is closed as not planned; #132 removed the module's implemented external role. A
manual external AP is still possible by leaving `phoneLink.ap` off, but the
module will not own or advertise it.

### Phone hotspot (#38)

The phone cannot be a hotspot and a Wi-Fi client at once, so the laptop would
join the phone and the phone would stop being an AP client — no wireless
debugging link and no listener, because the app gates on the laptop AP's SSID.
Tethering also bypasses the proxy, which is the only uplink this setup trusts,
and a second supported topology would double the app's network gates, the
tunnel assumptions and the doctor's checks for a fallback the project does not
need. [#38](https://github.com/MBanucu/phone-link/issues/38) is closed as not
planned. The no-USB recovery it aimed at is covered by the hairpin, the rejoin
watchdog and the fail-open guard.

The hotspot remains in `phone-fix-internet` only as an emergency bootstrap: it
starts the hotspot and joins it from the laptop to fetch the proxy APK when the
tunnel and the proxy are down, then the laptop returns to the AP. It is a
repair step, not a network the laptop stays on.

### Cellular overlay (#40)

Without Wi-Fi there is no adb link, and a cellular overlay on the laptop would
restore internet without restoring the path that debugs and repairs the phone.
The proxy already fails open to cellular on the phone by itself. An overlay
would add a second always-on uplink and a tailnet-sized dependency to serve a
case where the thing that needs repair is the link the overlay cannot reach.
[#40](https://github.com/MBanucu/phone-link/issues/40) is closed as not planned.

## Related decisions

- [phone-network](phone-network.md#the-ap-hairpin-apuplink--tunnel) — the
  hairpin's packet path, DNS and cost.
- [operations](operations.md#hairpin-uplink-apuplink--tunnel) — the operational
  view of `ap.uplink = "tunnel"`.
- [hairpin-measure](hairpin-measure.md) — the live before/after runbook.
- The app repository records its own transport decisions in
  [`docs/wifi-direct.md`](https://github.com/MBanucu/phone-link-proxy/blob/main/docs/wifi-direct.md)
  and [`docs/multipath.md`](https://github.com/MBanucu/phone-link-proxy/blob/main/docs/multipath.md).
