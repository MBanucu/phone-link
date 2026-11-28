"""phone-as-root, case for case with tests/phone-as-root.test.sh.

The shell suite this replaced proved that escalation re-runs the shim that was
invoked rather than whichever installed copy PATH finds, keeps the PHONE_*
overrides and PHONE_SECRETS, and never chooses the decoy on PATH.  sudo and id
are local stubs; no root and no phone are involved.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from .harness import BASH, PYTHONPATH, Case


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (ShellCase("1", "test_case_01_invoked_shim_wins", 3),)

SHELL_ASSERTIONS = 3


class AsRootCase(Case):
    """The root-escalation sandbox: id, sudo and a decoy installed copy."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.shim = self.sandbox.root / "checkout" / "bin" / "phone-ap-up"
        self.shim.parent.mkdir(parents=True)
        self.shim.write_text(f"#!{BASH}\nexit 0\n", encoding="utf-8")
        self.shim.chmod(0o755)
        for name, body in (
            ("id", "printf '1000\\n'\n"),
            ("sudo", 'printf \'%s\\n\' "$*" >>"$LOG/sudo"\nexit 0\n'),
            (
                "phone-ap-up",
                "printf 'installed copy\\n' >>\"$LOG/ran\"\nexit 0\n",
            ),
        ):
            self.sandbox.write_script(self.sandbox.bin / name, f"#!{BASH}\n{body}")

    # -- 1 -------------------------------------------------------------
    def test_case_01_invoked_shim_wins(self) -> None:
        secrets = self.sandbox.root / "secrets"
        code = 'from phone_link import phone; phone.as_root("phone-ap-up", ["--check"])'
        self.sandbox.run_python(
            code,
            env={
                "PYTHONPATH": PYTHONPATH,
                "PHONE_LINK_SHIM": str(self.shim),
                "PHONE_PIN": "1234",
                "PHONE_SECRETS": str(secrets),
            },
        )
        line = self.sandbox.read_log("sudo")
        self.assert_equal(
            (
                "env" in line,
                "PHONE_PIN=1234" in line,
                str(self.shim) in line,
                "--check" in line,
            ),
            (True, True, True, True),
            "escalation runs the invoked shim with the PHONE_* overrides",
        )
        self.assert_text_contains(
            line,
            f"PHONE_SECRETS={secrets}",
            "PHONE_SECRETS survives sudo",
        )
        self.assert_equal(
            self.sandbox.read_log("ran"),
            "",
            "the PATH copy is not chosen",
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
            {case.test for case in CASES},
            names,
            "CASES and the test methods disagree",
        )
        self.assertEqual(len(CASES), 1)
        self.assertEqual(len({case.section for case in CASES}), 1)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
