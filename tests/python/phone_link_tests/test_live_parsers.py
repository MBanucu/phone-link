"""The live harness's pure parsers, case for case with its shell self-test.

The bash harness exercised these twelve values in ``--self-test``; the shell
suite ran that mode.  They are asserted directly here, so a parser that drifts
fails with the value it returned instead of a missing PASS line.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib" / "python"))

from tests.live.phone_live import parse  # noqa: E402
from tests.live.phone_live.doctor_fix import route_survives  # noqa: E402


class SelfTestCases(unittest.TestCase):
    """The twelve values the harness's own ``--self-test`` asserts."""

    def test_stats_median_and_p95(self) -> None:
        line = parse.stats([5, 1, 3, 2, 4]).line()
        self.assertIn("n=5", line)
        self.assertIn("median=3.000", line)
        self.assertIn("p95=5.000", line)

    def test_mbps_600751000_ns(self) -> None:
        self.assertEqual(parse.mbps_from_ns("8388608", "600751000"), "111.71")

    def test_mbps_1255250692_ns(self) -> None:
        self.assertEqual(parse.mbps_from_ns("8388608", "1255250692"), "53.46")

    def test_mbps_zero_duration_is_not_a_rate(self) -> None:
        self.assertEqual(parse.mbps_from_ns(0, 0), "0")

    def test_proxy_client_counts_are_summed(self) -> None:
        text = "\n".join(
            (
                "  running     port 1081 · ↓ 1.0 MB · ↑ 1.0 MB · 32 clients",
                "  running     port 1082 · ↓ 0.0 MB · ↑ 0.0 MB · 5 clients",
            )
        )
        self.assertEqual(parse.parse_clients(text), 37)

    def test_max_connections_parses(self) -> None:
        text = "max_connections 256\nport 1081\n"
        self.assertEqual(parse.parse_max_connections(text), "256")

    def test_ping_time_parses(self) -> None:
        text = "64 bytes from 1.1.1.1: icmp_seq=1 ttl=57 time=14.5 ms\n"
        self.assertEqual(parse.parse_ping_times(text), ["14.5"])

    def test_url_host_port_path_parse(self) -> None:
        url = parse.parse_url("http://speed.cloudflare.com/__down?bytes=8388608")
        self.assertIsNotNone(url)
        assert url is not None
        self.assertEqual(url.host, "speed.cloudflare.com")
        self.assertEqual(url.port, 80)
        self.assertEqual(url.path, "/__down?bytes=8388608")

    def test_https_url_is_rejected_for_the_nc_path(self) -> None:
        self.assertIsNone(parse.parse_url("https://example.com/"))

    def test_unsafe_url_is_rejected(self) -> None:
        self.assertIsNone(parse.parse_url("http://example.com/x;rm"))

    def test_hairpin_nat_rule_parses(self) -> None:
        rules = "table ip phone_link_hairpin {\n chain postrouting { masquerade }\n}\n"
        self.assertTrue(parse.rules_have_hairpin_nat(rules))

    def test_scoped_forward_rule_parses(self) -> None:
        rules = (
            "table inet phone_link_ap {\n"
            ' iifname "wlp110s0" ip saddr 192.168.77.232 accept\n'
            "}\n"
        )
        self.assertTrue(parse.rules_have_forward(rules))


class ParserEdges(unittest.TestCase):
    """The rest of the pure surface the port relies on."""

    def test_url_guard_refuses_what_nc_cannot_carry(self) -> None:
        self.assertIsNone(parse.parse_url("http://user@example.com/"))
        self.assertIsNone(parse.parse_url("http://example.com:0/"))
        self.assertIsNone(parse.parse_url("http://example.com:70000/"))
        self.assertIsNone(parse.parse_url("http://example.com/a b"))
        self.assertIsNone(parse.parse_url("http://example.com/'"))
        self.assertIsNone(parse.parse_url("http://exa_mple.com/"))
        url = parse.parse_url("http://example.com:8080/x")
        self.assertIsNotNone(url)
        assert url is not None
        self.assertEqual(url.port, 8080)

    def test_connectivity_reads_ap_and_default(self) -> None:
        dump = "\n".join(
            (
                "Active default network: 101",
                "  NetworkAgentInfo{network{101}  InterfaceName: wlan0 "
                'SSID: "PhoneLink"  created 1000 firstValidated 2000 '
                "nc{VALIDATED} Transports: WIFI}",
                "  NetworkAgentInfo{network{101} Transports: WIFI}",
            )
        )
        state = parse.parse_connectivity(dump, "PhoneLink")
        self.assertEqual(state.ap_validated, "yes")
        self.assertEqual(state.default_transport, "wifi-ap")
        self.assertEqual(state.ap_netid, "101")
        self.assertEqual(state.ap_created_ms, "1000")
        self.assertEqual(state.ap_first_validated_ms, "2000")

    def test_connectivity_reads_cellular_default(self) -> None:
        dump = "\n".join(
            (
                "Active default network: 202",
                "  NetworkAgentInfo{network{202} Transports: CELLULAR}",
            )
        )
        state = parse.parse_connectivity(dump, "PhoneLink")
        self.assertEqual(state.ap_validated, "no")
        self.assertEqual(state.default_transport, "cellular")

    def test_station_and_battery_parse(self) -> None:
        station = parse.parse_station(
            "Station 02:00:00:00:00:01 (on wlp110s0)\n"
            "\ttx bytes:\t1234\n"
            "\trx bytes:\t5678\n"
            "\tsignal:\t-50 [-52, -48] dBm\n"
            "\tconnected time:\t99 seconds\n"
        )
        assert station is not None
        self.assertEqual(station.tx_bytes, "1234")
        self.assertEqual(station.signal, "-50")
        self.assertEqual(station.connected_s, "99")

        battery = parse.parse_battery(
            "  level: 80\n  status: 2\n  temperature: 310\n"
            "  voltage: 4000\n  USB powered: true\n"
        )
        self.assertEqual(battery.level, "80")
        self.assertEqual(battery.usb, "yes")
        self.assertEqual(battery.ac, "no")

    def test_route_survives_the_ap_drop(self) -> None:
        self.assertTrue(route_survives("USB123", "192.168.77.0/24"))
        self.assertFalse(route_survives("192.168.77.232:5555", "192.168.77.0/24"))
        self.assertTrue(route_survives("192.0.2.10:5555", "192.168.77.0/24"))


if __name__ == "__main__":
    unittest.main()
