"""phone-ap-fallback, case for case with phone-ap-fallback.test.sh.

The shell suite this replaced proved that the one-shot 2.4 GHz fallback leaves
an already-active AP alone, changes only band/channel/width, records the reason
in a 0644 state file before touching the profile, does not sleep under
``--now``, refuses a second attempt in the same boot, waits and returns early
on the boot path, refuses bad settings, and records a failed modify or
activation so the boot cannot loop.  ``CASES`` names each numbered section and
its assertion count.

nmcli, sleep and date are local answers: the active list is a file, the modify
and up calls can be made to fail, and the sleep counter lets a case prove how
long the boot path waited.
"""

from __future__ import annotations

import shutil
import sys
import unittest
from dataclasses import dataclass

from .harness import PYTHONPATH, Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_active", 3),
    ShellCase("2", "test_case_02_now", 6),
    ShellCase("3", "test_case_03_once_per_boot", 2),
    ShellCase("4", "test_case_04_boot_returns_early", 3),
    ShellCase("5", "test_case_05_boot_waits", 2),
    ShellCase("6", "test_case_06_bad_settings", 4),
    ShellCase("7", "test_case_07_modify_fails", 2),
    ShellCase("8", "test_case_08_activation_fails", 2),
    ShellCase("9", "test_case_09_unknown_argument", 1),
)

SHELL_ASSERTIONS = 25

NMCLI = r"""
case "$*" in
  "-t -f NAME connection show --active")
    [ -f "$LOG/active" ] && cat "$LOG/active"
    ;;
  "connection modify "*)
    [ -f "$LOG/modify_fail" ] && exit 1
    ;;
  "connection up "*)
    [ -f "$LOG/up_fail" ] && exit 1
    printf '%s\n' "${!#}" >>"$LOG/active"
    ;;
esac
exit 0
"""

SLEEP = r"""
count=$(( $(cat "$LOG/sleep_count" 2>/dev/null || echo 0) + 1 ))
printf '%s\n' "$count" >"$LOG/sleep_count"
if [ -f "$LOG/become_active_after" ] &&
  [ "$count" -ge "$(cat "$LOG/become_active_after")" ]; then
  cat "$LOG/becomes_active_connection" >"$LOG/active"
fi
"""

DATE = "printf '2026-11-28T12:00:00Z\\n'\n"


class ApFallbackCase(Case):
    """The fallback sandbox: nmcli, sleep and date, with one state file."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        for name, answer in (("nmcli", NMCLI), ("sleep", SLEEP), ("date", DATE)):
            self.sandbox.stub(name)
            self.sandbox.answer(name, answer)
        self.state = self.sandbox.root / "run" / "phone-link" / "ap-fallback"

    def reset(self) -> None:
        shutil.rmtree(self.sandbox.log, ignore_errors=True)
        self.sandbox.log.mkdir()
        try:
            self.state.unlink()
        except OSError:
            pass

    def run_fallback(
        self,
        *args: str,
        channel: str = "1",
        width: str = "20",
        delay: str = "3",
        env: dict[str, str] | None = None,
    ) -> Run:
        merged = {
            "PHONE_AP_CON": "phonelink",
            "PHONE_AP_FALLBACK_STATE": str(self.state),
            "PHONE_AP_FALLBACK_CHANNEL": channel,
            "PHONE_AP_FALLBACK_WIDTH": width,
            "PHONE_AP_FALLBACK_DELAY": delay,
            "PYTHONPATH": PYTHONPATH,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if env:
            merged.update(env)
        return self.sandbox.execute(
            [self.python, "-m", "phone_link.unit.ap_fallback", *args], env=merged
        )

    @property
    def python(self) -> str:
        return sys.executable or "python3"

    def nmcli(self) -> str:
        return self.sandbox.read_log("nmcli.log")

    def sleeps(self) -> str:
        return self.sandbox.read_log("sleep_count").strip()

    # -- 1 -------------------------------------------------------------
    def test_case_01_active(self) -> None:
        self.reset()
        self.sandbox.write_log("active", "phonelink\n")
        run = self.run_fallback()
        self.assert_exit(run, 0, "an active AP exits 0")
        self.assert_text_absent(
            self.nmcli(), "connection modify", "an active AP is left alone"
        )
        self.assert_false(self.state.exists(), "an active AP writes no state")

    # -- 2 -------------------------------------------------------------
    def test_case_02_now(self) -> None:
        self.reset()
        run = self.run_fallback("--now", "--reason", "5 GHz blocked")
        self.assert_exit(run, 0, "a failed 5 GHz AP falls back")
        self.assert_text_contains(
            self.nmcli(),
            "connection modify phonelink 802-11-wireless.band bg "
            "802-11-wireless.channel 1 802-11-wireless.channel-width 20",
            "the fallback changes only band, channel and width",
        )
        self.assert_text_contains(
            self.nmcli(),
            "connection up phonelink",
            "the fallback activates the profile",
        )
        self.assert_text_contains(
            self.state.read_text(encoding="utf-8"),
            "reason=5 GHz blocked",
            "the state file records the reason",
        )
        self.assert_equal(
            oct(self.state.stat().st_mode & 0o777)[2:],
            "644",
            "the state file is 0644 like the shell redirect",
        )
        self.assert_equal(
            self.sandbox.read_log("sleep.log"), "", "--now does not sleep"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_once_per_boot(self) -> None:
        self.reset()
        self.run_fallback("--now")
        # The 5 GHz retry failing again must not get a second 2.4 GHz attempt:
        # make the AP look down as it would after a failed re-activation.
        (self.sandbox.log / "active").unlink(missing_ok=True)
        run = self.run_fallback("--now")
        self.assert_true(run.code != 0, "a second attempt refuses")
        modifies = [
            line for line in self.nmcli().splitlines() if "connection modify" in line
        ]
        self.assert_equal(
            str(len(modifies)), "1", "the second attempt does not touch the profile"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_boot_returns_early(self) -> None:
        self.reset()
        self.sandbox.write_log("become_active_after", "1\n")
        self.sandbox.write_log("becomes_active_connection", "phonelink\n")
        run = self.run_fallback()
        self.assert_exit(run, 0, "the boot path exits 0 when 5 GHz comes up")
        self.assert_equal(
            self.sleeps(), "1", "the boot path returns as soon as the AP is active"
        )
        self.assert_text_absent(
            self.nmcli(),
            "connection modify",
            "the boot path changes nothing when 5 GHz comes up",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_boot_waits(self) -> None:
        self.reset()
        run = self.run_fallback(delay="2")
        self.assert_exit(run, 0, "the boot path falls back after the delay")
        self.assert_equal(
            self.sleeps(), "2", "the boot path waits the configured delay"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_bad_settings(self) -> None:
        self.reset()
        run = self.run_fallback("--now", channel="0")
        self.assert_true(run.code != 0, "channel 0 is refused")
        run = self.run_fallback("--now", channel="12")
        self.assert_true(run.code != 0, "channel 12 is refused")
        run = self.run_fallback("--now", width="80")
        self.assert_true(run.code != 0, "80 MHz is refused")
        self.assert_text_absent(
            self.nmcli(), "connection modify", "bad settings leave the profile alone"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_modify_fails(self) -> None:
        self.reset()
        self.sandbox.touch_log("modify_fail")
        run = self.run_fallback("--now")
        self.assert_true(run.code != 0, "a failed modify fails")
        self.assert_true(
            bool(self.sandbox.read_file(self.state)),
            "a failed modify still records the attempt",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_activation_fails(self) -> None:
        self.reset()
        self.sandbox.touch_log("up_fail")
        run = self.run_fallback("--now")
        self.assert_true(run.code != 0, "a failed activation fails")
        self.assert_true(
            bool(self.sandbox.read_file(self.state)),
            "a failed activation records the attempt",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_unknown_argument(self) -> None:
        self.reset()
        run = self.run_fallback("--bogus")
        self.assert_true(run.code != 0, "an unknown argument fails")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual(
            {case.test for case in CASES}, names, "CASES and the test methods disagree"
        )
        self.assertEqual(len(CASES), 9)
        self.assertEqual(len({case.section for case in CASES}), 9)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
