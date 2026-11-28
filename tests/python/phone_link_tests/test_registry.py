"""registry, case for case with tests/registry.test.sh.

The shell suite this replaced copied the checkout, called the generator in
--check mode and mutated the docs table, a shim and the COMMANDS map to prove
each drift was named.  This port imports ``phone_link.registry_gen`` and
``phone_link.actions`` and asserts the rendered shims, COMMANDS map and docs
table directly; only the deliberately broken copies go through ``check``.
"""

from __future__ import annotations

import importlib
import shutil
import sys
import unittest
from dataclasses import dataclass

from .harness import ROOT, Case

sys.path.insert(0, str(ROOT / "lib" / "python"))
actions = importlib.import_module("phone_link.actions")
registry_gen = importlib.import_module("phone_link.registry_gen")

SKIP = ("phone-link", "phone-link-gui", "phone-link-gui-screenshots")


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_generated_files_agree", 1),
    ShellCase("2", "test_case_02_check_registry_accepts", 1),
    ShellCase("3", "test_case_03_docs_drift", 1),
    ShellCase("4", "test_case_04_docs_failure_names_the_table", 1),
    ShellCase("5", "test_case_05_shim_drift", 1),
    ShellCase("6", "test_case_06_shim_failure_names_the_file", 1),
    ShellCase("7", "test_case_07_shim_exports_phone_link_shim", 1),
    ShellCase("8", "test_case_08_commands_drift", 1),
    ShellCase("9", "test_case_09_commands_failure_names_the_file", 1),
    ShellCase("10", "test_case_10_script_without_entry", 1),
    ShellCase("11", "test_case_11_extra_script_failure_names_it", 1),
    ShellCase("12", "test_case_12_entry_without_script", 1),
    ShellCase("13", "test_case_13_missing_script_failure_names_it", 1),
    ShellCase("14", "test_case_14_restored_registry_green", 1),
)

SHELL_ASSERTIONS = 14


class RegistryCase(Case):
    """A throwaway checkout the drift cases edit and restore."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.copy = self.sandbox.root / "checkout"
        self.copy.mkdir()
        for name in ("bin", "docs", "lib"):
            shutil.copytree(
                ROOT / name,
                self.copy / name,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        # A store checkout is read-only; the drift cases rewrite these copies.
        for path in (self.copy, *self.copy.rglob("*")):
            path.chmod(path.stat().st_mode | 0o200)
        self.docs = self.copy / "docs" / "scripts.md"
        self.commands = (
            self.copy / "lib" / "python" / "phone_link" / "commands" / "__init__.py"
        )
        self.shim = self.copy / "bin" / "phone-net-status"

    def expected(self) -> list[str]:
        return sorted(
            path.name
            for path in (self.copy / "bin").iterdir()
            if path.is_file() and path.name not in SKIP
        )

    def problems(self) -> list[str]:
        return registry_gen.check(str(self.copy))

    def names(self, prefix: str) -> bool:
        return any(prefix in problem for problem in self.problems())

    # -- 1 -------------------------------------------------------------
    def test_case_01_generated_files_agree(self) -> None:
        mismatches: list[str] = []
        for script in actions.SCRIPTS:
            if script.kind == "tool":
                continue
            path = self.copy / "bin" / script.id
            if path.read_text(encoding="utf-8") != registry_gen.shim_text(script):
                mismatches.append(f"bin/{script.id}")
        if self.commands.read_text(encoding="utf-8") != registry_gen.commands_text():
            mismatches.append("commands/__init__.py")
        if registry_gen.docs_table() not in self.docs.read_text(encoding="utf-8"):
            mismatches.append("docs/scripts.md")
        self.assert_equal(mismatches, [], "generated files agree with the table")

    # -- 2 -------------------------------------------------------------
    def test_case_02_check_registry_accepts(self) -> None:
        problems = self.problems() + actions.validate(tuple(self.expected()))
        self.assert_equal(problems, [], "check-registry accepts the generated files")

    # -- 3 -------------------------------------------------------------
    def test_case_03_docs_drift(self) -> None:
        self.docs.write_text(
            self.docs.read_text(encoding="utf-8").replace(
                "links, routes, resolver", "links and routes"
            ),
            encoding="utf-8",
        )
        self.assert_equal(
            self.problems() != [],
            True,
            "check-registry rejects a drifted docs row",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_docs_failure_names_the_table(self) -> None:
        self.docs.write_text(
            self.docs.read_text(encoding="utf-8").replace(
                "links, routes, resolver", "links and routes"
            ),
            encoding="utf-8",
        )
        self.assert_equal(
            self.names("docs/scripts.md: table is out of date"),
            True,
            "the docs failure names the table",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_shim_drift(self) -> None:
        with self.shim.open("a", encoding="utf-8") as handle:
            handle.write("# drift\n")
        self.assert_equal(
            self.problems() != [],
            True,
            "check-registry rejects a drifted shim",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_shim_failure_names_the_file(self) -> None:
        with self.shim.open("a", encoding="utf-8") as handle:
            handle.write("# drift\n")
        self.assert_equal(
            self.names("bin/phone-net-status: out of date"),
            True,
            "the shim failure names the file",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_shim_exports_phone_link_shim(self) -> None:
        self.assert_text_contains(
            self.shim.read_text(encoding="utf-8"),
            "export PHONE_LINK_SHIM",
            "a generated action shim exports PHONE_LINK_SHIM",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_commands_drift(self) -> None:
        self.commands.write_text(
            self.commands.read_text(encoding="utf-8").replace(
                '"net-check": status.net_check',
                '"net-check": status.phone_net_status',
            ),
            encoding="utf-8",
        )
        self.assert_equal(
            self.problems() != [],
            True,
            "check-registry rejects a hand-edited COMMANDS map",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_commands_failure_names_the_file(self) -> None:
        self.commands.write_text(
            self.commands.read_text(encoding="utf-8").replace(
                '"net-check": status.net_check',
                '"net-check": status.phone_net_status',
            ),
            encoding="utf-8",
        )
        self.assert_equal(
            self.names("commands/__init__.py: out of date"),
            True,
            "the COMMANDS failure names the file",
        )

    # -- 10 ------------------------------------------------------------
    def test_case_10_script_without_entry(self) -> None:
        (self.copy / "bin" / "phone-drift").write_text(
            "#!/usr/bin/env bash\nexit 0\n", encoding="utf-8"
        )
        self.assert_equal(
            self.problems() != [],
            True,
            "check-registry rejects a script with no entry",
        )

    # -- 11 ------------------------------------------------------------
    def test_case_11_extra_script_failure_names_it(self) -> None:
        (self.copy / "bin" / "phone-drift").write_text(
            "#!/usr/bin/env bash\nexit 0\n", encoding="utf-8"
        )
        self.assert_equal(
            self.names("bin/: shims without a table entry: phone-drift"),
            True,
            "the extra-script failure names it",
        )

    # -- 12 ------------------------------------------------------------
    def test_case_12_entry_without_script(self) -> None:
        (self.copy / "bin" / "net-check").unlink()
        self.assert_equal(
            self.problems() != [],
            True,
            "check-registry rejects a table id with no script",
        )

    # -- 13 ------------------------------------------------------------
    def test_case_13_missing_script_failure_names_it(self) -> None:
        (self.copy / "bin" / "net-check").unlink()
        self.assert_equal(
            self.names("bin/: missing shims: net-check"),
            True,
            "the missing-script failure names it",
        )

    # -- 14 ------------------------------------------------------------
    def test_case_14_restored_registry_green(self) -> None:
        self.assert_equal(self.problems(), [], "the restored registry is green")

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
        self.assertEqual(len(CASES), 14)
        self.assertEqual(len({case.section for case in CASES}), 14)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
