"""The one adb target serial, case for case with phone-adb-serial.test.sh.

The shell suite this replaced (removed in #139) proved that ``PHONE_SERIAL``
wins, that one attached device is used, that two are an error naming both, and
that a command without ``-s`` gets the resolved serial inserted.  ``CASES``
names each numbered section and how many assertions it made, and
``test_case_inventory`` refuses to run if a method is unmapped or the total
drifts.
"""

from __future__ import annotations

import textwrap
import unittest
from dataclasses import dataclass

from . import fixtures
from .harness import PYTHONPATH, Case

ENV = {"PYTHONPATH": PYTHONPATH}

RESOLVE = textwrap.dedent(
    """\
    from phone_link import adb
    print(adb.resolve_serial() or "none")
    """
)
RESOLVE_NETWORK_ONLY = textwrap.dedent(
    """\
    from phone_link import adb
    print(adb.resolve_serial(network_only=True) or "none")
    """
)
RESOLVE_ERROR = textwrap.dedent(
    """\
    from phone_link import adb
    try:
        adb.resolve_serial()
    except adb.SerialError as exc:
        print(exc)
    else:
        print("no error")
    """
)
PREPARE = textwrap.dedent(
    """\
    from phone_link import adb
    print(" ".join(adb.prepare({argv})))
    """
)

TWO = "USB123\tdevice\n192.0.2.10:5555\tdevice"
SAME_PHONE = (
    "USB123 device usb:4-2 product:XPLORE2_EEA model:XPLORE_2 "
    "device:XPLORE2 transport_id:53\n"
    "192.0.2.10:5555 device product:XPLORE2_EEA model:XPLORE_2 "
    "device:XPLORE2 transport_id:55"
)
TWO_NETWORKS = (
    "192.0.2.10:5555 device product:XPLORE2_EEA model:XPLORE_2 "
    "device:XPLORE2 transport_id:53\n"
    "198.51.100.20:5555 device product:XPLORE2_EEA model:XPLORE_2 "
    "device:XPLORE2 transport_id:55"
)


@dataclass(frozen=True)
class ShellCase:
    """One numbered section of the shell suite and its Python replacement."""

    section: str
    test: str
    assertions: int


CASES: tuple[ShellCase, ...] = (
    ShellCase("1", "test_case_01_phone_serial_wins", 1),
    ShellCase("2", "test_case_02_only_device", 1),
    ShellCase("3", "test_case_03_two_unidentified", 1),
    ShellCase("4", "test_case_04_same_phone_usb_wins", 1),
    ShellCase("5", "test_case_05_configured_host_wins", 1),
    ShellCase("6", "test_case_06_two_different_phones", 1),
    ShellCase("7", "test_case_07_descriptor_fallback", 1),
    ShellCase("8", "test_case_08_network_only", 1),
    ShellCase("9", "test_case_09_no_device", 1),
    ShellCase("10", "test_case_10_bare_shell_pinned", 1),
    ShellCase("11", "test_case_11_bare_tcpip_pinned", 1),
    ShellCase("12", "test_case_12_explicit_serial", 1),
    ShellCase("13", "test_case_13_server_command", 1),
)

SHELL_ASSERTIONS = 13
DUPLICATE = r"more than one adb device.*USB123.*192\.0\.2\.10:5555.*PHONE_SERIAL"


class AdbSerialCase(Case):
    """The serial sandbox: one adb stub, no mDNS, no attached phone."""

    ASSERTIONS = {case.test: case.assertions for case in CASES}

    def setUp(self) -> None:
        super().setUp()
        fixtures.adb_serial(self.sandbox)

    # -- 1 -------------------------------------------------------------
    def test_case_01_phone_serial_wins(self) -> None:
        fixtures.listed(self.sandbox, TWO)
        run = self.sandbox.run_python(
            RESOLVE,
            env={**ENV, "PHONE_SERIAL": "192.0.2.10:5555"},
        )
        self.assert_equal(
            run.stdout.strip(),
            "192.0.2.10:5555",
            "PHONE_SERIAL wins over two transports",
        )

    # -- 2 -------------------------------------------------------------
    def test_case_02_only_device(self) -> None:
        fixtures.listed(self.sandbox, "USB123\tdevice")
        run = self.sandbox.run_python(RESOLVE, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "USB123",
            "the only attached device is used",
        )

    # -- 3 -------------------------------------------------------------
    def test_case_03_two_unidentified(self) -> None:
        fixtures.listed(self.sandbox, TWO)
        run = self.sandbox.run_python(RESOLVE_ERROR, env=ENV)
        self.assert_matches(
            run,
            DUPLICATE,
            "two unidentified transports are an error that lists both",
        )

    # -- 4 -------------------------------------------------------------
    def test_case_04_same_phone_usb_wins(self) -> None:
        fixtures.listed(self.sandbox, SAME_PHONE)
        fixtures.serials(
            self.sandbox, ("USB123", "HW123"), ("192.0.2.10:5555", "HW123")
        )
        run = self.sandbox.run_python(RESOLVE, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "USB123",
            "USB and network transports of one phone resolve to the USB serial",
        )

    # -- 5 -------------------------------------------------------------
    def test_case_05_configured_host_wins(self) -> None:
        fixtures.listed(self.sandbox, TWO_NETWORKS)
        fixtures.serials(
            self.sandbox,
            ("192.0.2.10:5555", "HW123"),
            ("198.51.100.20:5555", "HW123"),
        )
        run = self.sandbox.run_python(
            RESOLVE,
            env={**ENV, "PHONE_PROXY_HOST": "198.51.100.20"},
        )
        self.assert_equal(
            run.stdout.strip(),
            "198.51.100.20:5555",
            "the configured host wins between network transports",
        )

    # -- 6 -------------------------------------------------------------
    def test_case_06_two_different_phones(self) -> None:
        fixtures.listed(self.sandbox, SAME_PHONE)
        fixtures.serials(
            self.sandbox, ("USB123", "HW123"), ("192.0.2.10:5555", "HW456")
        )
        run = self.sandbox.run_python(RESOLVE_ERROR, env=ENV)
        self.assert_matches(
            run,
            DUPLICATE,
            "two different phones are an error that lists both",
        )

    # -- 7 -------------------------------------------------------------
    def test_case_07_descriptor_fallback(self) -> None:
        fixtures.listed(self.sandbox, SAME_PHONE)
        run = self.sandbox.run_python(RESOLVE, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "USB123",
            "the descriptor fallback groups transports when ro.serialno is empty",
        )

    # -- 8 -------------------------------------------------------------
    def test_case_08_network_only(self) -> None:
        fixtures.listed(self.sandbox, SAME_PHONE)
        fixtures.serials(
            self.sandbox, ("USB123", "HW123"), ("192.0.2.10:5555", "HW123")
        )
        run = self.sandbox.run_python(RESOLVE_NETWORK_ONLY, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "192.0.2.10:5555",
            "network_only keeps the network transport of the same phone",
        )

    # -- 9 -------------------------------------------------------------
    def test_case_09_no_device(self) -> None:
        run = self.sandbox.run_python(RESOLVE, env=ENV)
        self.assert_equal(
            run.stdout.strip(),
            "none",
            "no attached device resolves to none",
        )

    # -- 10 ------------------------------------------------------------
    def test_case_10_bare_shell_pinned(self) -> None:
        fixtures.listed(self.sandbox, "USB123\tdevice")
        run = self.sandbox.run_python(
            PREPARE.format(argv='["adb", "shell", "getprop", "ro.product.model"]'),
            env=ENV,
        )
        self.assert_equal(
            run.stdout.strip(),
            "adb -s USB123 shell getprop ro.product.model",
            "a bare adb shell is pinned",
        )

    # -- 11 ------------------------------------------------------------
    def test_case_11_bare_tcpip_pinned(self) -> None:
        fixtures.listed(self.sandbox, "USB123\tdevice")
        run = self.sandbox.run_python(
            PREPARE.format(argv='["adb", "tcpip", "5555"]'),
            env=ENV,
        )
        self.assert_equal(
            run.stdout.strip(),
            "adb -s USB123 tcpip 5555",
            "a bare adb tcpip is pinned",
        )

    # -- 12 ------------------------------------------------------------
    def test_case_12_explicit_serial(self) -> None:
        run = self.sandbox.run_python(
            PREPARE.format(argv='["adb", "-s", "OTHER", "shell", "true"]'),
            env=ENV,
        )
        self.assert_equal(
            run.stdout.strip(),
            "adb -s OTHER shell true",
            "an explicit serial is unchanged",
        )

    # -- 13 ------------------------------------------------------------
    def test_case_13_server_command(self) -> None:
        run = self.sandbox.run_python(
            PREPARE.format(argv='["adb", "devices"]'),
            env=ENV,
        )
        self.assert_equal(
            run.stdout.strip(),
            "adb devices",
            "adb devices stays a server command",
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
        self.assertEqual(len(CASES), 13)
        self.assertEqual(len({case.section for case in CASES}), 13)
        self.assertEqual(sum(case.assertions for case in CASES), SHELL_ASSERTIONS)


if __name__ == "__main__":
    unittest.main()
