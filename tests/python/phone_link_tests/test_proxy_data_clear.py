"""``phone-proxy-data-clear``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-data-clear.test.sh`` (17
assertions), removed in #137.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from . import fixtures


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_not_installed", 3),
    ShellCase("2", "test_case_02_check_previews", 4),
    ShellCase("3", "test_case_03_refuses_without_yes", 3),
    ShellCase("4", "test_case_04_yes_clears", 4),
    ShellCase("4a", "test_case_04a_vendored_app", 2),
    ShellCase("5", "test_case_05_second_clear", 1),
)

SHELL_ASSERTIONS = 17


class DataClearCase(fixtures.ProxyCase):
    """The app's data, and the tunnel that stops with it."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def phone(self, *, installed: bool = True) -> None:
        fixtures.proxy_app(
            self.sandbox,
            installed=installed,
            pm=False,
            ips="2: wlan0    inet 10.244.108.165/24 brd 10.244.108.255 scope global wlan0\n",
        )
        self.sandbox.remove_log("clear.log")
        if installed:
            self.sandbox.touch_log("data")

    # -- 1 -------------------------------------------------------------
    def test_case_01_not_installed(self) -> None:
        self.phone(installed=False)
        run = self.run_proxy("phone-proxy-data-clear", "--yes")
        self.assert_exit(run, 0, "not installed exits 0")
        self.assert_contains(run, "not installed", "not installed is reported")
        self.assert_true(
            not (self.sandbox.log / "clear.log").exists(),
            "not installed runs no pm clear",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_previews(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-data-clear", "--check")
        self.assert_exit(run, 0, "--check exits 0")
        self.assert_contains(
            run,
            "would run: adb -s XPLO2EEA0001541 shell pm clear org.phonelink.proxy",
            "--check shows the exact command",
        )
        self.assert_true(
            not (self.sandbox.log / "clear.log").exists(), "--check clears nothing"
        )
        self.assert_true((self.sandbox.log / "data").exists(), "--check keeps the data")

    # -- 3 -------------------------------------------------------------
    def test_case_03_refuses_without_yes(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-data-clear")
        self.assert_exit(run, 1, "non-interactive without --yes exits 1")
        self.assert_contains(
            run, "refusing to clear data without --yes", "refusal explains --yes"
        )
        self.assert_true(
            not (self.sandbox.log / "clear.log").exists(), "refusal clears nothing"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_yes_clears(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-data-clear", "--yes")
        self.assert_exit(run, 0, "--yes exits 0")
        self.assert_text_contains(
            self.sandbox.read_log("clear.log"),
            "pm clear org.phonelink.proxy",
            "--yes runs pm clear for the pinned serial",
        )
        self.assert_contains(
            run, "cleared org.phonelink.proxy data", "clearing is reported"
        )
        self.assert_contains(
            run, "tunnel stops within 5 s", "tunnel side effect is stated"
        )

    # -- 4a ------------------------------------------------------------
    def test_case_04a_vendored_app(self) -> None:
        self.phone()
        run = self.run_proxy(
            "phone-proxy-data-clear",
            "--yes",
            env={"PHONE_PROXY_PKG": "com.tokyoxpa3.androidproxy"},
        )
        self.assert_exit(run, 0, "the vendored app is still clearable")
        self.assert_text_contains(
            self.sandbox.read_log("clear.log"),
            "pm clear com.tokyoxpa3.androidproxy",
            "names the vendored package",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_second_clear(self) -> None:
        self.phone()
        run = self.run_proxy("phone-proxy-data-clear", "--yes")
        self.assert_exit(run, 0, "second clear exits 0")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 6)
        self.assertEqual(len({case.section for case in CASES}), 6)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
