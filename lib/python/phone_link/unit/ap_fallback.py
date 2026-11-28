"""Switch the local AP profile to its 2.4 GHz fallback once per boot.

The 5 GHz AP is the default because it is much faster, but an activation can
fail for reasons outside this host's control (the card's self-managed
regulatory domain, a stale wpa_supplicant state, a driver that refuses the
channel). A failed AP means no link at all, so one attempt with the
conservative 2.4 GHz settings is better than nothing.

Called two ways:
  * by phone-ap-up --now --reason TEXT after the 5 GHz attempt failed;
  * by phone-link-ap-fallback.service at boot when ap.autoconnect is on:
    it waits PHONE_AP_FALLBACK_DELAY for the 5 GHz AP to appear first.

One attempt per boot: the state file lives under /run. The next boot (or
phone-ap-down, which restores the declared profile) retries 5 GHz.

The argv parser, the active-connection match, the channel/width checks and
the state-file contents are plain functions of strings so a test can cover
them without NetworkManager; `main` is the thin edge that runs nmcli, sleeps
and writes the file.

Values come from the environment, exactly as the shell helper read them:
  PHONE_AP_CON                 NetworkManager connection (default phonelink)
  PHONE_AP_FALLBACK_CHANNEL   2.4 GHz channel (default 1)
  PHONE_AP_FALLBACK_WIDTH     channel width (default 20)
  PHONE_AP_FALLBACK_DELAY     seconds to wait for 5 GHz at boot (default 30)
  PHONE_AP_FALLBACK_STATE     the once-per-boot marker (default /run/phone-link/ap-fallback)

No secret is read or written here: NetworkManager already holds the PSK in
the profile; this module only changes band, channel and width.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Sequence

PROGRAM = "phone-ap-fallback"

DEFAULT_CON = "phonelink"
DEFAULT_CHANNEL = "1"
DEFAULT_WIDTH = "20"
DEFAULT_DELAY = 30
DEFAULT_STATE = "/run/phone-link/ap-fallback"


class UnknownArgument(Exception):
    """An argv word the helper does not understand."""

    def __init__(self, word: str) -> None:
        super().__init__(word)
        self.word = word


@dataclass(frozen=True)
class Arguments:
    """The two flags both callers may pass."""

    now: bool
    reason: str


def parse_arguments(argv: Sequence[str]) -> Arguments:
    """Parse `--now` and `--reason TEXT`; anything else is an error.

    `--reason` with no following word means an empty reason, as the shell's
    `${1:-}` did.
    """
    now = False
    reason = ""
    index = 0
    while index < len(argv):
        word = argv[index]
        if word == "--now":
            now = True
        elif word == "--reason":
            index += 1
            reason = argv[index] if index < len(argv) else ""
        else:
            raise UnknownArgument(word)
        index += 1
    return Arguments(now=now, reason=reason)


def active_connection(text: str, con: str) -> bool:
    """True when `nmcli -t -f NAME connection show --active` lists `con`.

    The shell compared one whole line with `grep -Fxq`, so a substring or a
    name with different spacing is not a match.
    """
    return any(line == con for line in text.splitlines())


def channel_error(raw: str) -> str | None:
    """The helper's channel complaint, or None when the channel is usable.

    A channel must be ASCII digits, must not be the literal `0` and must be at
    most 11. `00` passes the shell's literal-zero case, so it passes here too.
    """
    if not raw or any(char not in "0123456789" for char in raw) or raw == "0":
        return f"{PROGRAM}: bad channel: {raw}"
    if int(raw) > 11:
        return f"{PROGRAM}: bad channel: {raw} (1..11)"
    return None


def width_error(raw: str) -> str | None:
    """The helper's width complaint, or None for 20 or 40 MHz."""
    if raw in ("20", "40"):
        return None
    return f"{PROGRAM}: bad width: {raw}"


def state_text(attempted: str, channel: str, width: str, reason: str) -> str:
    """The four-line marker written before the profile is touched."""
    return (
        f"attempted={attempted}\n"
        f"channel={channel}\n"
        f"width={width}\n"
        f"reason={reason or 'unknown'}\n"
    )


def starting_message(reason: str, channel: str, width: str) -> str:
    """The one line that says 5 GHz failed and 2.4 GHz is being tried."""
    detail = f" ({reason})" if reason else ""
    return (
        f"{PROGRAM}: 5 GHz AP did not start{detail}; trying 2.4 GHz channel "
        f"{channel} at {width} MHz (one attempt per boot)"
    )


def already_attempted_message(state: str) -> str:
    return f"{PROGRAM}: already attempted this boot, not looping ({state})"


def cannot_write_message(state: str) -> str:
    return f"{PROGRAM}: cannot write {state}"


def modify_failure_message(con: str) -> str:
    return f"{PROGRAM}: could not change {con} to 2.4 GHz"


def activate_failure_message(con: str) -> str:
    return f"{PROGRAM}: {con} did not activate on 2.4 GHz"


def inactive_message(con: str) -> str:
    return f"{PROGRAM}: {con} is not active after the fallback"


def success_message(con: str, channel: str, width: str) -> str:
    return (
        f"{PROGRAM}: {con} is up on 2.4 GHz channel {channel} at {width} MHz; "
        "5 GHz is retried at the next boot or after phone-ap-down"
    )


def unknown_argument_message(word: str) -> str:
    return f"{PROGRAM}: unknown argument: {word}"


def _integer(value: str, default: int) -> int:
    """`value` as an integer, or `default` when it is not one.

    The shell used the string in `[ ... -lt ... ]`; a non-number made that
    test fail, which for the delay meant no wait at all.
    """
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """The environment contract, resolved once per run."""

    con: str
    channel: str
    width: str
    delay: int
    state: str

    @classmethod
    def from_env(cls) -> Settings:
        """Read the helper's variables, applying the same empty-as-unset defaults."""
        return cls(
            con=os.environ.get("PHONE_AP_CON") or DEFAULT_CON,
            channel=os.environ.get("PHONE_AP_FALLBACK_CHANNEL") or DEFAULT_CHANNEL,
            width=os.environ.get("PHONE_AP_FALLBACK_WIDTH") or DEFAULT_WIDTH,
            delay=_integer(
                os.environ.get("PHONE_AP_FALLBACK_DELAY") or str(DEFAULT_DELAY), 0
            ),
            state=os.environ.get("PHONE_AP_FALLBACK_STATE") or DEFAULT_STATE,
        )


def _nmcli(arguments: Sequence[str]) -> int:
    """Run nmcli and return its status; a missing binary is a failure."""
    try:
        return subprocess.run(["nmcli", *arguments], check=False).returncode
    except OSError:
        return 127


def _active(settings: Settings) -> bool:
    """Whether NetworkManager lists the configured connection as active."""
    try:
        done = subprocess.run(
            ["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
    except OSError:
        return False
    return active_connection(done.stdout, settings.con)


def _sleep_one() -> None:
    """The boot wait's `sleep 1`, resolved through PATH like the shell's."""
    try:
        subprocess.run(["sleep", "1"], check=False)
    except OSError:
        pass


def _utc_timestamp() -> str:
    """`date -u '+%Y-%m-%dT%H:%M:%SZ'`, or "" when date cannot run."""
    try:
        done = subprocess.run(
            ["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return done.stdout.rstrip("\n")


def _write_state(path: str, text: str) -> bool:
    """Write the marker like the shell's `>"$STATE"` redirect.

    The parent is created best-effort, the file is truncated, and its mode is
    the shell redirect's 0666 masked by the unit's umask (0644 in practice).
    """
    directory = os.path.dirname(path)
    if directory:
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError:
            pass
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        return False
    return True


def main(argv: Sequence[str] | None = None) -> int:
    """Run one fallback attempt, or wait for 5 GHz first at boot."""
    try:
        arguments = parse_arguments(sys.argv[1:] if argv is None else argv)
    except UnknownArgument as error:
        print(unknown_argument_message(error.word), file=sys.stderr)
        return 2

    settings = Settings.from_env()

    if not arguments.now:
        # Wait for the 5 GHz AP to come up; return as soon as it does, so a
        # valid 5 GHz boot pays only the first second, not the whole delay.
        waited = 0
        while waited < settings.delay:
            if _active(settings):
                return 0
            _sleep_one()
            waited += 1

    if _active(settings):
        return 0

    if os.path.exists(settings.state):
        print(already_attempted_message(settings.state), file=sys.stderr)
        return 1

    problem = channel_error(settings.channel)
    if problem is not None:
        print(problem, file=sys.stderr)
        return 2
    problem = width_error(settings.width)
    if problem is not None:
        print(problem, file=sys.stderr)
        return 2

    print(
        starting_message(arguments.reason, settings.channel, settings.width),
        file=sys.stderr,
    )

    # Record the attempt before touching the profile, so a failure part-way
    # through still counts as this boot's one attempt.
    text = state_text(
        _utc_timestamp(), settings.channel, settings.width, arguments.reason
    )
    if not _write_state(settings.state, text):
        print(cannot_write_message(settings.state), file=sys.stderr)
        return 1

    if (
        _nmcli(
            [
                "connection",
                "modify",
                settings.con,
                "802-11-wireless.band",
                "bg",
                "802-11-wireless.channel",
                settings.channel,
                "802-11-wireless.channel-width",
                settings.width,
            ]
        )
        != 0
    ):
        print(modify_failure_message(settings.con), file=sys.stderr)
        return 1

    if _nmcli(["connection", "up", settings.con]) != 0:
        print(activate_failure_message(settings.con), file=sys.stderr)
        return 1

    if not _active(settings):
        print(inactive_message(settings.con), file=sys.stderr)
        return 1

    print(
        success_message(settings.con, settings.channel, settings.width),
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
