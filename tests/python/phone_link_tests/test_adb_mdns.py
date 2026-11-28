"""The adb transport rediscovery, case for case with phone-adb-mdns.test.sh.

The shell suite this replaced (removed in #139) proved that a phone whose adbd
was pinned to a fixed port is asked there first, and that the wireless-debugging
port is otherwise rediscovered from the phone's mDNS record when the serial in
use went away.  ``CASES`` names each numbered section and its assertion count.
"""

from __future__ import annotations

import textwrap
import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import PYTHONPATH, Case

ENV = {"PYTHONPATH": PYTHONPATH}

PREPARE = textwrap.dedent(
    """\
    from phone_link import adb
    print(" ".join(adb.prepare({argv})))
    """
)
PHONE_SERIAL = textwrap.dedent(
    """\
    from phone_link import phone
    print(phone.phone_serial() or "none")
    """
)
DOCTOR_SERIAL = textwrap.dedent(
    """\
    from phone_doctor.context import Context
    print(Context().serial or "none")
    """
)
DISCOVER = textwrap.dedent(
    """\
    from phone_link import adb
    print(adb.discover("192.168.77.232:1111") or "none")
    """
)
CAPTURE = textwrap.dedent(
    """\
    from phone_link.shell import capture
    print(capture(["adb", "-s", "192.168.77.232:1111", "shell", "getprop", "sys.boot_completed"]))
    """
)


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_rotated_port", 2),
    ShellCase("2", "test_case_02_attached_kept", 2),
    ShellCase("3", "test_case_03_usb_kept", 2),
    ShellCase("4", "test_case_04_no_record", 2),
    ShellCase("5", "test_case_05_retry_new_port", 2),
    ShellCase("6", "test_case_06_phone_serial_recovered", 1),
    ShellCase("7", "test_case_07_doctor_serial_recovered", 1),
    ShellCase("8", "test_case_08_hint_preferred", 1),
    ShellCase("9", "test_case_09_refused_connect", 1),
    ShellCase("10", "test_case_10_mdns_off", 2),
    ShellCase("11", "test_case_11_server_commands", 2),
    ShellCase("12", "test_case_12_pinned_wins", 2),
    ShellCase("13", "test_case_13_pinned_recovered", 2),
    ShellCase("14", "test_case_14_doctor_pinned", 1),
    ShellCase("15", "test_case_15_pinned_off", 2),
)

SHELL_ASSERTIONS = 25


class AdbMdnsCase(Case):
    """The mDNS sandbox: adb plus avahi, one USB transport, offline."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.adb_mdns(self.sandbox)

    def prepare(self, argv: str):
        return self.sandbox.run_python(PREPARE.format(argv=argv), env=ENV)

    # -- 1 -------------------------------------------------------------
    def test_case_01_rotated_port(self) -> None:
        fixtures.unpinned(self.sandbox)
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        self.sandbox.touch_log("connect_ok")
        run = self.prepare(
            '["adb", "-s", "192.168.77.232:1111", "shell", "pm", "path", "x"]'
        )
        self.assert_equal(
            run.stdout.strip(),
            "adb -s 192.168.77.232:44895 shell pm path x",
            "a rotated port is rewritten",
        )
        self.assert_log_line(
            self.sandbox.read_log("connect.log"),
            "192.168.77.232:44895",
            "connects before retargeting",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_attached_kept(self) -> None:
        fixtures.listed(self.sandbox, "192.168.77.232:44895\tdevice")
        fixtures.advertise(self.sandbox, ("192.168.77.232", "5555"))
        run = self.prepare('["adb", "-s", "192.168.77.232:44895", "shell", "true"]')
        self.assert_equal(
            run.stdout.strip(),
            "adb -s 192.168.77.232:44895 shell true",
            "an attached serial is kept",
        )
        self.assert_equal(
            self.sandbox.read_log("avahi_calls"),
            "",
            "no lookup when attached",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_usb_kept(self) -> None:
        run = self.prepare('["adb", "-s", "XPLO2EEA0001541", "shell", "true"]')
        self.assert_equal(
            run.stdout.strip(),
            "adb -s XPLO2EEA0001541 shell true",
            "a USB serial is kept",
        )
        self.assert_equal(
            self.sandbox.read_log("adb.log") + self.sandbox.read_log("avahi_calls"),
            "",
            "a USB serial costs nothing",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_no_record(self) -> None:
        run = self.prepare('["adb", "-s", "192.168.77.232:1111", "shell", "true"]')
        self.assert_equal(
            run.stdout.strip(),
            "adb -s 192.168.77.232:1111 shell true",
            "an unadvertised port is not guessed",
        )
        self.assert_log_line(
            self.sandbox.read_log("connect.log"),
            "192.168.77.232:5555",
            "the pinned port is tried first",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_retry_new_port(self) -> None:
        fixtures.unpinned(self.sandbox)
        fixtures.listed(self.sandbox, "192.168.77.232:1111\tdevice")
        self.sandbox.write_log("drop", "192.168.77.232:1111")
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(CAPTURE, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "ok 192.168.77.232:44895",
            "a failed command is retried on the new port",
        )
        self.assert_text_contains(
            self.sandbox.read_log("shell.log"),
            "192.168.77.232:44895|",
            "the retry used the new serial",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_phone_serial_recovered(self) -> None:
        fixtures.unpinned(self.sandbox)
        fixtures.listed(self.sandbox, "")
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(PHONE_SERIAL, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "192.168.77.232:44895",
            "an empty adb devices is recovered",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_doctor_serial_recovered(self) -> None:
        fixtures.unpinned(self.sandbox)
        fixtures.listed(self.sandbox, "")
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(DOCTOR_SERIAL, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "192.168.77.232:44895",
            "the doctor recovers the serial",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_hint_preferred(self) -> None:
        fixtures.unpinned(self.sandbox)
        fixtures.listed(self.sandbox, "")
        fixtures.advertise(
            self.sandbox,
            ("192.168.77.99", "5555"),
            ("192.168.77.232", "44895"),
        )
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(DISCOVER, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "192.168.77.232:44895",
            "the hinted address is preferred",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_refused_connect(self) -> None:
        fixtures.listed(self.sandbox, "")
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        run = self.prepare('["adb", "-s", "192.168.77.232:1111", "shell", "true"]')
        self.assert_equal(
            run.stdout.strip(),
            "adb -s 192.168.77.232:1111 shell true",
            "a refused connect keeps the serial",
        )

    # -- 10 ------------------------------------------------------------
    def test_case_10_mdns_off(self) -> None:
        fixtures.listed(self.sandbox, "")
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(PHONE_SERIAL, env={**ENV, "PHONE_ADB_MDNS": "0"})
        self.assert_equal(
            run.stdout.strip(),
            "none",
            "the lookup can be switched off",
        )
        self.assert_equal(
            self.sandbox.read_log("avahi_calls") + self.sandbox.read_log("connect.log"),
            "",
            "nothing is looked up when off",
        )

    # -- 11 ------------------------------------------------------------
    def test_case_11_server_commands(self) -> None:
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        code = textwrap.dedent(
            """\
            from phone_link import adb
            print(" ".join(adb.prepare(["adb", "connect", "192.168.77.232:1111"])))
            print(" ".join(adb.prepare(["adb", "devices"])))
            """
        )
        run = self.sandbox.run_python(code, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "adb connect 192.168.77.232:1111\nadb devices",
            "server commands are left alone",
        )
        self.assert_equal(
            self.sandbox.read_log("adb.log"),
            "",
            "server commands run no extra adb",
        )

    # -- 12 ------------------------------------------------------------
    def test_case_12_pinned_wins(self) -> None:
        fixtures.advertise(self.sandbox, ("192.168.77.232", "44895"))
        self.sandbox.touch_log("connect_ok")
        run = self.prepare('["adb", "-s", "192.168.77.232:1111", "shell", "true"]')
        self.assert_equal(
            run.stdout.strip(),
            "adb -s 192.168.77.232:5555 shell true",
            "the pinned port wins over mDNS",
        )
        self.assert_equal(
            self.sandbox.read_log("avahi_calls"),
            "",
            "a pinned phone costs no browse",
        )

    # -- 13 ------------------------------------------------------------
    def test_case_13_pinned_recovered(self) -> None:
        fixtures.listed(self.sandbox, "")
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(PHONE_SERIAL, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "192.168.77.232:5555",
            "an empty adb devices is recovered from the pinned port",
        )
        self.assert_equal(
            self.sandbox.read_log("avahi_calls"),
            "",
            "the pinned port needs no browse",
        )

    # -- 14 ------------------------------------------------------------
    def test_case_14_doctor_pinned(self) -> None:
        fixtures.listed(self.sandbox, "")
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(DOCTOR_SERIAL, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "192.168.77.232:5555",
            "the doctor recovers the pinned port",
        )

    # -- 15 ------------------------------------------------------------
    def test_case_15_pinned_off(self) -> None:
        fixtures.listed(self.sandbox, "")
        self.sandbox.touch_log("connect_ok")
        run = self.sandbox.run_python(PHONE_SERIAL, env={**ENV, "PHONE_ADB_MDNS": "0"})
        self.assert_equal(
            run.stdout.strip(),
            "none",
            "the pinned probe follows the off switch",
        )
        self.assert_equal(
            self.sandbox.read_log("connect.log"),
            "",
            "nothing is connected to when off",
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
        self.assertEqual(len(CASES), 15)
        self.assertEqual(len({case.section for case in CASES}), 15)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
