# The laptop-local AP

The link between the laptop and the phone has one topology: this laptop owns
the access point, the phone joins it as a Wi-Fi client, and the laptop's uplink
is the tunnel to the phone's proxy. The proxy address, the link-only rules and
the tunnel all assume it.

| who is the AP | laptop role | survives a laptop reboot? | extra hardware |
|---|---|---|---|
| this laptop, `phoneLink.ap.enable` | AP and tunnel endpoint | no: the AP disappears with the laptop, and Android may not auto-join the link-only AP again (#33) | none |

## Why the external AP is not built

An external always-on AP (#37) would remove the reboot failure outright, but it
changes the topology the project is built around: the laptop becomes a client,
it needs a second radio or Ethernet, and `phone-tun`, the app's SSID gate and
the hairpin all assume this laptop owns the AP. The issue is closed as not
planned. An external AP can still be used manually by leaving `phoneLink.ap`
off; the module grows no option for it.

## The laptop-local AP and the reboot

A laptop reboot is a local-AP reboot. The phone loses the association, and on
this ROM (Blackview XPLORE 2, Android 15) the link-only AP is marked "no
internet" and the saved network is temporarily disabled from auto-join; the
phone can stay away for the temporary-disable window even though it is sitting
on the desk (#33). The rejoin watchdog narrows that to seconds when USB is
available, but it is a recovery, not an absence of the failure. That is the
trade this project accepts.

## Not a topology: the hotspot bootstrap

The phone's own hotspot is not a second topology and gets no module support.
`phone-fix-internet` can still start it and join it from the laptop, but only as
an emergency bootstrap: it exists to fetch the proxy APK when the tunnel and
proxy are down, and the laptop-local AP is the state to return to.

The inverted setup (#38, the phone hosts the hotspot and the laptop joins) is
closed as not planned. The app's listener is gated on the laptop AP's SSID, the
phone cannot be a hotspot and a Wi-Fi client at once, and a second supported
topology would double the app's network gates, the tunnel assumptions and the
doctor's checks for a fallback the project does not need. The no-USB recovery
it aimed at is covered by the phone rejoining the laptop AP (#33), the hairpin
keeping that AP validated (#42/#47), and the fail-open keeping the phone on
cellular when the tunnel dies (#46).
