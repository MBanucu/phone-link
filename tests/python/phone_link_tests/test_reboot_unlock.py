"""phone-reboot-unlock: the phone-tools shim, not a second reboot runbook.

The old suite drove the reboot loop that lived in `commands/device.py`. The
toolkit owns that loop now; this suite proves `bin/phone-reboot-unlock` adds
`--unlock`, forwards the caller's flags and keeps every exit status the toolkit
documents (0 success, 1 still locked, 2 no confirmation, 3 adb/selection,
4 lockout, 5 no usable PIN).
"""

from __future__ import annotations

import json
import unittest

from .harness import Case, Run

EXIT_CODES = (0, 1, 2, 3, 4, 5)

REBOOT = r"""
code=$(cat "$LOG/tool_exit" 2>/dev/null || printf 0)
if [ "$code" = 0 ]; then
  printf '%s\n' \
    '{"serial":"XPLO2EEA0001541","transport":"usb","boot_completed":true,"pm_ready":true,"screen":"on","keyguard":"dismissed","stay_on":"unknown","pin_source":"environment"}'
fi
exit "$code"
"""


class RebootUnlockCase(Case):
    """The shim with a fake phone-reboot: only its argv and status reach us."""

    ASSERTIONS = {
        "test_forwards_exit_codes": 6,
        "test_adds_unlock_and_json": 3,
    }

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.stub("phone-reboot")
        self.sandbox.answer("phone-reboot", REBOOT)

    def run_command(self, *args: str) -> Run:
        return self.sandbox.run_command(
            "phone-reboot-unlock", *args, env={"ANDROID_SERIAL": ""}
        )

    def test_forwards_exit_codes(self) -> None:
        for code in EXIT_CODES:
            self.sandbox.write_log("tool_exit", f"{code}\n")
            run = self.run_command()
            self.assert_exit(run, code, f"exit status {code} is forwarded")

    def test_adds_unlock_and_json(self) -> None:
        self.sandbox.write_log("tool_exit", "0\n")
        run = self.run_command("--yes", "--json")
        self.assert_exit(run, 0, "a confirmed JSON reboot exits 0")
        self.assert_equal(
            json.loads(run.stdout)["boot_completed"],
            True,
            "the toolkit's JSON reaches the caller",
        )
        self.assert_log_line(
            self.sandbox.read_log("phone-reboot.log"),
            "--unlock --yes --json",
            "the shim adds --unlock and forwards the caller's flags in order",
        )


if __name__ == "__main__":
    unittest.main()
