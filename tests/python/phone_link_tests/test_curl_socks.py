"""The SOCKS credential stays out of curl's argv, at every call site.

The stub curl records its argv, its standard input and its environment; each
case then proves the credential is not on the command line or in the
environment, but in the ``--config -`` body, and that the request still
answers.  One case per call site (the phone command, the proxy command, the
doctor and the live harness) plus the helper's quoting rules.
"""

from __future__ import annotations

import json
import sys

from .harness import PYTHONPATH, ROOT, Case

# A password no real deployment has: the assertions search for it by name.
PASSWORD = "curl-argv-canary"
USER = "proxy"
HOST = "192.168.77.232"
PORT = "1080"

CURL_STUB = """#!{python}
import json
import os
import sys
from pathlib import Path

log = Path(os.environ["LOG"])
(log / "curl.argv.json").write_text(json.dumps(sys.argv[1:]))
(log / "curl.stdin").write_text(sys.stdin.read())
(log / "curl.env.json").write_text(json.dumps(dict(os.environ)))
sys.stdout.write(os.environ.get("CURL_CODE", "200"))
"""

# The doctor and the live harness load their settings at import, so the
# snippets are separate processes with the sandbox environment.
ENV = {"PYTHONPATH": f"{ROOT}:{PYTHONPATH}"}

PHONE_CHECK = """
from phone_link import phone

phone.tcp_open = lambda *args: True
print(phone.proxy_check("192.168.77.232"))
"""

PROXY_REQUEST = """
from phone_link.commands.proxy import _request

print(_request("192.168.77.232", "1080", "proxy", "curl-argv-canary"))
"""

DOCTOR_REQUEST = """
from phone_doctor.checks.proxy import _proxy_request
from phone_doctor.context import Context

result = _proxy_request(Context(), "192.168.77.232")
print(result.status.value, result.detail)
"""

LIVE_REQUEST = """
from tests.live.phone_live.hairpin import Hairpin
from tests.live.phone_live.settings import Settings

print(Hairpin(Settings.load()).curl_request("https://example.com/", "short"))
"""


class CurlSocksCase(Case):
    def setUp(self) -> None:
        super().setUp()
        self.sandbox.write_script(
            self.sandbox.bin / "curl",
            CURL_STUB.format(python=sys.executable),
        )
        self.sandbox.secrets(f"PHONE_SOCKS_PASS={PASSWORD}\n")
        self.sandbox.env.update(
            {
                "PHONE_SECRETS": str(self.sandbox.root / "secrets"),
                "PHONE_PROXY_HOST": HOST,
                "PHONE_PROXY_PORT": PORT,
                "PHONE_PROXY_USER": USER,
                "PHONE_MEASURE_CURL": str(self.sandbox.bin / "curl"),
                "PHONE_MEASURE_VIA": "socks",
            }
        )

    def recorded(self) -> tuple[list[str], str, dict[str, str]]:
        argv = json.loads(self.sandbox.read_log("curl.argv.json"))
        stdin = self.sandbox.read_log("curl.stdin")
        environment = json.loads(self.sandbox.read_log("curl.env.json"))
        return argv, stdin, environment

    def assert_off_argv(self, run, expected: str) -> None:
        """The stub saw a config on stdin and no credential on the command line."""
        self.assert_exit(run, 0, "the probe exits 0")
        self.assert_text_contains(run.output, expected, "the request still succeeds")
        argv, stdin, environment = self.recorded()
        line = " ".join(argv)
        self.assert_text_absent(line, f"{USER}:{PASSWORD}", "no user:pass in argv")
        self.assert_text_absent(line, PASSWORD, "no password in argv")
        self.assert_text_absent(
            line, f"{PASSWORD}@", "the password is not in the proxy address"
        )
        self.assert_text_contains(
            line, f"--socks5-hostname {HOST}:{PORT}", "the proxy is host:port only"
        )
        self.assert_text_contains(stdin, "proxy-user", "stdin carries proxy-user")
        self.assert_text_contains(
            stdin,
            f'proxy-user = "{USER}:{PASSWORD}"',
            "stdin carries the configured credential",
        )
        self.assert_text_absent(
            json.dumps(environment), PASSWORD, "no password in the environment"
        )

    def test_phone_proxy_check(self) -> None:
        run = self.sandbox.run_python(PHONE_CHECK, env=ENV)
        self.assert_off_argv(run, "True")

    def test_proxy_request(self) -> None:
        run = self.sandbox.run_python(PROXY_REQUEST, env=ENV)
        self.assert_off_argv(run, "200")

    def test_doctor_proxy_request(self) -> None:
        run = self.sandbox.run_python(DOCTOR_REQUEST, env=ENV)
        self.assert_off_argv(run, "ok 192.168.77.232:1080 -> 200")

    def test_live_curl_request(self) -> None:
        run = self.sandbox.run_python(LIVE_REQUEST, env=ENV)
        self.assert_off_argv(run, "200")

    def test_anonymous_proxy_has_no_config(self) -> None:
        """An anonymous listener still gets host:port and no invented password."""
        run = self.sandbox.run_python(
            """
from phone_link.commands.proxy import _request

print(_request("192.168.77.232", "1080", "", ""))
""",
            env=ENV,
        )
        self.assert_exit(run, 0, "an anonymous request exits 0")
        self.assert_text_contains(run.output, "200", "the anonymous request answers")
        argv, stdin, environment = self.recorded()
        self.assert_text_absent(" ".join(argv), "--config", "no config for anonymous")
        self.assert_text_absent(stdin, "proxy-user", "no credential on stdin")
        self.assert_text_absent(
            json.dumps(environment), PASSWORD, "no password in the environment"
        )

    def test_quoting_and_raw_credential(self) -> None:
        """A quote or backslash is escaped, and the values are not URL-encoded."""
        code = """
from phone_link import curl_socks

proxy = curl_socks.socks("h", 1, "pr@xy", 'p"a\\\\ss')
print(proxy.argv)
print(repr(proxy.stdin))
"""
        run = self.sandbox.run_python(code, env=ENV)
        self.assert_exit(run, 0, "the helper builds options")
        self.assert_text_contains(
            run.output,
            'proxy-user = "pr@xy:p\\\\"a\\\\\\\\ss"',
            "quotes and backslashes are escaped, the at sign is not encoded",
        )
