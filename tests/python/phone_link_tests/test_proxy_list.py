"""``phone-proxy-switch --list`` for a stopped service.

The shell original was ``tests/phone-proxy-list.test.sh`` (22 assertions),
removed in #137. It proves the list says "service stopped, these are saved"
instead of two empty lists, and that the live dump still wins.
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
    ShellCase("1", "test_case_01_stopped_index", 11),
    ShellCase("2", "test_case_02_old_app", 2),
    ShellCase("3", "test_case_03_empty_index", 1),
    ShellCase("4", "test_case_04_live_dump_wins", 3),
    ShellCase("5", "test_case_05_gated_service", 2),
    ShellCase("6", "test_case_06_unknown_index_version", 1),
    ShellCase("7", "test_case_07_foreign_user", 2),
)

SHELL_ASSERTIONS = 22

INDEX = (
    "auto_start true\n"
    "saved_index_version 1\n"
    "saved_index_count 2\n"
    "saved_index TXkgUGhvbmU= 1080 cHJveHk= 0 1 UGhvbmVMaW5r 0\n"
    "saved_index ZmFzdA== 2000 ~ 1 0 UGhvbmVMaW5r 1\n"
)
RUNNING = (
    "  state       listening on 0.0.0.0:1080 · 0 clients\n"
    "  running     port 1080 · ↓ 0 B · ↑ 0 B · 0 clients\n"
    '  saved       "daily" — port 1080 · SSID PhoneLink · user proxy · '
    "auto-start on · wireless debugging off\n"
)
GATED = (
    "  state       waiting for an allowed network\n"
    '  saved       "daily" — port 1080 · SSID PhoneLink · user proxy · '
    "auto-start on · wireless debugging off\n"
)


class ListCase(fixtures.ProxyCase):
    """The panel's view: the app's index or the live dump, never a guess."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def phone(self, *, dump: str = "", state: str = "") -> None:
        fixtures.proxy_app(self.sandbox, pm=False, dump=dump, state=state)

    def payload(self, run):
        return self.json_stdout(run)

    # -- 1 -------------------------------------------------------------
    def test_case_01_stopped_index(self) -> None:
        self.phone(state=INDEX)
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.payload(run)
        self.assert_exit(run, 0, "a stopped service exits 0")
        self.assert_equal(
            str(data["service"]), "stopped", "says the service is stopped"
        )
        self.assert_equal(str(len(data["running"])), "0", "no running listeners")
        self.assert_equal(
            str(len(data["saved"])), "2", "both saved proxies are reported"
        )
        self.assert_equal(
            str(data["saved"][0]["name"]), "My Phone", "a name with a space decodes"
        )
        self.assert_equal(
            str(data["saved"][0]["port"]), "1080", "the first port is reported"
        )
        self.assert_equal(str(data["saved"][0]["user"]), "proxy", "the user decodes")
        self.assert_equal(
            str(data["saved"][1]["anonymous"]), "True", "the anonymous flag survives"
        )
        self.assert_equal(
            str(all(not entry["running"] for entry in data["saved"])),
            "True",
            "saved proxies are not claimed to be running",
        )
        self.assert_equal(
            str(all(entry["offerable"] for entry in data["saved"])),
            "True",
            "both are offerable with the laptop credentials",
        )
        self.assert_absent(run, "s3cret", "the password stays out of the list")

    # -- 2 -------------------------------------------------------------
    def test_case_02_old_app(self) -> None:
        self.phone(state="auto_start true\nport 1080\n")
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.payload(run)
        self.assert_equal(
            str(data["service"]), "stopped", "an old app still says stopped"
        )
        self.assert_equal(str(data["saved"]), "[]", "an old app has no index to report")

    # -- 3 -------------------------------------------------------------
    def test_case_03_empty_index(self) -> None:
        self.phone(
            state="saved_index_version 1\nsaved_index_count 0\nsaved_index none\n"
        )
        run = self.run_proxy("phone-proxy-switch", "--list")
        self.assert_equal(
            str(self.payload(run)["saved"]),
            "[]",
            "an empty index reports no saved proxies",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_live_dump_wins(self) -> None:
        self.phone(dump=RUNNING, state=INDEX)
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.payload(run)
        self.assert_equal(
            str(data["service"]), "running", "a running service says running"
        )
        self.assert_equal(
            str([entry["name"] for entry in data["saved"]]),
            "['daily']",
            "the live saved list wins over the index",
        )
        self.assert_equal(
            str(data["running"]), "[1080]", "the live listener is reported"
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_gated_service(self) -> None:
        self.phone(dump=GATED, state=INDEX)
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.payload(run)
        self.assert_equal(str(data["service"]), "gated", "a gated service says gated")
        self.assert_equal(
            str(data["saved"][0]["name"]),
            "daily",
            "a gated service still lists what is saved",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_unknown_index_version(self) -> None:
        self.phone(
            state=(
                "saved_index_version 2\n"
                "saved_index_count 1\n"
                "saved_index ZmFzdA== 2000 ~ 1 0 UGhvbmVMaW5r 1\n"
            )
        )
        run = self.run_proxy("phone-proxy-switch", "--list")
        self.assert_equal(
            str(self.payload(run)["saved"]), "[]", "an unknown index version is ignored"
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_foreign_user(self) -> None:
        self.phone(
            state=(
                "auto_start false\n"
                "saved_index_version 1\n"
                "saved_index_count 1\n"
                "saved_index b3RoZXI= 3000 YWxpY2U= 0 0 UGhvbmVMaW5r 0\n"
            )
        )
        run = self.run_proxy("phone-proxy-switch", "--list")
        self.assert_equal(
            str(self.payload(run)["saved"][0]["offerable"]),
            "False",
            "a foreign user is not offerable",
        )
        self.assert_contains(run, "it uses user alice", "the refusal names the user")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 7)
        self.assertEqual(len({case.section for case in CASES}), 7)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
