# Which device hosts the AP

The link between the laptop and the phone can be built two ways. They use the
same proxy address, the same link-only rules and the same tunnel; what differs
is who owns the access point and what happens when the laptop reboots.

| topology | who is the AP | laptop role | survives a laptop reboot? | extra hardware |
|---|---|---|---|---|
| **Laptop-local AP** (current default) | this laptop, `phoneLink.ap.enable` | AP and tunnel endpoint | no: the AP disappears with the laptop, and Android may not auto-join the link-only AP again (#33) | none |
| **Phone hotspot** (`#38`) | the phone | Wi-Fi client of the phone | yes in principle: the phone's hotspot stays up | none, but the app must allow its listener while the phone is the hotspot, the hotspot must be kept on, and battery use is higher |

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

The phone-hotspot topology also survives a laptop reboot, but it is not a
software-only switch today:

- the current `org.phonelink.proxy` only opens its listener while the phone is a
  **client of the configured SSID**, so it deliberately refuses the hotspot
  path; the app needs a hotspot allowance (or `any_network`) first (#38);
- Android's "turn off hotspot automatically" must be disabled and the user has
  to enable tethering once; a normal app cannot enable it;
- the hotspot costs more battery than a station association, and the phone
  advertises an internet-capable AP, so its validation succeeds and the
  laptop's traffic can bypass the proxy unless the tunnel is kept.

For those reasons #38 stays open, and the laptop-local AP stays the supported
topology; the hotspot is a separate app-side change, not a fallback this module
can promise.
