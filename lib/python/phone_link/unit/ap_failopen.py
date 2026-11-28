"""Fail open the PhoneLink AP hairpin when the tunnel is not healthy.

The hairpin is the only thing that lets the phone validate the laptop AP: an
`accept` for the one client in `inet phone_link_ap` and (optionally) a scoped
masquerade in `ip phone_link_hairpin`. If `phone-tun` dies while that path is in
place, Android keeps a validated-but-dead Wi-Fi as its default network and
blackholes its own internet. This watchdog removes the hairpin whenever the
tunnel is inactive, its TUN device is gone, or the hairpin rules themselves are
missing, so the phone's next connectivity probe fails and Android falls back to
cellular. When the tunnel has been healthy for a grace period it restores the
hairpin.

It is deliberately small and idempotent: every tick recomputes the desired
state, a state file remembers the current one and the healthy streak, and an
nft replacement is a single `delete`+`table` batch so forwarding is never open
in between. Restores need both the grace period and the throttle, so a 5 s
tunnel toggle cannot flap the hairpin; a failure opens immediately.

The state parser, the rule-text checks, the health and grace rules, the batch
text and the built-in no-forward ruleset are plain functions of strings and
integers so a test can cover them without nft, systemd or a clock. `main` is
the thin edge that runs the binaries and touches the files.

Values come from the environment, exactly as the shell helper read them:
  PHONE_AP_IF                     AP interface (default wlp110s0)
  PHONE_AP_CLIENT                 the one client allowed through (may be empty)
  PHONE_AP_TUN_IF                 tunnel device (default phone-tun)
  PHONE_NFT                       nft binary (default nft)
  PHONE_AP_SYSTEMCTL              systemctl binary (default systemctl)
  PHONE_AP_IP                     ip binary (default ip)
  PHONE_AP_DATE                   date binary for epochs (default date)
  PHONE_TUN_UNIT                  unit to watch (default phone-tun.service)
  PHONE_AP_FAILOPEN_STATE         state file (default /run/phone-link/ap-failopen.state)
  PHONE_AP_NOFORWARD_RULES        no-forward rules file; built in when absent
  PHONE_AP_HAIRPIN_RULES          healthy hairpin rules file; no restore without it
  PHONE_AP_FAILOPEN_AP_TABLE      AP table name (default phone_link_ap)
  PHONE_AP_FAILOPEN_HAIRPIN_TABLE NAT table name (default phone_link_hairpin)
  PHONE_AP_FAILOPEN_GRACE         healthy seconds before restoring (default 15)
  PHONE_AP_FAILOPEN_THROTTLE      seconds between restores (default 30)
  PHONE_AP_FAILOPEN_REQUIRE_HAIRPIN  also require the hairpin for health
                                     (default 1; 0 watches the tunnel only)
  PHONE_AP_FAILOPEN_NAT           require the scoped masquerade table
                                     (default 1; 0 for an accept-only hairpin)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass

DEFAULT_INTERFACE = "wlp110s0"
DEFAULT_TUN_DEVICE = "phone-tun"
DEFAULT_STATE = "/run/phone-link/ap-failopen.state"
DEFAULT_AP_TABLE = "phone_link_ap"
DEFAULT_HAIRPIN_TABLE = "phone_link_hairpin"
DEFAULT_GRACE = 15
DEFAULT_THROTTLE = 30

MODE_OPEN = "open"
MODE_CLOSED = "closed"


@dataclass(frozen=True)
class State:
    """The one durable fact between ticks: the mode and three timestamps."""

    mode: str = ""
    healthy_since: int = 0
    unhealthy_since: int = 0
    last_change: int = 0


def parse_number(value: str, default: int) -> int:
    """`value` when it is all digits, else `default`.

    The shell's `'' | *[!0-9]*` case rejected an empty string and anything that
    was not a digit, including a trailing space or a sign.
    """
    if not value or any(char not in "0123456789" for char in value):
        return default
    return int(value)


def parse_epoch(output: str) -> int:
    """A command substitution's epoch, or 0 when it is not all digits.

    Trailing newlines are what `$(...)` stripped; any other character, a
    leading space included, made the shell treat the value as unknown.
    """
    return parse_number(output.rstrip("\n"), 0)


def parse_state(text: str) -> State:
    """Read the KEY=VALUE state file the way `while IFS='=' read` did.

    The file is data, never sourced: a line without `=` is a key with no value,
    only the first `=` splits, a trailing `\\r` or a space around the key makes
    the line unrecognised, and the last duplicate wins. A missing, truncated or
    hand-edited value is the parser's default, which is "unknown".
    """
    values = {
        "mode": "",
        "healthy_since": "",
        "unhealthy_since": "",
        "last_change": "",
    }
    for line in text.split("\n"):
        key, separator, value = line.partition("=")
        if not separator:
            key, value = line, ""
        if key in values:
            values[key] = value

    mode = values["mode"] if values["mode"] in (MODE_OPEN, MODE_CLOSED) else ""
    return State(
        mode=mode,
        healthy_since=parse_number(values["healthy_since"], 0),
        unhealthy_since=parse_number(values["unhealthy_since"], 0),
        last_change=parse_number(values["last_change"], 0),
    )


def state_text(state: State) -> str:
    """The four lines `write_state` always rewrote, in the shell's order."""
    return (
        f"mode={state.mode}\n"
        f"healthy_since={state.healthy_since}\n"
        f"unhealthy_since={state.unhealthy_since}\n"
        f"last_change={state.last_change}\n"
    )


def scoped_accept(ap_table: str, client: str) -> bool:
    """True when the AP table carries a source-scoped `accept`.

    `policy accept` is not the hairpin, so `saddr` must appear and an `accept`
    must follow it. The client, when configured, must appear somewhere in the
    table as the shell's second glob required.
    """
    index = ap_table.find("saddr")
    if index < 0 or "accept" not in ap_table[index + len("saddr") :]:
        return False
    return not client or client in ap_table


def scoped_masquerade(nat_table: str, client: str) -> bool:
    """True when the NAT table carries a masquerade, and the client if set."""
    return "masquerade" in nat_table and (not client or client in nat_table)


def hairpin_healthy(
    ap_table: str | None, nat_table: str | None, client: str, require_nat: bool
) -> bool:
    """The hairpin rule check; `None` is a `nft list` that failed.

    The AP table must be readable and scoped to the client; with `require_nat`
    the NAT table must be readable and masquerade for the same client.
    """
    if ap_table is None:
        return False
    if not scoped_accept(ap_table, client):
        return False
    if require_nat:
        if nat_table is None:
            return False
        if not scoped_masquerade(nat_table, client):
            return False
    return True


def tunnel_healthy(
    tunnel_up: bool, mode: str, require_hairpin: int, hairpin_ok: bool
) -> bool:
    """The health rule: tunnel first, then the hairpin when it is required.

    A mode of `open` deliberately has no hairpin, so it only requires the
    tunnel; otherwise the watchdog would fight its own last action. With
    `require_hairpin = 0` the hairpin is not consulted at all.
    """
    if not tunnel_up:
        return False
    if mode == MODE_OPEN or require_hairpin == 0:
        return True
    return hairpin_ok


def fresh_timestamp(last_change: int, now: int) -> int:
    """`last_change` unless it is in the future (the clock stepped back).

    A future timestamp would otherwise suppress restores for the length of the
    jump, so it is treated as never set.
    """
    return 0 if last_change > now else last_change


def restore_due(
    now: int, healthy_since: int, last_change: int, grace: int, throttle: int
) -> bool:
    """The grace and throttle gate a restore must pass.

    The tunnel must have been healthy for `grace` seconds, and either no
    restore has happened yet or the last one is at least `throttle` seconds
    old. A 5 s toggle resets `healthy_since`, so it can never satisfy the
    grace.
    """
    if now - healthy_since < grace:
        return False
    return last_change == 0 or now - last_change >= throttle


def builtin_no_forward(ap_table: str, interface: str) -> str:
    """The ruleset fail-open installs when the module provides no file.

    Every packet entering from the AP is dropped, with no client exception, so
    fail-open never depends on a missing path. The bytes match the shell's
    `printf` calls exactly.
    """
    return (
        f"table inet {ap_table} {{\n"
        "  chain forward {\n"
        "    type filter hook forward priority -10; policy accept;\n"
        f'    iifname "{interface}" drop\n'
        "  }\n"
        "}\n"
    )


def rule_batch(
    ap_table: str,
    hairpin_table: str,
    ap_exists: bool,
    nat_exists: bool,
    rules: str,
) -> str:
    """One nft transaction: delete what exists, then load `rules`.

    Deleting the old AP table and re-creating it in the same batch leaves no
    interval where forwarding is accepted; loading a table over an existing one
    would fail instead.
    """
    parts: list[str] = []
    if ap_exists:
        parts.append(f"delete table inet {ap_table}\n")
    if nat_exists:
        parts.append(f"delete table ip {hairpin_table}\n")
    parts.append(rules)
    return "".join(parts)


@dataclass(frozen=True)
class Settings:
    """The environment contract, resolved once per tick."""

    interface: str
    client: str
    tun_device: str
    nft: str
    systemctl: str
    ip: str
    date: str
    tun_unit: str
    state_file: str
    no_forward_rules: str
    hairpin_rules: str
    ap_table: str
    hairpin_table: str
    grace: int
    throttle: int
    require_hairpin: int
    require_nat: bool

    @classmethod
    def from_env(cls) -> Settings:
        """Read the helper's variables, applying the same empty-as-unset rules."""
        require_hairpin = os.environ.get("PHONE_AP_FAILOPEN_REQUIRE_HAIRPIN") or "1"
        require_nat = os.environ.get("PHONE_AP_FAILOPEN_NAT") or "1"
        return cls(
            interface=os.environ.get("PHONE_AP_IF") or DEFAULT_INTERFACE,
            client=os.environ.get("PHONE_AP_CLIENT") or "",
            tun_device=os.environ.get("PHONE_AP_TUN_IF") or DEFAULT_TUN_DEVICE,
            nft=os.environ.get("PHONE_NFT") or "nft",
            systemctl=os.environ.get("PHONE_AP_SYSTEMCTL") or "systemctl",
            ip=os.environ.get("PHONE_AP_IP") or "ip",
            date=os.environ.get("PHONE_AP_DATE") or "date",
            tun_unit=os.environ.get("PHONE_TUN_UNIT") or "phone-tun.service",
            state_file=os.environ.get("PHONE_AP_FAILOPEN_STATE") or DEFAULT_STATE,
            no_forward_rules=os.environ.get("PHONE_AP_NOFORWARD_RULES") or "",
            hairpin_rules=os.environ.get("PHONE_AP_HAIRPIN_RULES") or "",
            ap_table=os.environ.get("PHONE_AP_FAILOPEN_AP_TABLE") or DEFAULT_AP_TABLE,
            hairpin_table=os.environ.get("PHONE_AP_FAILOPEN_HAIRPIN_TABLE")
            or DEFAULT_HAIRPIN_TABLE,
            grace=parse_number(
                os.environ.get("PHONE_AP_FAILOPEN_GRACE") or str(DEFAULT_GRACE),
                DEFAULT_GRACE,
            ),
            throttle=parse_number(
                os.environ.get("PHONE_AP_FAILOPEN_THROTTLE") or str(DEFAULT_THROTTLE),
                DEFAULT_THROTTLE,
            ),
            require_hairpin=(
                int(require_hairpin) if require_hairpin in ("0", "1") else 1
            ),
            require_nat=require_nat != "0",
        )


def _capture(argv: list[str]) -> tuple[int, str]:
    """Run a query command, returning (status, stdout); stderr is discarded.

    `surrogateescape` keeps a byte the locale cannot decode instead of raising,
    which is what the shell's command substitution did.
    """
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            errors="surrogateescape",
            check=False,
        )
    except OSError:
        return 127, ""
    return done.returncode, done.stdout


def _quiet(argv: list[str]) -> int:
    """Run a command with both streams discarded, as the shell sent them."""
    try:
        return subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode
    except OSError:
        return 127


def _now(command: str) -> int:
    """`date +%s`, or 0 when it cannot run or does not print digits.

    The shell read the substitution's output, not its status: a `date` that
    printed a usable epoch and then failed still moved the clock.
    """
    _, output = _capture([command, "+%s"])
    return parse_epoch(output)


def _read(path: str) -> str:
    """A file's contents exactly as `cat` would hand them over, or ""."""
    return _read_or_none(path) or ""


def _read_or_none(path: str) -> str | None:
    """A file's contents, or `None` when `cat` would have failed.

    `surrogateescape` round-trips bytes that are not UTF-8, so a rules file
    reaches nft exactly as it was written.
    """
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            return handle.read()
    except OSError:
        return None


def _readable(path: str) -> bool:
    """Whether the shell's `[ -r "$path" ]` would succeed."""
    return bool(path) and os.access(path, os.R_OK)


def _state_directory(path: str) -> str:
    """The state file's directory, with the shell's "no slash means ." rule."""
    head, separator, _ = path.rpartition("/")
    return head if separator else "."


def _ensure_directory(path: str) -> None:
    """`mkdir -p`, best effort: a failure only costs the state write."""
    if not path:
        return
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        pass


def _write_state(state_file: str, state: State) -> None:
    """Write the state atomically, as the shell's redirect and `mv -f` did.

    The temporary is `<state file>.<pid>` in the same directory and gets the
    redirect's mode: 0666 masked by the unit's umask (0644 in practice).
    A failure is ignored, because the next tick recomputes the state anyway.
    """
    temporary = f"{state_file}.{os.getpid()}"
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(state_text(state))
        os.replace(temporary, state_file)
    except OSError:
        try:
            os.unlink(temporary)
        except OSError:
            pass


def _table_exists(settings: Settings, family: str, name: str) -> bool:
    """`nft list table <family> <name>` exit 0."""
    return _quiet([settings.nft, "list", "table", family, name]) == 0


def _tunnel_up(settings: Settings) -> bool:
    """The unit is active and its TUN device is still there."""
    if _quiet([settings.systemctl, "is-active", "--quiet", settings.tun_unit]) != 0:
        return False
    return _quiet([settings.ip, "link", "show", "dev", settings.tun_device]) == 0


def _hairpin_ok(settings: Settings) -> bool:
    """List both tables and apply the rule-text checks."""
    ap_status, ap_output = _capture(
        [settings.nft, "list", "table", "inet", settings.ap_table]
    )
    if ap_status != 0:
        return hairpin_healthy(None, None, settings.client, settings.require_nat)
    nat_table: str | None = None
    if settings.require_nat:
        nat_status, nat_output = _capture(
            [settings.nft, "list", "table", "ip", settings.hairpin_table]
        )
        nat_table = nat_output if nat_status == 0 else None
    return hairpin_healthy(ap_output, nat_table, settings.client, settings.require_nat)


def _apply_batch(settings: Settings, rules: str) -> bool:
    """Build the delete+load batch in a temp file and hand it to `nft -f`."""
    ap_exists = _table_exists(settings, "inet", settings.ap_table)
    nat_exists = _table_exists(settings, "ip", settings.hairpin_table)
    batch = rule_batch(
        settings.ap_table,
        settings.hairpin_table,
        ap_exists,
        nat_exists,
        rules,
    )
    try:
        descriptor, path = tempfile.mkstemp(
            prefix="phone-ap-failopen.", dir=os.environ.get("TMPDIR") or "/tmp"
        )
    except OSError:
        return False
    try:
        with os.fdopen(
            descriptor, "w", encoding="utf-8", errors="surrogateescape"
        ) as handle:
            handle.write(batch)
        return _quiet([settings.nft, "-f", path]) == 0
    except OSError:
        return False
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def fail_open(settings: Settings) -> bool:
    """Load the no-forward ruleset, or the built-in one when none is provided."""
    rules: str | None = None
    if _readable(settings.no_forward_rules):
        rules = _read_or_none(settings.no_forward_rules)
        if rules is None:
            return False
    if rules is None:
        rules = builtin_no_forward(settings.ap_table, settings.interface)
    return _apply_batch(settings, rules)


def restore_hairpin(settings: Settings) -> bool:
    """Load the healthy hairpin rules; an absent file is not a restore."""
    if not _readable(settings.hairpin_rules):
        return False
    rules = _read_or_none(settings.hairpin_rules)
    if rules is None:
        return False
    return _apply_batch(settings, rules)


def run(settings: Settings) -> int:
    """One watchdog tick: decide, then open, restore or leave the hairpin."""
    _ensure_directory(_state_directory(settings.state_file))
    state = parse_state(_read(settings.state_file))

    # A missing nft is not actionable; do nothing and leave the state alone. The
    # timer retries, and this must not make a oneshot service fail every 5 s.
    if not shutil.which(settings.nft):
        return 0

    now = _now(settings.date)
    state = State(
        mode=state.mode,
        healthy_since=state.healthy_since,
        unhealthy_since=state.unhealthy_since,
        last_change=fresh_timestamp(state.last_change, now),
    )

    tunnel_up = _tunnel_up(settings)
    hairpin_ok = False
    if tunnel_up and state.mode != MODE_OPEN and settings.require_hairpin == 1:
        hairpin_ok = _hairpin_ok(settings)
    healthy = tunnel_healthy(
        tunnel_up, state.mode, settings.require_hairpin, hairpin_ok
    )

    if healthy:
        unhealthy_since = 0
        healthy_since = state.healthy_since
        if healthy_since == 0 or healthy_since > now:
            healthy_since = now
    else:
        healthy_since = 0
        unhealthy_since = state.unhealthy_since
        if unhealthy_since == 0 or unhealthy_since > now:
            unhealthy_since = now
    state = State(
        mode=state.mode,
        healthy_since=healthy_since,
        unhealthy_since=unhealthy_since,
        last_change=state.last_change,
    )

    if not healthy:
        # Safety first: one unhealthy tick is enough to remove the hairpin. An
        # already-open state is a no-op, so a short outage does not rewrite nft
        # on every 5 s tick.
        if state.mode != MODE_OPEN:
            if fail_open(settings):
                state = State(
                    mode=MODE_OPEN,
                    healthy_since=0,
                    unhealthy_since=now,
                    last_change=now,
                )
                print(
                    "phone-link-ap-failopen: hairpin removed, phone-tun is not healthy",
                    file=sys.stderr,
                )
            else:
                print(
                    "phone-link-ap-failopen: could not remove the hairpin",
                    file=sys.stderr,
                )
                _write_state(settings.state_file, state)
                return 1
    elif settings.require_hairpin == 1 and state.mode != MODE_CLOSED:
        if not state.mode and _hairpin_ok(settings):
            # First run with the hairpin already in place: adopt it without
            # touching nft, and start the throttle clock from here.
            state = State(
                mode=MODE_CLOSED,
                healthy_since=state.healthy_since,
                unhealthy_since=state.unhealthy_since,
                last_change=now,
            )
        elif _readable(settings.hairpin_rules):
            # A restore needs a sustained healthy tunnel and a quiet throttle
            # window. A 5 s toggle resets healthy_since, so it can never
            # satisfy the grace.
            if restore_due(
                now,
                state.healthy_since,
                state.last_change,
                settings.grace,
                settings.throttle,
            ):
                if restore_hairpin(settings):
                    state = State(
                        mode=MODE_CLOSED,
                        healthy_since=now,
                        unhealthy_since=state.unhealthy_since,
                        last_change=now,
                    )
                    print(
                        "phone-link-ap-failopen: hairpin restored",
                        file=sys.stderr,
                    )
                else:
                    print(
                        "phone-link-ap-failopen: could not restore the hairpin",
                        file=sys.stderr,
                    )
                    _write_state(settings.state_file, state)
                    return 1

    _write_state(settings.state_file, state)
    return 0


def main() -> int:
    """The unit entry point; all behaviour is in `run`."""
    return run(Settings.from_env())


if __name__ == "__main__":
    sys.exit(main())
