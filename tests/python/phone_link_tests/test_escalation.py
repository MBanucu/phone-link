"""phone-link-escalation, case for case with phone-link-escalation.test.sh.

The shell suite this replaced proved that a user action never escalates, that
a live sudo timestamp avoids the dialog, that the first root action asks once
through SUDO_ASKPASS, that the following root actions reuse the timestamp, and
that a machine without a cached timestamp and without askpass falls back to
pkexec.  The sudo and pkexec stubs are local, so no polkit and no root are
involved.
"""

from __future__ import annotations

import textwrap
import unittest
from dataclasses import dataclass

from .harness import PYTHONPATH, Case


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_user_action_never_escalates", 1),
    ShellCase("2", "test_case_02_authenticated_sudo_does_not_ask", 1),
    ShellCase("3", "test_case_03_first_root_action_asks_once", 1),
    ShellCase("4", "test_case_04_later_root_actions_ask_nothing", 2),
    ShellCase("5", "test_case_05_pkexec_fallback", 1),
    ShellCase("6", "test_case_06_phone_overrides_pass_through", 1),
)

SHELL_ASSERTIONS = 7

SUDO = r"""
# -n true: succeed only after something authenticated; -A: ask once, then
# remember, which is what sudo's own timestamp does.
printf 'sudo %s\n' "$*" >>"$ESCALATION_LOG"
mode=
cmd=()
while [ $# -gt 0 ]; do
  case $1 in
    -n | -A) mode=$1 ;;
    *) cmd+=("$1") ;;
  esac
  shift
done
if [ "$mode" = -n ] && [ "${cmd[*]-}" = true ]; then
  [ -f "$ESCALATION_STAMP" ] && exit 0
  exit 1
fi
if [ "$mode" = -A ]; then
  printf 'prompt\n' >>"$ESCALATION_LOG"
  : >"$ESCALATION_STAMP"
fi
exec "${cmd[@]}"
"""

PKEXEC = r"""
printf 'prompt pkexec\n' >>"$ESCALATION_LOG"
exec "$@"
"""

ASKPASS = r"""
printf 'secret\n'
"""


class EscalationCase(Case):
    """The escalation sandbox: stubbed sudo, pkexec and askpass."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        self.log = self.sandbox.root / "escalation.log"
        self.stamp = self.sandbox.root / "stamp"
        self.askpass = self.sandbox.bin / "askpass"
        self.log.write_text("", encoding="utf-8")
        for name, body in (
            ("sudo", SUDO),
            ("pkexec", PKEXEC),
            ("askpass", ASKPASS),
        ):
            self.sandbox.stub(name)
            self.sandbox.answer(name, body)
        self.sandbox.env["ESCALATION_LOG"] = str(self.log)
        self.sandbox.env["ESCALATION_STAMP"] = str(self.stamp)
        self.sandbox.env["ASKPASS"] = str(self.askpass)

    def prompts(self) -> list[str]:
        return [
            line
            for line in self.log.read_text(encoding="utf-8").splitlines()
            if line.startswith("prompt")
        ]

    # -- 1 -------------------------------------------------------------
    def test_case_01_user_action_never_escalates(self) -> None:
        code = textwrap.dedent(
            """\
            from phone_link import actions

            argv = actions.plan(actions.BY_ID["phone-wifi-enable"], env={})
            assert not any(part.endswith(("sudo", "pkexec")) for part in argv), argv
            print("ok")
            """
        )
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(run.stdout.strip(), "ok", "a user action does not escalate")

    # -- 2 -------------------------------------------------------------
    def test_case_02_authenticated_sudo_does_not_ask(self) -> None:
        self.stamp.write_text("", encoding="utf-8")
        code = textwrap.dedent(
            """\
            from phone_link import actions

            argv = actions.plan(actions.BY_ID["phone-ap-up"], env={})
            assert argv[0].endswith("/sudo"), argv
            assert argv[1:3] == ["-n", "env"], argv
            print("ok")
            """
        )
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(
            run.stdout.strip(), "ok", "an authenticated sudo runs without asking"
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_first_root_action_asks_once(self) -> None:
        self.stamp.unlink(missing_ok=True)
        code = textwrap.dedent(
            f"""\
            from phone_link import actions

            argv = actions.plan(
                actions.BY_ID["phone-ap-up"],
                env={{"SUDO_ASKPASS": {str(self.askpass)!r}}},
            )
            assert argv[0].endswith("/sudo"), argv
            assert argv[1:3] == ["-A", "env"], argv
            print("ok")
            """
        )
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(
            run.stdout.strip(), "ok", "the first root action asks through askpass"
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_later_root_actions_ask_nothing(self) -> None:
        self.sandbox.execute([str(self.sandbox.bin / "sudo"), "-A", "true"])
        self.log.write_text("", encoding="utf-8")
        code = textwrap.dedent(
            """\
            from phone_link import actions

            for action_id in ("phone-ap-up", "phone-fix-tunnel", "phone-doctor-fix"):
                argv = actions.plan(actions.BY_ID[action_id], env={})
                assert argv[1:3] == ["-n", "env"], (action_id, argv)
            print("ok")
            """
        )
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(
            run.stdout.strip(), "ok", "the following root actions ask nothing"
        )
        self.assert_equal(
            self.prompts(),
            [],
            "no prompt was triggered by the following actions",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_pkexec_fallback(self) -> None:
        self.stamp.unlink(missing_ok=True)
        code = textwrap.dedent(
            """\
            from phone_link import actions

            argv = actions.plan(actions.BY_ID["phone-ap-up"], env={})
            assert argv[0].endswith("/pkexec"), argv
            print("ok")
            """
        )
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(
            run.stdout.strip(), "ok", "without sudo it falls back to pkexec"
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_phone_overrides_pass_through(self) -> None:
        self.stamp.write_text("", encoding="utf-8")
        code = textwrap.dedent(
            """\
            from phone_link import actions

            argv = actions.plan(actions.BY_ID["phone-ap-up"], env={"PHONE_PIN": "1234"})
            assert "PHONE_PIN=1234" in argv, argv
            assert argv.index("PHONE_PIN=1234") < len(argv) - 1, argv
            print("ok")
            """
        )
        run = self.sandbox.run_python(code, env={"PYTHONPATH": PYTHONPATH})
        self.assert_equal(
            run.stdout.strip(), "ok", "the PHONE_* overrides are passed through"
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
        self.assertEqual(len(CASES), 6)
        self.assertEqual(len({case.section for case in CASES}), 6)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
