"""The app's saved-proxy transfer over adb, case for case with the shell suite.

The shell original was ``tests/phone-proxy-transfer.test.sh`` (35 assertions),
removed in #137. It covers ``bin/phone-proxy-export``,
``bin/phone-proxy-import`` and the export/import steps of
``bin/phone-proxy-install --replace-signer``; a small Python "device" stands in
for the one-shot loopback socket behind adb forward.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from . import fixtures


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_export", 6),
    ShellCase("2", "test_case_02_import", 4),
    ShellCase("2b", "test_case_02b_git_work_tree", 6),
    ShellCase("3", "test_case_03_locked_phone", 4),
    ShellCase("4", "test_case_04_malformed_documents", 5),
    ShellCase("5", "test_case_05_replace_signer", 7),
    ShellCase("6", "test_case_06_no_export", 3),
)

SHELL_ASSERTIONS = 35

BASE_DUMP = "  contract_version 1\n"


class TransferCase(fixtures.ProxyCase):
    """A fake app that speaks the one-shot EXPORT/IMPORT protocol."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.sandbox.env["PHONE_PROXY_TRANSFER_WAIT"] = "1"
        fixtures.proxy_app(
            self.sandbox,
            devices=fixtures.TEST_DEVICES,
            version="0.14.0",
            dump=BASE_DUMP,
        )
        self.sandbox.write_log("doc.json", fixtures.proxy_document())
        self.sandbox.write_log("import_count", "1")
        self.sandbox.write_log("saved-daily", "1080")
        self.sandbox.write_file(self.sandbox.root / "local.apk", "apkbytes")

    @property
    def doc(self) -> Path:
        return self.sandbox.log / "doc.json"

    def fresh(self) -> None:
        for name in (
            "adb.log",
            "actions",
            "curl.log",
            "state",
            "running",
            "saved",
            "local_port",
            "server.pid",
            "nothing",
            "token",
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

    def mode_of(self, path: Path) -> str:
        return oct(path.stat().st_mode & 0o777)

    # -- 1 -------------------------------------------------------------
    def test_case_01_export(self) -> None:
        self.fresh()
        out = self.sandbox.log / "export.json"
        run = self.run_proxy("phone-proxy-export", "--out", str(out))
        self.assert_exit(run, 0, "export exits 0")
        self.assert_equal(
            out.read_text(encoding="utf-8"),
            self.doc.read_text(encoding="utf-8"),
            "export writes the phone's document",
        )
        self.assert_equal(self.mode_of(out), "0o600", "the backup is mode 0600")
        self.assert_absent(run, "dummy-pass", "the export prints no password")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "action.EXPORT",
            "export sends the EXPORT action",
        )
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "forward --remove",
            "export removes the forward",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_import(self) -> None:
        self.fresh()
        export = self.sandbox.log / "export.json"
        self.run_proxy("phone-proxy-export", "--out", str(export))
        self.sandbox.remove_log("imported.json")
        run = self.run_proxy("phone-proxy-import", str(export))
        self.assert_exit(run, 0, "import exits 0")
        self.assert_equal(
            self.sandbox.read_log("imported.json"),
            self.doc.read_text(encoding="utf-8"),
            "import sends exactly the backup",
        )
        self.assert_contains(
            run, "imported 1 saved proxies", "import reports the count"
        )
        self.assert_absent(run, "dummy-pass", "the import prints no password")

    # -- 2b ------------------------------------------------------------
    def test_case_02b_git_work_tree(self) -> None:
        self.fresh()
        plain = self.sandbox.root / "plain"
        plain.mkdir()
        run = self.run_proxy("phone-proxy-export", "--out", str(plain / "export.json"))
        self.assert_exit(run, 0, "a non-git destination is written")

        repo = self.sandbox.root / "repo"
        (repo / "backups").mkdir(parents=True)
        self.sandbox.execute(["git", "-C", str(repo), "init", "-q"])
        (repo / ".gitignore").write_text("backups/*.json\n", encoding="utf-8")
        self.fresh()
        (repo / "backups" / "export.json").unlink(missing_ok=True)
        run = self.run_proxy(
            "phone-proxy-export", "--out", str(repo / "backups" / "export.json")
        )
        self.assert_true(
            run.code == 0 and (repo / "backups" / "export.json").stat().st_size > 0,
            "an ignored path in a git work tree is written",
        )

        self.fresh()
        (repo / "proxies.json").unlink(missing_ok=True)
        run = self.run_proxy("phone-proxy-export", "--out", str(repo / "proxies.json"))
        self.assert_exit(run, 1, "an unignored path in a git work tree exits 1")
        self.assert_false(
            (repo / "proxies.json").exists(), "an unignored backup is not written"
        )
        self.assert_true(
            "git work tree" in run.output
            and ".gitignore" in run.output
            and "PHONE_PROXY_BACKUP" in run.output,
            "an unignored backup names the fix",
        )
        self.assert_false(
            "action.EXPORT" in self.sandbox.read_log("adb.log"),
            "an unignored backup asks the phone nothing",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_locked_phone(self) -> None:
        self.fresh()
        self.sandbox.touch_log("nothing")
        none = self.sandbox.log / "none.json"
        run = self.run_proxy("phone-proxy-export", "--out", str(none))
        self.assert_exit(run, 1, "a phone that answers nothing exits 1")
        self.assert_false(none.exists(), "a refused export writes no file")
        self.assert_contains(run, "unlock", "a refused export names the locked screen")
        self.assert_text_contains(
            self.sandbox.read_log("adb.log"),
            "action.EXPORT",
            "the locked attempt still asked the app",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_malformed_documents(self) -> None:
        self.fresh()
        self.doc.write_text("not a document", encoding="utf-8")
        none = self.sandbox.log / "none.json"
        run = self.run_proxy("phone-proxy-export", "--out", str(none))
        self.assert_exit(run, 1, "a malformed export exits 1")
        self.assert_false(none.exists(), "a malformed export writes no file")
        self.assert_contains(run, "not JSON", "a malformed export says it is not JSON")

        self.doc.write_text(fixtures.proxy_document(), encoding="utf-8")
        bad = self.sandbox.root / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        self.fresh()
        run = self.run_proxy("phone-proxy-import", str(bad))
        self.assert_exit(run, 1, "a malformed import exits 1")
        self.assert_false(
            "action.IMPORT" in self.sandbox.read_log("adb.log"),
            "a malformed import asks the app nothing",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_replace_signer(self) -> None:
        self.fresh()
        run = self.run_proxy(
            "phone-proxy-install",
            "--replace-signer",
            "--yes",
            str(self.sandbox.root / "local.apk"),
        )
        self.assert_exit(run, 0, "--replace-signer exits 0")
        export_line = self.line_of("adb.log", r"action\.EXPORT")
        uninstall_line = self.line_of("adb.log", r"uninstall org\.phonelink\.proxy")
        install_line = self.line_of("adb.log", r" install -r -g")
        import_line = self.line_of("adb.log", r"action\.IMPORT")
        start_line = self.line_of("adb.log", r"action\.START")
        self.assert_true(
            bool(export_line)
            and bool(uninstall_line)
            and bool(install_line)
            and bool(import_line)
            and bool(start_line)
            and export_line < uninstall_line
            and uninstall_line < install_line
            and install_line < import_line
            and import_line < start_line,
            "export, uninstall, install, import, start is the order",
        )
        backup = self.sandbox.root / "backup.json"
        self.assert_equal(
            self.mode_of(backup), "0o600", "the replace backup is mode 0600"
        )
        self.assert_equal(
            backup.read_text(encoding="utf-8"),
            self.doc.read_text(encoding="utf-8"),
            "the replace backup is the exported document",
        )
        self.assert_absent(run, "dummy-pass", "the replace prints no password")
        self.assert_contains(
            run,
            "192.168.77.232:1080 -> https://example.com = 200",
            "the restored proxy answers on its old port",
        )
        self.assert_contains(
            run, "the proxy is listening", "the restore reports the observed listener"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_no_export(self) -> None:
        self.fresh()
        self.sandbox.touch_log("nothing")
        run = self.run_proxy(
            "phone-proxy-install",
            "--replace-signer",
            "--yes",
            str(self.sandbox.root / "local.apk"),
        )
        self.assert_exit(run, 1, "a replace with no export exits 1")
        self.assert_false(
            "uninstall org.phonelink.proxy" in self.sandbox.read_log("adb.log"),
            "no export means no uninstall",
        )
        self.assert_contains(run, "unlock", "no export names the locked screen")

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
