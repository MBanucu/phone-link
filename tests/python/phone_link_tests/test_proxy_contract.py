"""``phone-proxy-contract``, case for case with the shell suite.

The shell original was ``tests/phone-proxy-contract.test.sh`` (35 assertions),
removed in #137. The app's contract version is pure parsing with Python
coverage from #112, so only the command-level cases are here.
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
    ShellCase("1", "test_case_01_contract_one", 5),
    ShellCase("1b", "test_case_01b_dump_fallback", 1),
    ShellCase("1c", "test_case_01c_malformed_import", 3),
    ShellCase("2", "test_case_02_contract_zero", 8),
    ShellCase("2b", "test_case_02b_stale_state_install", 3),
    ShellCase("2c", "test_case_02c_published_contract_install", 2),
    ShellCase("2c-2", "test_case_02c2_installed_contract", 1),
    ShellCase("3", "test_case_03_newer_app", 6),
    ShellCase("4", "test_case_04_list_payload", 4),
    ShellCase("4b", "test_case_04b_unknown_contract", 2),
)

SHELL_ASSERTIONS = 35

RUNNING = (
    "  contract_version 1\n"
    "  state       listening on 0.0.0.0:1081 · 0 clients\n"
    "  running     port 1081 · ↓ 0 B · ↑ 0 B · 0 clients\n"
    '  saved       "daily" — port 1081 · SSID PhoneLink · user proxy · '
    "auto-start on · wireless debugging off\n"
)


class ContractCase(fixtures.ProxyCase):
    """The contract line in state.txt and in the service dump."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env["PHONE_PROXY_TRANSFER_WAIT"] = "1"
        fixtures.proxy_app(self.sandbox, devices=fixtures.TEST_DEVICES, version="0.1.0")
        self.sandbox.write_log("doc.json", fixtures.proxy_document())
        self.sandbox.write_log("import_count", "1")
        self.sandbox.write_file(self.sandbox.root / "local.apk", "apkbytes")

    def fresh(self) -> None:
        for name in (
            "adb.log",
            "actions",
            "state",
            "dump",
            "local_port",
            "server.pid",
            "mode",
            "imported.json",
            "backup.json",
            "export.json",
            "none.json",
            "python.err",
        ):
            self.sandbox.remove_log(name)
        self.sandbox.touch_log("actions")
        self.sandbox.touch_log("adb.log")

    # -- 1 -------------------------------------------------------------
    def test_case_01_contract_one(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "contract_version 1\nauto_start true\n")
        self.sandbox.write_log("dump", "")
        run = self.run_proxy(
            "phone-proxy-export", "--out", str(self.sandbox.log / "export.json")
        )
        self.assert_exit(run, 0, "contract 1 lets an export run")
        self.assert_equal(
            self.sandbox.read_log("export.json"),
            fixtures.proxy_document(),
            "the export writes the phone's document",
        )
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "action.EXPORT",
            "the export reaches the app",
        )
        run = self.run_proxy(
            "phone-proxy-import", str(self.sandbox.log / "export.json")
        )
        self.assert_exit(run, 0, "contract 1 lets an import run")
        self.assert_equal(
            self.sandbox.read_log("imported.json"),
            fixtures.proxy_document(),
            "the import sends exactly the backup",
        )

    # -- 1b ------------------------------------------------------------
    def test_case_01b_dump_fallback(self) -> None:
        self.fresh()
        self.sandbox.write_log("dump", "  contract_version 1\n")
        run = self.run_proxy(
            "phone-proxy-export", "--out", str(self.sandbox.log / "export.json")
        )
        self.assert_exit(run, 0, "the dump carries the version when state.txt does not")

    # -- 1c ------------------------------------------------------------
    def test_case_01c_malformed_import(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "contract_version 1\nauto_start true\n")
        self.sandbox.write_file(self.sandbox.root / "bad.json", "not a document")
        run = self.run_proxy("phone-proxy-import", str(self.sandbox.root / "bad.json"))
        self.assert_exit(run, 1, "a malformed import under contract 1 exits 1")
        self.assert_contains(run, "not JSON", "the malformed document is the error")
        self.assert_run(
            run,
            "update the app to contract" not in run.output,
            "contract 1 is not called too old",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_contract_zero(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "auto_start true\n")
        self.sandbox.write_log("dump", "")
        run = self.run_proxy(
            "phone-proxy-export", "--out", str(self.sandbox.log / "none.json")
        )
        self.assert_exit(run, 1, "an export of a contract 0 app exits 1")
        self.assert_contains(
            run,
            "update the app to contract >= 1: run phone-proxy-install",
            "the export names the exact update",
        )
        self.assert_true(
            not (self.sandbox.log / "none.json").exists(),
            "a refused export writes no file",
        )
        self.assert_false(
            "action.EXPORT" in self.sandbox.read_log("adb.log"),
            "a refused export sends no EXPORT",
        )
        self.assert_false(
            " forward " in self.sandbox.read_log("adb.log"),
            "a refused export opens no forward",
        )
        run = self.run_proxy("phone-proxy-import", str(self.sandbox.log / "doc.json"))
        self.assert_exit(run, 1, "an import of a contract 0 app exits 1")
        self.assert_contains(
            run,
            "update the app to contract >= 1: run phone-proxy-install",
            "the import names the exact update",
        )
        self.assert_false(
            "action.IMPORT" in self.sandbox.read_log("adb.log"),
            "a refused import sends no IMPORT",
        )

    # -- 2b ------------------------------------------------------------
    def test_case_02b_stale_state_install(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "auto_start true\n")
        self.sandbox.write_log("dump", "")
        run = self.run_proxy(
            "phone-proxy-install", str(self.sandbox.root / "local.apk")
        )
        self.assert_exit(run, 0, "an install with a stale state file exits 0")
        self.assert_contains(
            run,
            "has not published contract >= 1 yet",
            "the install notes the unverified contract",
        )
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            " install -r -g",
            "the install itself happened",
        )

    # -- 2c ------------------------------------------------------------
    def test_case_02c_published_contract_install(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "contract_version 1\nauto_start true\n")
        self.sandbox.write_log("dump", "")
        run = self.run_proxy(
            "phone-proxy-install", str(self.sandbox.root / "local.apk")
        )
        self.assert_exit(run, 0, "an install with a published contract 1 exits 0")
        self.assert_absent(
            run,
            "has not published contract",
            "a verified contract 1 install stays quiet",
        )

    # -- 2c-2 ----------------------------------------------------------
    def test_case_02c2_installed_contract(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "contract_version 1\nauto_start true\n")
        self.sandbox.write_log("dump", "")
        run = self.run_proxy(
            "phone-proxy-install", str(self.sandbox.root / "local.apk")
        )
        self.assert_exit(run, 0, "an installed contract 1 app exits 0")

    # -- 3 -------------------------------------------------------------
    def test_case_03_newer_app(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "contract_version 2\nauto_start true\n")
        self.sandbox.write_log("dump", RUNNING)
        run = self.run_proxy("phone-proxy-start", "--check")
        self.assert_exit(run, 0, "start --check works on a newer app")
        self.assert_contains(
            run, "the app speaks contract 2", "the warning names the app's contract"
        )
        self.assert_contains(
            run,
            "this laptop knows contract 1",
            "the warning names the laptop's contract",
        )
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.json_stdout(run)
        self.assert_exit(run, 0, "--list works on a newer app")
        self.assert_contains(
            run, "the app speaks contract 2", "--list logs the newer warning"
        )
        self.assert_equal(
            str(data["contract"]), "2", "--list reports the parsed newer contract"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_list_payload(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "contract_version 1\nauto_start true\n")
        self.sandbox.write_log("dump", RUNNING)
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.json_stdout(run)
        self.assert_exit(run, 0, "a contract 1 list exits 0")
        self.assert_equal(str(data["contract"]), "1", "the list reports contract 1")
        self.assert_equal(
            str(sorted(data)),
            "['active', 'contract', 'port_source', 'running', 'runtime_file', "
            "'saved', 'service']",
            "the list keeps every existing key and adds only contract",
        )
        self.assert_equal(
            str(data["saved"][0]["name"]), "daily", "the saved entry shape is unchanged"
        )

    # -- 4b ------------------------------------------------------------
    def test_case_04b_unknown_contract(self) -> None:
        self.fresh()
        self.sandbox.write_log("state", "auto_start true\n")
        self.sandbox.write_log("dump", "")
        run = self.run_proxy("phone-proxy-switch", "--list")
        data = self.json_stdout(run)
        self.assert_exit(run, 0, "--list works on an app without a version")
        self.assert_equal(str(data["contract"]), "None", "an unknown contract is null")

    # -- parity --------------------------------------------------------
    def test_case_inventory(self) -> None:
        """Every ported section has one Python test and its assertions."""
        names = {
            name
            for name in dir(type(self))
            if name.startswith("test_case_") and name != "test_case_inventory"
        }
        self.assertEqual({case.test for case in CASES}, names)
        self.assertEqual(len(CASES), 10)
        self.assertEqual(len({case.section for case in CASES}), 10)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
