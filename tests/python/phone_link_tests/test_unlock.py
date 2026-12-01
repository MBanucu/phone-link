"""phone-unlock: the phone-tools shim, not a second unlock implementation.

The old suite drove the PIN/keyguard code that lived in `commands/device.py`.
That mechanism is in the pinned `phone-tools` package now; this suite proves
the `bin/phone-unlock` shim forwards every toolkit exit status and `--json`
unchanged, that `--check` asks `phone-state`, and that the real `phone-state`
still exits 3 when two TCP transports of the same phone have no USB one to
choose.
"""

from __future__ import annotations

import json
import unittest

from .harness import Case, Run

EXIT_CODES = (0, 1, 2, 3, 4, 5)

UNLOCK = r"""
code=$(cat "$LOG/tool_exit" 2>/dev/null || printf 0)
if [ "$code" = 0 ]; then
  printf '%s\n' \
    '{"serial":"XPLO2EEA0001541","action":"unlocked","attempts":1,"screen":"on","keyguard":"dismissed","bouncer":"hidden","lockout":"unknown","pin_source":"environment"}'
fi
exit "$code"
"""

STATE = r"""
code=$(cat "$LOG/state_exit" 2>/dev/null || printf 0)
if [ "$code" = 0 ]; then
  printf '%s\n' \
    '{"serial":"XPLO2EEA0001541","transport":"usb","screen":"on","keyguard":"showing","bouncer":"hidden","lockout":"unknown","stay_on":"unknown","pin_source":null}'
fi
exit "$code"
"""


class UnlockShimCase(Case):
    """The shim with a fake toolkit: arguments and statuses must pass through."""

    ASSERTIONS = {
        "test_forwards_exit_codes": 6,
        "test_forwards_json": 4,
        "test_check_uses_phone_state": 3,
        "test_check_accepts_json": 2,
        "test_check_forwards_state_failure": 2,
    }

    def setUp(self) -> None:
        super().setUp()
        for name, answer in (("phone-unlock", UNLOCK), ("phone-state", STATE)):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)

    def run_command(self, *args: str) -> Run:
        return self.sandbox.run_command(
            "phone-unlock", *args, env={"ANDROID_SERIAL": ""}
        )

    def test_forwards_exit_codes(self) -> None:
        for code in EXIT_CODES:
            self.sandbox.write_log("tool_exit", f"{code}\n")
            run = self.run_command()
            self.assert_exit(run, code, f"exit status {code} is forwarded")

    def test_forwards_json(self) -> None:
        self.sandbox.write_log("tool_exit", "0\n")
        run = self.run_command("--json")
        self.assert_exit(run, 0, "--json exits 0")
        self.assert_equal(
            json.loads(run.stdout)["serial"],
            "XPLO2EEA0001541",
            "the toolkit's JSON reaches the caller",
        )
        self.assert_equal(
            json.loads(run.stdout)["action"],
            "unlocked",
            "the JSON body is unchanged",
        )
        self.assert_log_line(
            self.sandbox.read_log("phone-unlock.log"),
            "--json",
            "--json is forwarded to the toolkit",
        )

    def test_check_uses_phone_state(self) -> None:
        self.sandbox.write_log("state_exit", "0\n")
        run = self.run_command("--serial", "XPLO2EEA0001541", "--check")
        self.assert_exit(run, 0, "--check exits with phone-state's status")
        self.assert_log_line(
            self.sandbox.read_log("phone-state.log"),
            "--serial XPLO2EEA0001541",
            "--check asks phone-state, with the other arguments",
        )
        self.assert_equal(
            self.sandbox.read_log("phone-unlock.log"),
            "",
            "--check never runs the unlocking command",
        )

    def test_check_accepts_json(self) -> None:
        self.sandbox.write_log("state_exit", "0\n")
        run = self.run_command("--check", "--json")
        self.assert_exit(run, 0, "--check accepts --json")
        self.assert_text_absent(
            self.sandbox.read_log("phone-state.log"),
            "--json",
            "phone-state gets no unsupported --json",
        )

    def test_check_forwards_state_failure(self) -> None:
        self.sandbox.write_log("state_exit", "3\n")
        run = self.run_command("--check")
        self.assert_exit(run, 3, "phone-state's selection error is not swallowed")
        self.assert_equal(
            self.sandbox.read_log("phone-unlock.log"),
            "",
            "a failed state query tries no unlock",
        )


class UnlockCheckSelectionCase(Case):
    """The real toolkit's state query, against a fake adb with two transports.

    `phone-state` is on PATH in the `python-tests` check, so this is also the
    guard that the packaged toolkit and the shim's `--check` route agree.
    """

    ASSERTIONS = {"test_check_two_tcp_transports_exits_3": 2}

    ADB = r"""
case "${1:-}" in
  devices) cat "$LOG/devices" ;;
  *) exit 1 ;;
esac
"""

    DEVICES = (
        "List of devices attached\n"
        "192.168.77.232:5555\tdevice product:phone model:PhoneLink "
        "device:PhoneLink\n"
        "10.244.108.165:5555\tdevice product:phone model:PhoneLink "
        "device:PhoneLink\n"
    )

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.stub("adb")
        self.sandbox.answer("adb", self.ADB)
        self.sandbox.write_log("devices", self.DEVICES)

    def test_check_two_tcp_transports_exits_3(self) -> None:
        run = self.sandbox.run_command(
            "phone-unlock", "--check", env={"ANDROID_SERIAL": ""}
        )
        self.assert_exit(run, 3, "two TCP transports and no USB exit 3")
        self.assert_contains(
            run,
            "none of them is USB",
            "phone-state explains the ambiguity",
        )


if __name__ == "__main__":
    unittest.main()
