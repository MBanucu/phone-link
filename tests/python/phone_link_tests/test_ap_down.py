"""phone-ap-down, case for case with phone-ap-down.test.sh.

The shell suite this replaced proved that stopping the AP is the whole command:
it leaves the radio free, never joins a network, undoes a runtime 2.4 GHz
fallback, reports a failed stop, refuses an unknown flag (the removed
``--client`` included), and that the pure AP-state parser the Status page uses
reads the profile and ``iw``.  ``CASES`` names each numbered section and its
assertion count.

nmcli, id and sudo are local answers because this command only reads the
active connection and stops the profile; the AP-up suite's phone is not the
same one.
"""

from __future__ import annotations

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
    ShellCase("1", "test_case_01_default", 4),
    ShellCase("2", "test_case_02_fallback_state", 4),
    ShellCase("3", "test_case_03_failed_stop", 3),
    ShellCase("4", "test_case_04_help", 4),
    ShellCase("5", "test_case_05_unknown_flags", 6),
    ShellCase("6", "test_case_06_ap_state_parser", 1),
)

SHELL_ASSERTIONS = 22

ID = "printf '0\\n'\n"

NMCLI = r"""
case "$*" in
  "connection down phonelink")
    [ "${FAIL_DOWN:-0}" = 1 ] && exit 1
    ;;
  "-t -f NAME,DEVICE con show --active") printf 'phonelink:wlp110s0\n' ;;
esac
exit 0
"""

AP_STATE = """
from phone_link.ap_state import ap_is_on

assert ap_is_on("phonelink:wlp110s0\\n", "", "phonelink")
assert ap_is_on("", "Interface wlp110s0\\n\\ttype AP\\n", "phonelink")
assert not ap_is_on("Wired connection 1:eth0\\n", "", "phonelink")
assert not ap_is_on("", "Interface wlp110s0\\n\\ttype managed\\n", "phonelink")
assert not ap_is_on("", "", "phonelink")
"""


class ApDownCase(Case):
    """The down-command sandbox: id, nmcli and sudo, one call log each."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.stub("id")
        self.sandbox.answer("id", ID)
        self.sandbox.stub("nmcli")
        self.sandbox.answer("nmcli", NMCLI)
        self.sandbox.stub("sudo")
        self.sandbox.answer("sudo", 'exec "$@"\n')
        self.sandbox.env["PHONE_AP_CON"] = "phonelink"
        # The removed hotspot join must not come back through an inherited
        # override; the sandbox already drops every host PHONE_* variable.
        self.sandbox.env.pop("PHONE_HOTSPOT_CON", None)

    def run_down(self, *args: str, env: dict[str, str] | None = None) -> Run:
        return self.sandbox.run_command("phone-ap-down", *args, env=env)

    def nmcli(self) -> str:
        return self.sandbox.read_log("nmcli.log")

    # -- 1 -------------------------------------------------------------
    def test_case_01_default(self) -> None:
        run = self.run_down()
        self.assert_exit(run, 0, "the default run exits 0")
        self.assert_log_line(
            self.nmcli(), "connection down phonelink", "the default run stops the AP"
        )
        self.assert_text_absent(
            self.nmcli(), "connection up ", "the default run never joins a network"
        )
        self.assert_contains(
            run,
            "Wi-Fi is free for NetworkManager to scan and join",
            "the default run reports the free radio",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_fallback_state(self) -> None:
        state = self.sandbox.root / "fallback.state"
        state.write_text("attempted=now\n", encoding="utf-8")
        run = self.run_down(
            env={
                "PHONE_AP_FALLBACK": "1",
                "PHONE_AP_FALLBACK_STATE": str(state),
                "PHONE_AP_BAND": "a",
                "PHONE_AP_CHANNEL": "149",
                "PHONE_AP_CHANNEL_WIDTH": "80",
            }
        )
        self.assert_exit(run, 0, "a fallback run still stops the AP")
        self.assert_log_line(
            self.nmcli(),
            "connection modify phonelink 802-11-wireless.band a "
            "802-11-wireless.channel 149 802-11-wireless.channel-width 80",
            "down restores the declared band and channel",
        )
        self.assert_false(state.exists(), "down clears the fallback state")
        self.assert_contains(
            run,
            "next phone-ap-up tries 5 GHz again",
            "down says the next up retries 5 GHz",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_failed_stop(self) -> None:
        run = self.run_down(env={"FAIL_DOWN": "1"})
        self.assert_exit(run, 1, "a failed AP stop exits non-zero")
        self.assert_contains(
            run, "could not stop phonelink", "a failed AP stop is reported"
        )
        self.assert_text_absent(
            self.nmcli(), "connection up ", "a failed AP stop still joins nothing"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_help(self) -> None:
        run = self.run_down("--help")
        self.assert_exit(run, 0, "--help exits 0")
        self.assert_matches(run, r"^usage: phone-ap-down", "--help prints the usage")
        self.assert_absent(run, r"--client", "--help does not mention the removed flag")
        self.assert_equal(self.nmcli(), "", "--help changes nothing")

    # -- 5 -------------------------------------------------------------
    def test_case_05_unknown_flags(self) -> None:
        for flag in ("--bogus", "--client"):
            self.sandbox.remove_log("nmcli.log")
            run = self.run_down(flag)
            self.assert_exit(run, 1, f"{flag} exits non-zero")
            self.assert_contains(run, f"unknown argument: {flag}", f"{flag} is named")
            self.assert_equal(self.nmcli(), "", f"{flag} changes nothing")

    # -- 6 -------------------------------------------------------------
    def test_case_06_ap_state_parser(self) -> None:
        run = self.sandbox.run_python(AP_STATE, env={"PYTHONPATH": PYTHONPATH})
        self.assert_exit(run, 0, "the AP-state parser reads the profile and iw")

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
        self.assertEqual(len(CASES), 6)
        self.assertEqual(len({case.section for case in CASES}), 6)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
