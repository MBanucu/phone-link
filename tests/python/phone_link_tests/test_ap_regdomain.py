"""phone-ap-regdomain, case for case with phone-ap-regdomain.test.sh.

The shell suite this replaced proved that the captured ``iw reg get`` and
``iw phy`` fixtures parse country 00 (149 passive) and DE (149 allowed), that
the per-channel wiphy list wins over a stale global domain, that an unreadable
domain is unknown rather than a block, and that the doctor's ``ap_channel``
warns in country 00 and is ok in DE on a host without the AP profile, is ok on
2.4 GHz, and skips a missing ``iw``.  It no longer skips for the profile being
off (#173).  ``CASES`` names each numbered section and its assertion count.

The library sections run the same here-doc Python the shell suite ran; the
doctor section installs one local ``iw`` answer and calls ``ap.check`` the way
the doctor does.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from .harness import PYTHONPATH, ROOT, Case, Run


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_iw_reg", 1),
    ShellCase("2", "test_case_02_iw_phy", 1),
    ShellCase("3", "test_case_03_unknown", 1),
    ShellCase("4", "test_case_04_doctor", 8),
)

SHELL_ASSERTIONS = 11

IW = r"""
case "$*" in
  "dev wlp110s0 info") printf 'Interface wlp110s0\n\twiphy 0\n' ;;
  "phy phy0 channels") cat "$LOG/iw_phy" 2>/dev/null ;;
  "reg get") cat "$LOG/iw_reg" 2>/dev/null ;;
  "dev wlp110s0 station dump") : ;;
esac
"""

IW_REG = """
import sys
from pathlib import Path

from phone_link import regdomain

fixtures = Path(sys.argv[1])
zero = (fixtures / "iw-reg-country-00.txt").read_text()
de = (fixtures / "iw-reg-country-de.txt").read_text()

v = regdomain.evaluate("a", 149, reg_get=zero)
assert v.country == "00", v
assert v.allowed is False and v.reason == "passive-only", v

v = regdomain.evaluate("a", 149, reg_get=de)
assert v.country == "DE", v
assert v.allowed is True and v.reason == "", v

# 2.4 GHz is untouched by the 5 GHz flags.
v = regdomain.evaluate("bg", 6, reg_get=zero)
assert v.allowed is True, v
v = regdomain.evaluate("bg", 1, reg_get=de)
assert v.allowed is True, v

for band, channel in (("a", 36), ("a", 149), ("bg", 1), ("bg", 13)):
    assert regdomain.channel_label(band, channel).startswith("channel "), band
"""

IW_PHY = """
import sys
from pathlib import Path

from phone_link import regdomain

fixtures = Path(sys.argv[1])
zero_reg = (fixtures / "iw-reg-country-00.txt").read_text()
zero_phy = (fixtures / "iw-phy-channels-country-00.txt").read_text()
de_phy = (fixtures / "iw-phy-channels-country-de.txt").read_text()

v = regdomain.evaluate("a", 149, phy_channels=zero_phy, reg_get=zero_reg, phy="phy0")
assert v.allowed is False and v.reason == "passive-only", v
assert v.country == "00", v

v = regdomain.evaluate("a", 149, phy_channels=de_phy, reg_get=zero_reg, phy="phy0")
assert v.allowed is True, v
# The phy list wins over the stale global domain: that is what makes a
# self-managed card work when the global country is still 00.
assert v.country == "00", v

v = regdomain.evaluate("a", 165, phy_channels=zero_phy, reg_get=zero_reg, phy="phy0")
assert v.allowed is False and v.reason == "passive-only", v

channels = regdomain.parse_phy_channels(zero_phy)
assert channels[149] == "passive-only", channels.get(149)
assert channels[14] == "disabled", channels.get(14)
assert channels[1] == "", channels.get(1)

# A channel the device does not list is not usable, even if the country list
# happens to have a range for it.
v = regdomain.evaluate("a", 32, phy_channels=de_phy, reg_get=zero_reg, phy="phy0")
assert v.allowed is False and v.reason == "not supported by this device", v
"""

UNKNOWN = """
from phone_link import regdomain

for verdict in (
    regdomain.evaluate("a", 149),
    regdomain.evaluate("a", 149, phy_channels="", reg_get=""),
):
    assert verdict.allowed is None, verdict
    assert verdict.country == "", verdict

assert 'phoneLink.ap.country = "DE"' in regdomain.remediation("00")
assert 'iw reg set DE' in regdomain.remediation("00")
assert 'phoneLink.ap.country = "FR"' in regdomain.remediation("FR")
assert 'iw reg set FR' in regdomain.remediation("FR")
"""

DOCTOR = """
import os
import sys
from pathlib import Path

from phone_doctor.checks import ap
from phone_doctor.context import Context

fixtures = Path(sys.argv[1])
log = Path(sys.argv[2])
stubs = sys.argv[3]
marker = log / "ap-profile"

CASES = (
    ("warn-00", "country-00", "a", "149", False),
    ("ok-de", "country-de", "a", "149", False),
    ("ok-bg", "country-00", "bg", "6", True),
)


def result(name):
    items = ap.check(ctx)
    for item in items:
        if item.cid == "ap_channel":
            print(f"{name}|{item.status.value}|{item.detail}")
        elif item.cid == "ap_units":
            print(f"{name}|units|{item.status.value}|{item.detail}")
    if not any(item.cid == "ap_channel" for item in items):
        raise AssertionError(f"no ap_channel in {name}")


for name, capture, band, channel, enabled in CASES:
    (log / "iw_reg").write_text((fixtures / f"iw-reg-{capture}.txt").read_text())
    (log / "iw_phy").write_text(
        (fixtures / f"iw-phy-channels-{capture}.txt").read_text()
    )
    if enabled:
        marker.write_text("phonelink\\n")
    elif marker.exists():
        marker.unlink()
    ctx = Context(
        {
            "PATH": f"{stubs}:{os.environ.get('PATH', '')}",
            "STUBS": stubs,
            "LOG": str(log),
            "PHONE_CONFIG_FILE": str(log / "nonexistent"),
            "PHONE_AP_DECLARATIVE": str(marker),
            "PHONE_AP_IF": "wlp110s0",
            "PHONE_AP_BAND": band,
            "PHONE_AP_CHANNEL": channel,
        }
    )
    result(name)

# No iw in PATH: skip, not warn and not a crash.  No AP profile either, to
# prove the profile is not what gates the check.
if marker.exists():
    marker.unlink()
ctx = Context(
    {
        "PATH": "/nonexistent",
        "PHONE_CONFIG_FILE": str(log / "nonexistent"),
        "PHONE_AP_DECLARATIVE": str(marker),
        "PHONE_AP_IF": "wlp110s0",
    }
)
result("skip-no-iw")
"""


class ApRegdomainCase(Case):
    """The regdomain sandbox: the captured fixtures and one local iw answer."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.fixtures = ROOT / "tests" / "fixtures"
        self.sandbox.stub("iw")
        self.sandbox.answer("iw", IW)

    def run_code(self, code: str, *args: str) -> Run:
        return self.sandbox.run_python(code, *args, env={"PYTHONPATH": PYTHONPATH})

    # -- 1 -------------------------------------------------------------
    def test_case_01_iw_reg(self) -> None:
        run = self.run_code(IW_REG, str(self.fixtures))
        self.assert_exit(
            run,
            0,
            "iw reg get parses country 00 (149 passive) and DE (149 allowed)",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_iw_phy(self) -> None:
        run = self.run_code(IW_PHY, str(self.fixtures))
        self.assert_exit(
            run,
            0,
            "iw phy channels parses no-IR, disabled and self-managed cases",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_unknown(self) -> None:
        run = self.run_code(UNKNOWN)
        self.assert_exit(
            run, 0, "an unreadable domain is unknown, and the fix names the country"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_doctor(self) -> None:
        run = self.run_code(
            DOCTOR, str(self.fixtures), str(self.sandbox.log), str(self.sandbox.bin)
        )
        self.assert_exit(run, 0, "the doctor runs ap_channel without an AP state")
        self.assert_contains(
            run,
            "warn-00|warn|channel 149 (5 GHz, band a) is passive-only "
            "in regulatory domain 00",
            "country 00 with 149 warns",
        )
        self.assert_matches(
            run,
            r"^warn-00\|warn\|.*phoneLink\.ap\.country = \"DE\".*iw reg set DE.*2\.4 GHz",
            "the warning names both fixes",
        )
        self.assert_contains(
            run,
            "ok-de|ok|channel 149 (5 GHz, band a) allowed in regulatory domain DE",
            "country DE with 149 is ok",
        )
        self.assert_contains(
            run,
            "ok-bg|ok|channel 6 (2.4 GHz, band bg) allowed",
            "2.4 GHz is ok in country 00",
        )
        self.assert_contains(
            run,
            "warn-00|units|skip|phoneLink.ap is off",
            "the unit checks still skip without the profile",
        )
        self.assert_absent(
            run,
            r"^warn-00\|skip\|",
            "the channel check does not skip for the AP profile being off",
        )
        self.assert_contains(
            run, "skip-no-iw|skip|iw not installed", "missing iw skips ap_channel"
        )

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
        self.assertEqual(len(CASES), 4)
        self.assertEqual(len({case.section for case in CASES}), 4)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
