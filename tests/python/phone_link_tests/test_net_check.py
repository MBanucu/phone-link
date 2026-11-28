"""net-check, case for case with tests/net-check.test.sh.

The shell suite this replaced proved that a fresh cache-busting URL reaches the
internet through curl, Chrome and Nix, that each failure is reported without
stopping the other probes, and that a missing binary is named.  The stub PATH
holds only the three fakes plus the host tools the shim needs, so a real Chrome
or Nix cannot make a "missing binary" case pass for the wrong reason.
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest
from dataclasses import dataclass

from .harness import BASH, BIN, Case


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_all_reach_the_internet", 8),
    ShellCase("2", "test_case_02_curl_fails", 3),
    ShellCase("3", "test_case_03_missing_chrome", 2),
    ShellCase("4", "test_case_04_chrome_without_the_page", 2),
    ShellCase("5", "test_case_05_nix_cannot_fetch", 2),
    ShellCase("6", "test_case_06_nix_wrong_page", 1),
    ShellCase("7", "test_case_07_missing_nix", 2),
    ShellCase("8", "test_case_08_help", 1),
)

SHELL_ASSERTIONS = 21

CURL = r"""
printf '%s\n' "$*" >"$LOG/curl.argv"
cat "$LOG/code" 2>/dev/null || printf '000'
"""

BROWSER = r"""
printf '%s\n' "$*" >"$LOG/chrome.argv"
case "$(cat "$LOG/chrome.mode" 2>/dev/null || echo ok)" in
  ok) printf '<html><title>Example Domain</title></html>\n' ;;
  empty) printf '<html><title>Captive portal</title></html>\n' ;;
  die) exit 1 ;;
esac
"""

NIX = r"""
printf '%s\n' "$*" >"$LOG/nix.argv"
case "$(cat "$LOG/nix.mode" 2>/dev/null || echo ok)" in
  ok) printf '<html><title>Example Domain</title></html>\n' ;;
  empty) printf '<html><title>Captive portal</title></html>\n' ;;
  die) exit 1 ;;
esac
"""


class NetCheckCase(Case):
    """The net-check sandbox: three fakes, no real browser or Nix."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.stub("curl")
        self.sandbox.answer("curl", CURL)
        self.sandbox.stub("google-chrome")
        self.sandbox.answer("google-chrome", BROWSER)
        self.sandbox.stub("nix")
        self.sandbox.answer("nix", NIX)
        # The script gets only the stubs: falling back to a real google-chrome
        # or nix would make the missing-binary cases pass for the wrong reason.
        # The stubs still need these host tools, and the shim an interpreter.
        for tool in ("timeout", "date", "grep", "readlink", "dirname", "cat"):
            found = shutil.which(tool)
            if found is None:
                self.fail(f"the suite needs {tool} on PATH")
            (self.sandbox.bin / tool).symlink_to(found)
        (self.sandbox.bin / "python3").symlink_to(sys.executable or "python3")
        self.reset_state()

    def reset_state(self) -> None:
        self.sandbox.write_log("code", "200")
        self.sandbox.write_log("chrome.mode", "ok")
        self.sandbox.write_log("nix.mode", "ok")
        for name in ("curl.argv", "chrome.argv", "nix.argv"):
            self.sandbox.remove_log(name)
        # Restore binaries hidden by the missing-tool cases. Removing the file
        # is what makes `have` fail; a non-executable PATH entry is still found.
        for name in ("google-chrome", "nix"):
            hidden = self.sandbox.root / f"{name}.hidden"
            if hidden.exists():
                os.replace(hidden, self.sandbox.bin / name)

    def run_net_check(self, *args: str):
        return self.sandbox.execute(
            [BASH, str(BIN / "net-check"), *args],
            env={"PATH": str(self.sandbox.bin)},
        )

    def hide(self, name: str) -> None:
        os.replace(self.sandbox.bin / name, self.sandbox.root / f"{name}.hidden")

    # -- 1 -------------------------------------------------------------
    def test_case_01_all_reach_the_internet(self) -> None:
        run = self.run_net_check()
        self.assert_exit(run, 0, "all tools exiting 0")
        self.assert_matches(
            run,
            r"curl:    https://example\.com/\?net-check=[0-9]* = 200",
            "curl fetch reported",
        )
        self.assert_matches(
            run,
            r"chrome:  google-chrome loaded https://example\.com/\?net-check=[0-9]*",
            "chrome fetch reported",
        )
        self.assert_matches(
            run,
            r"nix:     builtins\.fetchurl loaded https://example\.com/\?net-check=[0-9]*",
            "nix fetch reported",
        )
        self.assert_contains(
            run,
            "verdict: the internet is reachable with curl, chrome and nix",
            "verdict says reachable",
        )
        chrome_argv = self.sandbox.read_log("chrome.argv")
        self.assert_equal(
            ("--headless" in chrome_argv, "--dump-dom" in chrome_argv),
            (True, True),
            "chrome runs headless and dumps the DOM",
        )
        self.assert_text_contains(
            self.sandbox.read_log("nix.argv"),
            "builtins.fetchurl",
            "nix uses builtins.fetchurl",
        )
        self.assert_equal(
            (
                "net-check=" in self.sandbox.read_log("curl.argv"),
                "net-check=" in self.sandbox.read_log("chrome.argv"),
                "net-check=" in self.sandbox.read_log("nix.argv"),
            ),
            (True, True, True),
            "every tool gets a cache-busting URL",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_curl_fails(self) -> None:
        self.sandbox.write_log("code", "000")
        run = self.run_net_check()
        self.assert_exit(run, 1, "curl failure exits 1")
        self.assert_matches(run, r"curl:    .* = 000", "curl failure reported")
        self.assert_equal(
            (
                "chrome:  google-chrome loaded" in run.output,
                "nix:     builtins.fetchurl loaded" in run.output,
            ),
            (True, True),
            "chrome and nix still run",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_missing_chrome(self) -> None:
        self.hide("google-chrome")
        run = self.run_net_check()
        self.assert_exit(run, 1, "missing chrome exits 1")
        self.assert_contains(
            run, "chrome:  no google-chrome", "missing chrome reported"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_chrome_without_the_page(self) -> None:
        self.sandbox.write_log("chrome.mode", "empty")
        run = self.run_net_check()
        self.assert_exit(run, 1, "chrome without the page exits 1")
        self.assert_contains(
            run,
            "chrome:  google-chrome could not load",
            "chrome failure reported",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_nix_cannot_fetch(self) -> None:
        self.sandbox.write_log("nix.mode", "die")
        run = self.run_net_check()
        self.assert_exit(run, 1, "nix failure exits 1")
        self.assert_contains(
            run,
            "nix:     builtins.fetchurl could not load",
            "nix failure reported",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_nix_wrong_page(self) -> None:
        self.sandbox.write_log("nix.mode", "empty")
        run = self.run_net_check()
        self.assert_exit(run, 1, "nix without the page exits 1")

    # -- 7 -------------------------------------------------------------
    def test_case_07_missing_nix(self) -> None:
        self.hide("nix")
        run = self.run_net_check()
        self.assert_exit(run, 1, "missing nix exits 1")
        self.assert_contains(run, "nix:     not installed", "missing nix reported")

    # -- 8 -------------------------------------------------------------
    def test_case_08_help(self) -> None:
        run = self.run_net_check("--help")
        self.assert_exit(run, 0, "--help exits 0")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual(
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 8)
        self.assertEqual(len({case.section for case in CASES}), 8)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
